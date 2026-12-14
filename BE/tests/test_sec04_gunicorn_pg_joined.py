"""SEC-04 2c joined trace: real Gunicorn gthread worker + real local PostgreSQL (synthetic).

One trace per case, on invented data:
- the server is a real Gunicorn arbiter with the repository's worker class (`BE/Dockerfile`:
  `-k gthread`, here `-w 1 --threads 4`), with the hooks in `_sec04_gunicorn_conf.py`;
- the lease store, the worker registry and the event log live in a throwaway local
  PostgreSQL cluster (`_sec04_pg_cluster`, `_sec04_pg_store`), never TEST_DATABASE_URL.

Order is causal and read from the database: every event is the last write of its own
transaction and takes one advisory lock first, so `seq` follows commit order. The
server-side `server_accept` is committed by a wrapper on Gunicorn's own `Response.write`
after that write returns; `acked` is committed by the gate only when Gunicorn resumes the
iterator after taking the unit. No two clocks are compared.

The completion signal that lets withdrawal finalize is the lease receipt (`acked` or
`ended`) or the arbiter's fence from `child_exit`. A `wsgiref` case runs the same trace
with only PostgreSQL, so the store is also exercised where Gunicorn is not installed.
Missing PostgreSQL or Gunicorn skips locally and fails on GitHub Actions (`_sec04_ci`).
"""
from __future__ import annotations

import http.client
import importlib.util
import os
import signal
import sys
import threading
import time
import uuid

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from _sec04_ci import require  # noqa: E402
from _sec04_pg_cluster import Cluster, available  # noqa: E402
from _sec04_pg_store import PgStore  # noqa: E402
import _sec04_publication_fixture as fx  # noqa: E402

require(available(), "PostgreSQL server binaries not installed")
require(hasattr(signal, "SIGKILL"), "POSIX only")

DOCS = ["doc-j-wsgiref", "doc-j-gthread", "doc-j-hung", "doc-j-states"]


@pytest.fixture(scope="module")
def pg():
    c = Cluster()
    try:
        store = PgStore(c.conn["host"], c.conn["port"])
        store.init(DOCS)
        yield store
    finally:
        c.stop()


def _need_gunicorn():
    require(importlib.util.find_spec("gunicorn") is not None, "gunicorn not installed")
    from _sec04_gunicorn_harness import Gunicorn, wait
    return Gunicorn, wait


def _wait(pred, timeout=20.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.05)
    return False


def _one(ev, kind, trace=None, unit=None):
    hits = [e[0] for e in ev if e[1] == kind and (trace is None or e[2] == trace)
            and (unit is None or e[4] == unit)]
    assert len(hits) == 1, (kind, unit, hits)
    return hits[0]


def _assert_controlled_withdrawal_trace(store, doc, trace, holder):
    ev = [e for e in store.events() if e[2] in (trace, None) and e[1] not in ("worker_started",)]
    grant0 = _one(ev, "grant", trace, 0)
    withdrawing = _one([e for e in ev if e[3] == doc], "withdrawing")
    pending = [e[0] for e in ev if e[1] == "finalize_pending" and e[3] == doc]
    accept0 = _one(ev, "server_accept", trace, 0)
    acked0 = _one(ev, "acked", trace, 0)
    refused1 = _one(ev, "grant_refused", trace, 1)
    final = _one([e for e in ev if e[3] == doc], "finalized")
    # grant -> withdrawal starts -> finalize refused while the grant is outstanding ->
    # server takes unit 0 -> receipt -> next grant refused -> final commit.
    assert grant0 < withdrawing < pending[0] < accept0 < acked0 < refused1 < final, ev
    assert all(e[0] < final for e in ev if e[1] == "server_accept")
    assert not [e for e in ev if e[1] == "grant" and e[2] == trace and e[4] != 0]
    assert store.lease_states(trace) == ["acked"]
    assert store.lease_holders(trace) == [holder]
    # The committed document, not only the event: private, exactly one revision step (1 -> 2).
    assert store.doc_state(doc) == ("private", 2)


def _controlled_withdrawal(store, doc, get, hold, release):
    trace = uuid.uuid4().hex
    hold()
    box = {}
    t = threading.Thread(target=get, args=(trace, box), daemon=True)
    t.start()
    assert _wait(lambda: store.lease_states(trace) == ["outstanding"]), "grant for unit 0"
    store.begin_withdrawal(doc)
    assert store.try_finalize(doc) == "pending"
    assert store.lease_states(trace) == ["outstanding"]
    release()
    t.join(40)
    assert box.get("status") == 200, box
    assert f"<<U:{trace}:0>>".encode() in box["body"]
    assert f"<<U:{trace}:1>>".encode() not in box["body"]
    assert store.try_finalize(doc) == "finalized"
    return trace


