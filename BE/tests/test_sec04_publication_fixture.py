"""SEC-04 2c: affirmative, isolated evidence for the publication boundary (synthetic).

Invented payloads only, local loopback servers only, no network, model or real data.
The fixture in `_sec04_publication_fixture.py` is test-only; nothing here is product runtime.
Ordering is read from one event log in one SQLite file (`seq`, commit order), never by
comparing two clocks. Werkzeug cases run where Werkzeug is installed (CI installs it);
Gunicorn is not demonstrated here and stays unsupported for the anonymous surface.
"""
from __future__ import annotations

import http.client
import os
import signal
import socket
import sqlite3
import struct
import sys
import threading
import time
import uuid

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import _sec04_publication_fixture as fx  # noqa: E402

DOC = "doc-public-1"


def _servers():
    out = [pytest.param(fx.make_wsgiref_server, id="wsgiref")]
    try:
        import werkzeug  # noqa: F401
        out.append(pytest.param(fx.make_werkzeug_server, id="werkzeug"))
    except ImportError:
        out.append(pytest.param(None, id="werkzeug",
                                marks=pytest.mark.skip(reason="werkzeug not installed here")))
    return out


@pytest.fixture
def store(tmp_path):
    s = fx.Store(str(tmp_path / "sec04.sqlite"))
    s.init([DOC])
    return s


def _serve(make, app, store):
    srv = make(app, store)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, srv.server_address[1]


def _get(port, trace, read=True, timeout=20):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    conn.request("GET", f"/doc?trace={trace}")
    resp = conn.getresponse()
    body = resp.read() if read else None
    return conn, resp, body


def _wait(pred, timeout=20.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.02)
    return False


def _seq(events, kind, trace=None, unit=None):
    return [e[0] for e in events if e[1] == kind and (trace is None or e[2] == trace)
            and (unit is None or e[4] == unit)]


def _assert_no_accept_after_finalize(store, trace):
    ev = store.events()
    fin = _seq(ev, "finalized")
    assert len(fin) == 1, ev
    accepts = _seq(ev, "server_accept", trace)
    assert all(a < fin[0] for a in accepts), (accepts, fin)
    return ev, accepts, fin[0]


@pytest.mark.parametrize("make", _servers())
def test_ordinary_response_is_accepted_then_acked_before_finalize(make, store):
    trace = uuid.uuid4().hex
    gate = fx.PublicationGate(fx.ordinary_app(DOC), store, uuid.uuid4().hex)
    srv, port = _serve(make, gate, store)
    try:
        conn, resp, body = _get(port, trace)
        conn.close()
        assert resp.status == 200 and f"<<U:{trace}:0>>".encode() in body
        assert _wait(lambda: store.lease_states(trace) == ["acked"])
        store.begin_withdrawal(DOC)
        assert store.try_finalize(DOC) == "finalized"
        ev, accepts, fin = _assert_no_accept_after_finalize(store, trace)
        assert _seq(ev, "server_accept", trace, 0)[0] < _seq(ev, "acked", trace, 0)[0] < fin
        conn, resp, body = _get(port, uuid.uuid4().hex)
        conn.close()
        assert resp.status == 403 and b"<<U:" not in body
    finally:
        srv.shutdown()


@pytest.mark.parametrize("make", _servers())
def test_stream_withdrawal_mid_stream_refuses_next_grant(make, store):
    trace = uuid.uuid4().hex
    first_taken = threading.Event()
    go_on = threading.Event()

    def after_grant(unit, lease):
        if unit.index == 1:
            first_taken.set()       # unit 0 was acked when the server resumed us
            go_on.wait(20)
    gate = fx.PublicationGate(fx.stream_app(DOC, 5), store, uuid.uuid4().hex, after_grant)
    srv, port = _serve(make, gate, store)
    try:
        box = {}
        t = threading.Thread(target=lambda: box.update(r=_get(port, trace)), daemon=True)
        t.start()
        assert first_taken.wait(20)
        store.begin_withdrawal(DOC)
        assert store.try_finalize(DOC) == "pending"      # unit 1 is granted, not yet taken
        go_on.set()
        t.join(20)
        conn, resp, body = box["r"]
        conn.close()
        assert f"<<U:{trace}:1>>".encode() in body and f"<<U:{trace}:2>>".encode() not in body
        assert _wait(lambda: store.lease_states(trace) == ["acked", "acked"])
        assert store.try_finalize(DOC) == "finalized"
        ev, accepts, fin = _assert_no_accept_after_finalize(store, trace)
        assert _seq(ev, "grant_refused", trace, 2)
    finally:
        srv.shutdown()