def test_joined_wsgiref_postgres_withdrawal_finalizes_only_after_receipt(pg):
    doc = DOCS[0]
    inst = uuid.uuid4().hex
    pg.register_worker(inst, None)
    gate_open = threading.Event()

    def after_grant(unit, lease):
        gate_open.wait(30)
    srv = fx.make_wsgiref_server(fx.PublicationGate(fx.stream_app(doc, 3), pg, inst, after_grant=after_grant), pg)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]

    def get(trace, box):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=40)
        c.request("GET", f"/doc?trace={trace}")
        r = c.getresponse()
        box["status"], box["body"] = r.status, r.read()
        c.close()
    try:
        trace = _controlled_withdrawal(pg, doc, get, gate_open.clear, gate_open.set)
        _assert_controlled_withdrawal_trace(pg, doc, trace, inst)
    finally:
        gate_open.set()
        srv.shutdown()
        srv.server_close()


def test_joined_gunicorn_gthread_postgres_withdrawal_finalizes_only_after_receipt(pg, tmp_path):
    Gunicorn, _ = _need_gunicorn()
    doc = DOCS[1]
    g = Gunicorn(tmp_path, "gthread", timeout=30, store=pg, doc=doc)
    try:
        (inst, _pid) = g.workers()[-1]
        trace = _controlled_withdrawal(pg, doc, g.get, lambda: open(g.pause, "w").close(),
                                       lambda: os.remove(g.pause))
        _assert_controlled_withdrawal_trace(pg, doc, trace, inst)
    finally:
        g.stop()


def test_joined_gunicorn_gthread_postgres_hung_request_pending_until_worker_dies(pg, tmp_path):
    """gthread: Gunicorn's timeout does not end a hung request thread, so the lease stays
    outstanding and withdrawal stays pending (safe, not live) until the worker process
    dies; then the arbiter reaps it and `child_exit` fences exactly that incarnation."""
    Gunicorn, _ = _need_gunicorn()
    doc = DOCS[2]
    g = Gunicorn(tmp_path, "gthread", timeout=3, store=pg, doc=doc)
    try:
        (inst, pid) = g.workers()[-1]
        trace = uuid.uuid4().hex
        open(g.pause, "w").close()
        box = {}
        threading.Thread(target=g.get, args=(trace, box), daemon=True).start()
        assert _wait(lambda: pg.lease_states(trace) == ["outstanding"])
        pg.begin_withdrawal(doc)
        time.sleep(6)                                         # twice --timeout 3
        assert pg.lease_states(trace) == ["outstanding"]
        assert pg.try_finalize(doc) == "pending"
        os.kill(int(pid), signal.SIGKILL)
        assert _wait(lambda: pg.lease_states(trace) == ["fenced"], 30)
        assert pg.try_finalize(doc) == "finalized"
        ev = pg.events()
        fenced = [e for e in ev if e[1] == "fenced" and e[5].startswith(inst + ":")]
        assert len(fenced) == 1
        assert [e for e in ev if e[1] == "server_accept" and e[2] == trace] == []
        assert pg.lease_holders(trace) == [inst]
    finally:
        g.stop()


def test_pg_store_finalize_is_a_single_guarded_transition(pg):
    """SEC-PD-008: `finalized` is reported only when this call's UPDATE moved the row from
    `withdrawing` to `private`. Without a prior withdrawal nothing transitions, and a repeat
    after success neither increments the revision nor records a second transition."""
    doc = DOCS[3]

    def finals():
        return [e for e in pg.events() if e[1] == "finalized" and e[3] == doc]
    assert pg.try_finalize(doc) == "noop"                    # never withdrawn
    assert pg.doc_state(doc) == ("public", 1) and finals() == []
    pg.begin_withdrawal(doc)
    assert pg.try_finalize(doc) == "finalized"
    assert pg.doc_state(doc) == ("private", 2) and len(finals()) == 1
    assert pg.try_finalize(doc) == "noop"                    # repeat after success
    pg.begin_withdrawal(doc)                                 # a private row is not re-withdrawn
    assert pg.try_finalize(doc) == "noop"
    assert pg.doc_state(doc) == ("private", 2) and len(finals()) == 1
    noops = [e for e in pg.events() if e[1] == "finalize_noop" and e[3] == doc]
    assert [e[5] for e in noops] == ["public", "private", "private"]