@pytest.mark.parametrize("make", _servers())
def test_withdrawal_stays_pending_while_grant_outstanding(make, store):
    """A pause between grant and yield, as long as we like: finalization still waits."""
    trace = uuid.uuid4().hex
    granted = threading.Event()
    release = threading.Event()

    def after_grant(unit, lease):
        granted.set()
        release.wait(20)
    gate = fx.PublicationGate(fx.ordinary_app(DOC), store, uuid.uuid4().hex, after_grant)
    srv, port = _serve(make, gate, store)
    try:
        box = {}
        t = threading.Thread(target=lambda: box.update(r=_get(port, trace)), daemon=True)
        t.start()
        assert granted.wait(20)
        store.begin_withdrawal(DOC)
        for _ in range(5):
            assert store.try_finalize(DOC) == "pending"
            time.sleep(0.1)
        release.set()
        t.join(20)
        box["r"][0].close()
        assert _wait(lambda: store.lease_states(trace) == ["acked"])
        assert store.try_finalize(DOC) == "finalized"
        ev, accepts, fin = _assert_no_accept_after_finalize(store, trace)
        assert accepts, "the granted unit was taken by the server before finalization"
    finally:
        srv.shutdown()


@pytest.mark.parametrize("make", _servers())
def test_client_disconnect_closes_iterator_and_ends_lease(make, store):
    trace = uuid.uuid4().hex
    gate = fx.PublicationGate(fx.stream_app(DOC, -1, pace=0.005), store, uuid.uuid4().hex)
    srv, port = _serve(make, gate, store)
    try:
        sock = socket.create_connection(("127.0.0.1", port), timeout=20)
        sock.sendall(f"GET /doc?trace={trace} HTTP/1.1\r\nHost: x\r\n\r\n".encode())
        got = b""
        while f"<<U:{trace}:0>>".encode() not in got:
            got += sock.recv(4096)
        assert b" 200 " in got.split(b"\r\n", 1)[0]
        # abort the connection (RST), as a client that goes away mid-stream
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        sock.close()
        assert _wait(lambda: "ended" in store.lease_states(trace), 30)
        states = store.lease_states(trace)
        assert "outstanding" not in states and set(states) <= {"acked", "ended"}
        store.begin_withdrawal(DOC)
        assert store.try_finalize(DOC) == "finalized"
        _assert_no_accept_after_finalize(store, trace)
    finally:
        srv.shutdown()


def test_explicit_early_close_ends_lease_in_iterating_thread(store):
    trace = uuid.uuid4().hex
    gate = fx.PublicationGate(fx.stream_app(DOC, 5), store, uuid.uuid4().hex)
    body = gate({"QUERY_STRING": f"trace={trace}"}, lambda s, h, e=None: None)
    next(iter(body))                    # unit 0 granted and handed to the caller
    body.close()                        # early close before the caller resumes us
    assert store.lease_states(trace) == ["ended"]
    with pytest.raises(StopIteration):
        next(iter(body))                # a closed gate can never hand off another unit


def test_close_from_another_thread_leaves_grant_outstanding(store):
    trace = uuid.uuid4().hex
    gate = fx.PublicationGate(fx.stream_app(DOC, 5), store, uuid.uuid4().hex)
    body = gate({"QUERY_STRING": f"trace={trace}"}, lambda s, h, e=None: None)
    next(iter(body))
    t = threading.Thread(target=body.close)
    t.start()
    t.join(10)
    assert store.lease_states(trace) == ["outstanding"]
    store.begin_withdrawal(DOC)
    assert store.try_finalize(DOC) == "pending"


@pytest.mark.parametrize("variant", ["write_callable", "redirect", "file_wrapper", "raw_bytes"])
def test_unmediated_paths_are_refused(store, variant):
    seen = {}

    def app(environ, start_response):
        seen["file_wrapper"] = environ.get("wsgi.file_wrapper")
        if variant == "redirect":
            start_response("302 Found", [("Location", "https://storage.invalid/signed")])
            return [b""]
        write = start_response("200 OK", [])
        if variant == "write_callable":
            write(b"<<U:" + b"0" * 32 + b":0>>")
        return [b"<<U:" + b"0" * 32 + b":0>> raw"]
    gate = fx.PublicationGate(app, store, uuid.uuid4().hex)
    statuses = []
    env = {"QUERY_STRING": "trace=" + "0" * 32,
           "wsgi.file_wrapper": lambda f, b=8192: iter(())}
    body = b"".join(gate(env, lambda s, h, e=None: statuses.append(s)))
    assert seen["file_wrapper"] is None
    assert statuses == ["403 Forbidden"] and b"<<U:" not in body
    assert store.lease_states("0" * 32) == []


@pytest.mark.skipif(not hasattr(signal, "SIGKILL"), reason="POSIX only")
def test_killed_worker_blocks_finalize_until_trusted_fence(store):
    sup = fx.Supervisor(store)
    try:
        instance, port = sup.spawn(DOC, pause_after_grant=60)
        trace = uuid.uuid4().hex
        t = threading.Thread(target=lambda: _get_quiet(port, trace), daemon=True)
        t.start()
        assert _wait(lambda: store.lease_states(trace) == ["outstanding"])
        store.begin_withdrawal(DOC)
        assert store.try_finalize(DOC) == "pending"
        assert sup.confirm_dead(instance) == "alive"
        assert sup.confirm_dead(uuid.uuid4().hex) == "ambiguous"     # not a worker we own
        assert store.try_finalize(DOC) == "pending"
        sup.children[instance].send_signal(signal.SIGKILL)
        sup.children[instance].wait(20)
        assert sup.confirm_dead(instance) == "fenced"
        assert store.lease_states(trace) == ["fenced"]
        assert store.try_finalize(DOC) == "finalized"
        ev, accepts, fin = _assert_no_accept_after_finalize(store, trace)
        assert accepts == []
    finally:
        sup.shutdown()


def _get_quiet(port, trace):
    try:
        _get(port, trace, timeout=30)
    except Exception:
        pass


@pytest.mark.skipif(not hasattr(signal, "SIGKILL"), reason="POSIX only")
def test_fence_covers_only_the_exact_incarnation_across_restart(store):
    """SEC-PD-007: a fence applies to one supervisor-issued incarnation and the leases it
    held, never to a later worker; a repeated fence and a late receipt change nothing."""
    sup = fx.Supervisor(store)
    try:
        first, port1 = sup.spawn(DOC, pause_after_grant=60)
        t1 = uuid.uuid4().hex
        threading.Thread(target=lambda: _get_quiet(port1, t1), daemon=True).start()
        assert _wait(lambda: store.lease_states(t1) == ["outstanding"])
        sup.children[first].send_signal(signal.SIGKILL)
        sup.children[first].wait(20)

        # restart: a new incarnation serves the same document before the old one is fenced
        second, port2 = sup.spawn(DOC, pause_after_grant=60)
        assert second != first
        t2 = uuid.uuid4().hex
        threading.Thread(target=lambda: _get_quiet(port2, t2), daemon=True).start()
        assert _wait(lambda: store.lease_states(t2) == ["outstanding"])

        assert sup.confirm_dead(first) == "fenced"
        assert store.lease_states(t1) == ["fenced"]
        assert store.lease_states(t2) == ["outstanding"]        # later incarnation untouched
        assert sup.confirm_dead(first) == "stale"               # repeated fence: no effect
        assert store.lease_states(t2) == ["outstanding"]

        # a late receipt for the fenced lease, and a receipt from another incarnation, are ignored
        conn = sqlite3.connect(store.path)
        (l1,) = conn.execute("SELECT lease_id FROM leases WHERE trace=?", (t1,)).fetchone()
        (l2,) = conn.execute("SELECT lease_id FROM leases WHERE trace=?", (t2,)).fetchone()
        conn.close()
        store.receipt(l1, "acked", first)
        store.receipt(l2, "acked", first)
        assert store.lease_states(t1) == ["fenced"] and store.lease_states(t2) == ["outstanding"]

        store.begin_withdrawal(DOC)
        assert store.try_finalize(DOC) == "pending"              # second incarnation still holds a grant
        assert sup.confirm_dead(second) == "alive"
        sup.children[second].send_signal(signal.SIGKILL)
        sup.children[second].wait(20)
        assert sup.confirm_dead(second) == "fenced"
        assert store.try_finalize(DOC) == "finalized"
        ev = store.events()
        assert _seq(ev, "server_accept") == []
        assert len(_seq(ev, "fence_rejected")) == 1
        assert len(_seq(ev, "acked_ignored")) == 2
    finally:
        sup.shutdown()


def test_store_finalize_is_a_single_guarded_transition(tmp_path):
    """SEC-PD-008 (SQLite store): `finalized` only when the UPDATE moved the row."""
    store = fx.Store(str(tmp_path / "states.sqlite"))
    store.init(["doc-s"])

    def finals():
        return [e for e in store.events() if e[1] == "finalized"]
    assert store.try_finalize("doc-s") == "noop" and store.doc_state("doc-s") == ("public", 1)
    store.begin_withdrawal("doc-s")
    assert store.try_finalize("doc-s") == "finalized" and store.doc_state("doc-s") == ("private", 2)
    assert store.try_finalize("doc-s") == "noop" and store.doc_state("doc-s") == ("private", 2)
    assert len(finals()) == 1
