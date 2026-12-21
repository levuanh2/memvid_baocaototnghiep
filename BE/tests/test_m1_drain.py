"""L-M1-6: drain before stop.

Unit checks for app.lifecycle and the web app's drain behaviour, plus one
end-to-end check that runs the real app under gunicorn with BE/gunicorn.conf.py
and sends SIGTERM to the master, the way `docker stop` does once gunicorn is
PID 1 (see the `exec` in BE/Dockerfile).

Before this change: app.main replaced gunicorn's SIGTERM handler at import, the
worker exited about one second after SIGTERM whatever --graceful-timeout said,
and background jobs (daemon threads) were cut and marked interrupted.
"""
from __future__ import annotations

import io
import os
import signal
import socket
import sqlite3
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

from app import lifecycle
import app.main as _main_at_collect  # noqa: E402

# conftest's client fixture replaces app.main._trigger_background_ingest and does
# not restore it; keep the real one from collection time (as test_ingest_isolation).
_ORIGINAL_TRIGGER = _main_at_collect._trigger_background_ingest

BE_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _fresh_lifecycle():
    lifecycle._reset_for_tests()
    yield
    lifecycle._reset_for_tests()


# ---- lifecycle: admission, dispatch and drain ------------------------------

@pytest.fixture()
def store():
    """Fake job store: records each disposition write, returns 'interrupted'."""
    writes = []

    def mark(job_id, code):
        writes.append((job_id, code))
        return "interrupted"
    lifecycle.mark_job = mark
    lifecycle.read_job = lambda job_id: "done"   # a finished thread wrote its own terminal state
    return writes


def test_drain_waits_for_a_job_that_finishes_within_budget(store):
    done = threading.Event()
    lifecycle.start_background(lambda: (time.sleep(0.3), done.set()), job_id="j1")
    receipt = lifecycle.drain(5.0)
    assert done.is_set()
    assert (receipt["threads_at_close"], receipt["finished"], receipt["cut_recorded"]) == (1, 1, 0)
    assert receipt["all_accounted"] is True and store == []


def test_drain_cuts_a_job_past_budget_and_records_it(store):
    stop = threading.Event()
    lifecycle.start_background(lambda: stop.wait(10), job_id="j1")
    t0 = time.monotonic()
    receipt = lifecycle.drain(0.3)
    assert time.monotonic() - t0 < 2.0
    assert (receipt["finished"], receipt["cut_recorded"], receipt["cut_unrecorded"]) == (0, 1, 0)
    assert store == [("j1", "drain_cut")]
    assert receipt["cut_status"] == {"j1": "interrupted"} and receipt["all_accounted"] is True
    stop.set()


def test_drain_budget_counts_from_begin_drain(store):
    stop = threading.Event()
    lifecycle.start_background(lambda: stop.wait(10), job_id="j1")
    lifecycle.begin_drain()
    time.sleep(0.4)  # time spent on in-flight requests before the exit hook runs
    t0 = time.monotonic()
    receipt = lifecycle.drain(0.5)
    assert time.monotonic() - t0 < 0.4
    assert receipt["cut_recorded"] == 1
    stop.set()


def test_admitted_request_that_dispatches_during_drain_is_waited_for(store):
    """Deterministic: the handler was admitted before SIGTERM and dispatches after it."""
    assert lifecycle.admit_request()
    receipts = []
    drainer = threading.Thread(target=lambda: receipts.append(lifecycle.drain(5.0)))
    drainer.start()
    for _ in range(200):
        if lifecycle.phase() == lifecycle.DRAINING:
            break
        time.sleep(0.01)
    assert lifecycle.admit_request() is False          # new work refused
    time.sleep(0.3)  # give drain() every chance to close early if it does not wait
    assert lifecycle.phase() == lifecycle.DRAINING     # not closed: admitted handler still runs
    done = threading.Event()
    lifecycle.start_background(lambda: (time.sleep(0.2), done.set()), job_id="late")
    lifecycle.release_request()
    drainer.join(5)
    assert done.is_set()
    assert receipts[0]["threads_at_close"] == 1 and receipts[0]["finished"] == 1
    assert receipts[0]["refused"] == 0 and receipts[0]["requests_unfinished"] == 0
    assert receipts[0]["all_accounted"] is True


def test_dispatch_after_close_is_refused_and_recorded(store):
    lifecycle.drain(0.0)
    assert lifecycle.phase() == lifecycle.CLOSED
    with pytest.raises(lifecycle.DispatchRefused):
        lifecycle.start_background(lambda: None, job_id="j2")
    with pytest.raises(lifecycle.DispatchRefused):
        lifecycle.begin_send("j3")  # the RQ path's boundary
    assert store == [("j2", "drain_refused"), ("j3", "drain_refused")]
    assert lifecycle.refused_dispositions() == [("j2", "interrupted"), ("j3", "interrupted")]


def test_control_dispatch_is_allowed_while_draining_and_open(store):
    lifecycle.end_send(lifecycle.begin_send("a"), lifecycle.SENT)
    lifecycle.begin_drain()
    lifecycle.end_send(lifecycle.begin_send("b"), lifecycle.SENT)
    assert store == []


def test_registration_and_start_cannot_interleave_with_close(store, monkeypatch):
    """Deterministic: pause a dispatch inside Thread.start; drain must wait for it."""
    in_start, go = threading.Event(), threading.Event()
    real_thread = threading.Thread

    class SlowStart(real_thread):
        def start(self):
            in_start.set()
            go.wait(5)
            super().start()

    monkeypatch.setattr(lifecycle.threading, "Thread", SlowStart)
    dispatcher = real_thread(target=lambda: lifecycle.start_background(
        lambda: time.sleep(0.1), job_id="edge"))
    dispatcher.start()
    assert in_start.wait(5)
    receipts = []
    drainer = real_thread(target=lambda: receipts.append(lifecycle.drain(5.0)))
    drainer.start()
    time.sleep(0.3)
    assert receipts == []                  # drain is blocked behind the dispatch
    monkeypatch.setattr(lifecycle.threading, "Thread", real_thread)
    go.set()
    dispatcher.join(5)
    drainer.join(5)
    assert receipts[0]["threads_at_close"] == 1 and receipts[0]["finished"] == 1
    assert receipts[0]["refused"] == 0


def test_every_dispatch_ends_in_exactly_one_bucket_under_contention(store):
    attempts, started, refused = 0, [], []
    lock = threading.Lock()
    stop_at = time.monotonic() + 0.6

    def dispatcher(n):
        nonlocal attempts
        i = 0
        while time.monotonic() < stop_at:
            jid = f"d{n}-{i}"
            i += 1
            with lock:
                attempts += 1
            try:
                lifecycle.start_background(lambda: time.sleep(0.05), job_id=jid)
                with lock:
                    started.append(jid)
            except lifecycle.DispatchRefused:
                with lock:
                    refused.append(jid)
            time.sleep(0.001)

    workers = [threading.Thread(target=dispatcher, args=(n,)) for n in range(6)]
    for w in workers:
        w.start()
    time.sleep(0.2)
    receipt = lifecycle.drain(2.0)
    for w in workers:
        w.join(5)
    assert attempts == len(started) + len(refused)
    assert receipt["dispatched_total"] == len(started)
    assert (receipt["finished"] + receipt["cut_recorded"] + receipt["cut_unrecorded"]
            == receipt["threads_at_close"])
    assert len(lifecycle.refused_dispositions()) == len(refused)
    assert {j for j, _ in store if _ == "drain_refused"} == set(refused)


def test_store_failure_is_not_reported_as_persisted():
    def broken(job_id, code):
        raise RuntimeError("db down")
    lifecycle.mark_job = broken
    stop = threading.Event()
    lifecycle.start_background(lambda: stop.wait(10), job_id="j1")
    receipt = lifecycle.drain(0.1)
    assert receipt["cut_status"] == {"j1": "store_failed:RuntimeError"}
    assert receipt["cut_unrecorded"] == 1 and receipt["all_accounted"] is False
    stop.set()


def test_drain_runs_once(store):
    assert "skipped" not in lifecycle.drain(0.0)
    assert lifecycle.drain(0.0) == {"skipped": True}


def test_drain_budget_follows_graceful_timeout(monkeypatch):
    monkeypatch.setenv("GUNICORN_GRACEFUL_TIMEOUT", "30")
    monkeypatch.delenv("DRAIN_MARGIN_SECONDS", raising=False)
    monkeypatch.delenv("DRAIN_EXIT_HEADROOM_SECONDS", raising=False)
    assert lifecycle.drain_budget_seconds() == 25.0
    monkeypatch.setenv("GUNICORN_GRACEFUL_TIMEOUT", "2")
    assert lifecycle.drain_budget_seconds() == 0.0


def test_store_writes_and_exit_headroom_fit_inside_the_margin(monkeypatch):
    """L-M1-4 locked-store run: with one second left after the store window the
    candidate image's shutdown (about one second) met the master's kill. The
    default keeps two seconds for the exit."""
    monkeypatch.delenv("DRAIN_MARGIN_SECONDS", raising=False)
    monkeypatch.delenv("DRAIN_EXIT_HEADROOM_SECONDS", raising=False)
    assert lifecycle.drain_io_seconds() == 3.0
    assert lifecycle.drain_budget_seconds() + lifecycle.drain_io_seconds() <= 30 - 2
    monkeypatch.setenv("DRAIN_MARGIN_SECONDS", "1")
    assert lifecycle.drain_io_seconds() == 0.0


def test_tracking_is_bounded_by_outstanding_work_not_uptime(store):
    """Synthetic churn: many short jobs over the worker's life leave nothing behind."""
    for _ in range(3000):
        lifecycle.start_background(lambda: None)
    for _ in range(500):
        if lifecycle.outstanding()["threads"] == 0:
            break
        time.sleep(0.01)
    counts = lifecycle.outstanding()
    assert counts["threads"] == 0 and len(lifecycle._s.threads) == 0
    assert counts["dispatched_total"] == counts["completed_total"] == 3000
    for _ in range(2000):
        lifecycle.end_send(lifecycle.begin_send("s"), lifecycle.SENT)
    assert len(lifecycle._s.sends) == 0 and len(lifecycle._s.send_outcomes) == 0
    stop = threading.Event()
    lifecycle.start_background(lambda: stop.wait(10), job_id="live")
    receipt = lifecycle.drain(0.1)
    assert receipt["threads_at_close"] == 1 and receipt["sends_at_close"] == 0
    stop.set()


def test_cut_without_job_id_is_not_accounted(store):
    stop = threading.Event()
    lifecycle.start_background(lambda: stop.wait(10))
    receipt = lifecycle.drain(0.1)
    assert receipt["cut_recorded"] == 0 and receipt["cut_unrecorded"] == 1
    assert receipt["all_accounted"] is False
    stop.set()


def test_unfinished_request_is_not_accounted(store):
    assert lifecycle.admit_request()  # a handler stuck past the deadline
    receipt = lifecycle.drain(0.2)
    assert receipt["requests_unfinished"] == 1 and receipt["all_accounted"] is False
    lifecycle.release_request()


# ---- broker sends across the cutoff (isolated fixtures) --------------------

@pytest.fixture()
def handoffs():
    """Fake recovery hand-off: records each call; succeeds unless told not to."""
    class Calls(list):
        pass
    calls = Calls()
    state = {"ok": True}

    def handoff(job_id):
        calls.append(job_id)
        return "send_uncertain" if state["ok"] else None
    lifecycle.handoff_job = handoff
    calls.state = state
    return calls


@pytest.fixture()
def broker(monkeypatch):
    """Fake RQ queue. The pre-flight ping can fail (nothing sent); enqueue can
    be held, or accept the job and then lose the reply; fetch_job reports what
    it accepted."""
    from app.jobs import queue as q

    class Conn:
        def __init__(self):
            self.error = None

        def ping(self):
            if self.error is not None:
                raise self.error
            return True

    class Broker:
        def __init__(self):
            self.connection = Conn()
            self.entered = threading.Event()
            self.release = threading.Event()
            self.release.set()
            self.accept_then_error = None   # accept the job, then raise this
            self.reject_error = None        # raise this after the send started, without accepting
            self.fetch_error = None
            self.accepted = []

        def enqueue(self, func, *args, **kwargs):
            self.entered.set()
            self.release.wait(10)
            if self.reject_error is not None:
                raise self.reject_error
            self.accepted.append(kwargs.get("job_id"))
            if self.accept_then_error is not None:
                raise self.accept_then_error

        def fetch_job(self, job_id):
            if self.fetch_error is not None:
                raise self.fetch_error
            return object() if job_id in self.accepted else None
    b = Broker()
    monkeypatch.setattr(q, "queue_enabled", lambda: True)
    monkeypatch.setattr(q, "get_queue", lambda name: b)
    return q, b


def _hold_admitted_and_drain(budget=5.0):
    """Begin a drain while one admitted request is still in flight, so the
    drain snapshot has NOT been taken yet. Returns finish() -> receipt."""
    assert lifecycle.admit_request()
    receipts = []
    drainer = threading.Thread(target=lambda: receipts.append(lifecycle.drain(budget)))
    drainer.start()
    for _ in range(200):
        if lifecycle.phase() == lifecycle.DRAINING:
            break
        time.sleep(0.01)

    def finish():
        lifecycle.release_request()
        drainer.join(10)
        return receipts[0]
    return finish


def test_send_in_flight_at_drain_finishes_and_is_counted_sent(store, broker, handoffs):
    q, b = broker
    b.release.clear()
    lifecycle.begin_drain()
    sender = threading.Thread(target=lambda: q.enqueue_job(lambda: None, (), job_id="s1"))
    sender.start()
    assert b.entered.wait(5)
    receipts = []
    drainer = threading.Thread(target=lambda: receipts.append(lifecycle.drain(5.0)))
    drainer.start()
    time.sleep(0.2)
    assert receipts == []                       # drain waits for the open send
    b.release.set()
    sender.join(5)
    drainer.join(5)
    r = receipts[0]
    assert (r["sends_at_close"], r["sent"], r["send_unresolved"]) == (1, 1, 0)
    assert r["all_accounted"] is True and b.accepted == ["s1"] and handoffs == []


def test_send_open_at_deadline_is_handed_off_and_not_retried(store, broker, handoffs, capsys):
    q, b = broker
    b.release.clear()
    lifecycle.begin_drain()
    results = []
    sender = threading.Thread(target=lambda: results.append(
        q.enqueue_job(lambda: None, (), job_id="s2")))
    sender.start()
    assert b.entered.wait(5)
    r = lifecycle.drain(0.3)
    assert r["send_open_at_deadline"] == 1 and r["send_handed_off"] == 1
    assert r["send_unresolved"] == 0 and r["all_accounted"] is True
    assert handoffs == ["s2"] and store == []   # tagged for recovery, not marked failed
    b.release.set()                             # the broker acknowledges late
    sender.join(5)
    assert results == [{"mode": "rq"}] and b.accepted == ["s2"]
    assert "late_send job=s2 outcome=sent" in capsys.readouterr().out
    assert lifecycle.outstanding()["threads"] == 0


def test_send_open_at_deadline_that_cannot_be_handed_off_is_unresolved(store, broker, handoffs):
    q, b = broker
    handoffs.state["ok"] = False
    b.release.clear()
    lifecycle.begin_drain()
    sender = threading.Thread(target=lambda: q.enqueue_job(lambda: None, (), job_id="s3"))
    sender.start()
    assert b.entered.wait(5)
    r = lifecycle.drain(0.3)
    assert r["send_unresolved"] == 1 and r["send_unresolved_ids"] == ["s3"]
    assert r["all_accounted"] is False
    b.release.set()
    sender.join(5)


@pytest.mark.parametrize("lost_reply", [TimeoutError("ack lost"), ConnectionResetError("reset"),
                                        ConnectionRefusedError(111, "refused"),
                                        RuntimeError("Error 111 connecting to h:6379.")])
def test_any_error_after_the_send_started_is_never_read_as_refusal(
        store, broker, handoffs, lost_reply):
    """PD-004: no type, message or nested cause turns a post-send error into
    'not accepted'. The broker accepted it; the check finds it; no fallback."""
    q, b = broker
    b.accept_then_error = lost_reply
    finish = _hold_admitted_and_drain()
    out = q.enqueue_job(lambda: None, (), job_id="a1")
    r = finish()
    assert out == {"mode": "rq", "verified_after_error": True}
    assert b.accepted == ["a1"] and lifecycle.outstanding()["threads"] == 0
    assert r["threads_at_close"] == 0 and r["send_unresolved"] == 0
    assert r["all_accounted"] is True and handoffs == []


def test_rejected_after_send_started_unverifiable_is_handed_off_not_retried(store, broker, handoffs):
    """Even an error that 'looks like' a refusal, once the send started, goes
    to recovery rather than to a local fallback."""
    q, b = broker
    b.reject_error = ConnectionRefusedError(111, "refused")
    b.fetch_error = TimeoutError("broker unreachable")
    out = q.enqueue_job(lambda: None, (), job_id="a0")
    assert out == {"mode": "rq_pending", "handed_off": True}
    assert handoffs == ["a0"] and lifecycle.outstanding()["threads"] == 0


def test_accepted_then_reply_lost_unverifiable_is_handed_off(store, broker, handoffs):
    q, b = broker
    b.accept_then_error = TimeoutError("ack lost")
    b.fetch_error = TimeoutError("broker unreachable")
    finish = _hold_admitted_and_drain()
    out = q.enqueue_job(lambda: None, (), job_id="a2")
    r = finish()
    assert out == {"mode": "rq_pending", "handed_off": True}
    assert b.accepted == ["a2"] and lifecycle.outstanding()["threads"] == 0
    assert handoffs == ["a2"] and r["send_handed_off"] == 1
    assert r["send_unresolved"] == 0 and r["all_accounted"] is True


def test_accepted_then_reply_lost_before_snapshot_stays_in_receipt(store, broker, handoffs):
    """PD-003 ordering: the uncertain send ends BEFORE the snapshot, cannot be
    verified or handed off, and still appears in the receipt as unresolved."""
    q, b = broker
    b.accept_then_error = TimeoutError("ack lost")
    b.fetch_error = TimeoutError("broker unreachable")
    handoffs.state["ok"] = False
    finish = _hold_admitted_and_drain()
    out = q.enqueue_job(lambda: None, (), job_id="a3")
    r = finish()
    assert out == {"mode": "rq_unknown", "handed_off": False}
    assert r["sends_at_close"] == 0                 # it ended before the snapshot
    assert r["send_unresolved"] == 1 and r["send_unresolved_ids"] == ["a3"]
    assert r["all_accounted"] is False
    assert b.accepted == ["a3"] and lifecycle.outstanding()["threads"] == 0


def test_uncertain_send_while_open_does_not_fall_back(store, broker, handoffs):
    """PD-003: the no-duplicate rule holds outside drain too."""
    q, b = broker
    b.accept_then_error = TimeoutError("ack lost")
    b.fetch_error = TimeoutError("broker unreachable")
    out = q.enqueue_job(lambda: None, (), job_id="o1")
    assert out["mode"] == "rq_pending" and lifecycle.phase() == lifecycle.OPEN
    assert b.accepted == ["o1"] and lifecycle.outstanding()["threads"] == 0
    assert handoffs == ["o1"]


@pytest.mark.parametrize("draining", [False, True])
def test_preflight_failure_is_definite_and_falls_back_once(store, broker, handoffs, draining):
    """Positive control: the broker could not be reached, nothing was sent."""
    q, b = broker
    b.connection.error = ConnectionRefusedError(111, "Connection refused")
    ran = []
    if draining:
        lifecycle.begin_drain()
    out = q.enqueue_job(lambda: ran.append(1), (), job_id="f1")
    assert out["mode"] == "thread_fallback"
    receipt = lifecycle.drain(5.0)
    assert ran == [1] and b.accepted == [] and handoffs == []
    assert b.entered.is_set() is False             # enqueue was never called
    assert receipt["send_unresolved"] == 0 and receipt["all_accounted"] is True


def test_preflight_failure_fail_closed_raises(store, broker, handoffs):
    q, b = broker
    b.connection.error = ConnectionRefusedError(111, "Connection refused")
    with pytest.raises(q.EnqueueFailed):
        q.enqueue_job(lambda: None, (), job_id="f2", fail_closed=True)
    assert b.accepted == [] and handoffs == []


@pytest.mark.parametrize("draining", [False, True])
def test_queue_unavailable_before_the_send_falls_back(store, handoffs, monkeypatch, draining):
    """Positive control: get_queue fails, so no send was attempted."""
    from app.jobs import queue as q
    monkeypatch.setattr(q, "queue_enabled", lambda: True)
    monkeypatch.setattr(q, "get_queue", lambda name: (_ for _ in ()).throw(RuntimeError("redis down")))
    ran = []
    if draining:
        lifecycle.begin_drain()
    assert q.enqueue_job(lambda: ran.append(1), (), job_id="g1")["mode"] == "thread_fallback"
    receipt = lifecycle.drain(5.0)
    assert ran == [1] and handoffs == [] and receipt["all_accounted"] is True


# ---- upload caller: pending recovery vs definite refusal (PD-004) ----------

@pytest.fixture()
def upload_caller(tmp_path, monkeypatch):
    """The real ingest trigger in app.main with a real job store; documents and
    file cleanup recorded."""
    import importlib
    be = importlib.import_module("app.main")
    monkeypatch.setenv("JOBS_DB_PATH", str(tmp_path / "jobs.sqlite"))
    from app.domains.jobs import jobs_store
    jobs_store.init_db()
    trigger = _ORIGINAL_TRIGGER
    docs, cleaned = [], []
    monkeypatch.setattr(be, "INGEST_GRAPH", object())
    monkeypatch.setattr(be, "_jobs_create_job", jobs_store.create_job)
    monkeypatch.setattr(be, "_jobs_update_job", jobs_store.update_job)
    monkeypatch.setattr(be, "_current_user_id", lambda: "u-1")
    monkeypatch.setattr(be, "_update_source_status",
                        lambda sid, status, **kw: docs.append((sid, status)))
    monkeypatch.setattr(be, "_don_file_tam", lambda sid, path: cleaned.append(path))
    staged = tmp_path / "bai.txt"
    staged.write_text("noi dung")
    return be, trigger, jobs_store, docs, cleaned, str(staged)


def test_upload_survives_an_ambiguous_broker_result(upload_caller, broker):
    """PD-004: accepted by the broker, reply lost, not verifiable. The caller
    must keep the job row, the document and the staged input for recovery."""
    be, trigger, jobs_store, docs, cleaned, staged = upload_caller
    q, b = broker
    b.accept_then_error = TimeoutError("ack lost")
    b.fetch_error = TimeoutError("broker unreachable")
    trigger("src-1", staged, "bai.txt", None)                 # does not raise
    job = jobs_store.get_job("src-1")
    assert job["status"] == "pending" and job["error_code"] == "send_uncertain"
    assert docs == [] and cleaned == []                       # nothing torn down
    assert Path(staged).exists()
    assert b.accepted == ["src-1"] and lifecycle.outstanding()["threads"] == 0
    active = {jid for jid, _t in jobs_store.list_active_jobs()}
    assert "src-1" in active                                  # visible to the startup reconcile


def test_control_upload_definite_refusal_still_503_and_cleans_up(upload_caller, broker):
    be, trigger, jobs_store, docs, cleaned, staged = upload_caller
    q, b = broker
    b.connection.error = ConnectionRefusedError(111, "Connection refused")
    with pytest.raises(be.IngestQueueRequired):
        trigger("src-2", staged, "bai.txt", None)
    assert jobs_store.get_job("src-2")["status"] == "error"
    assert docs and docs[0] == ("src-2", "error") and cleaned == [staged]
    assert b.accepted == [] and lifecycle.outstanding()["threads"] == 0


# ---- HTTP boundary + recovery during normal service (PD-004/PD-005) --------

class FakeDocs:
    """Document pipeline states with the same conditional rule as
    repository.fail_if_processing; writes can be made to fail."""

    def __init__(self):
        self.state = {}
        self.writes = []
        self.fail_next = 0

    def create(self, **kw):
        self.state[kw["document_id"]] = "processing"
        return {"filename": kw.get("filename")}

    def fail_if_processing(self, doc_id, error):
        if self.fail_next:
            self.fail_next -= 1
            raise RuntimeError("documents store unavailable")
        cur = self.state.get(doc_id)
        if cur != "processing":
            return cur
        self.state[doc_id] = "error"
        self.writes.append(doc_id)
        return "error"


@pytest.fixture()
def http_upload(tmp_path, monkeypatch, broker):
    """POST /api/documents/upload through the real route and ingest trigger with
    offline doubles: fake broker, real job store (tmp), fake documents store."""
    import importlib
    be = importlib.import_module("app.main")
    from app.domains.documents import repository as _docs
    from app.domains.documents import storage as st
    monkeypatch.setenv("JOBS_DB_PATH", str(tmp_path / "jobs.sqlite"))
    from app.domains.jobs import jobs_store
    jobs_store.init_db()
    fake = FakeDocs()
    cleaned = []
    monkeypatch.setattr(be, "_trigger_background_ingest", _ORIGINAL_TRIGGER)
    monkeypatch.setattr(be, "INGEST_GRAPH", object())
    monkeypatch.setattr(be, "_jobs_create_job", jobs_store.create_job)
    monkeypatch.setattr(be, "_jobs_update_job", jobs_store.update_job)
    monkeypatch.setattr(be, "_jobs_get_job", jobs_store.get_job)
    monkeypatch.setattr(be, "_reserve_usage_context", lambda *a, **k: None)
    monkeypatch.setattr(_docs, "create", fake.create)
    monkeypatch.setattr(_docs, "get", lambda *_a, **_k: {})
    monkeypatch.setattr(_docs, "fail_if_processing", fake.fail_if_processing)
    monkeypatch.setattr(be, "_doc_public", lambda doc_id, row: {"id": doc_id})
    monkeypatch.setattr(be, "_update_source_status",
                        lambda sid, status, **kw: fake.state.__setitem__(sid, status))
    monkeypatch.setattr(be, "_don_file_tam", lambda sid, path: cleaned.append(path))
    monkeypatch.setattr(be, "INPUT_DIR", str(tmp_path))
    monkeypatch.setattr(be, "_current_user_id", lambda: "u-1")
    monkeypatch.setattr(be, "_require_app_user", lambda: ("u-1", None))
    monkeypatch.setattr(st, "is_configured", lambda: False)
    q, b = broker
    monkeypatch.setattr(q, "_job_exists", lambda job_id: job_id in b.accepted)

    def post():
        return be.app.test_client().post(
            "/api/documents/upload",
            data={"file": (io.BytesIO(b"noi dung"), "bai giang.txt")},
            content_type="multipart/form-data")

    class H:
        pass
    h = H()
    h.be, h.q, h.b, h.jobs, h.docs, h.cleaned, h.post, h.tmp = (
        be, q, b, jobs_store, fake, cleaned, post, tmp_path)
    return h


def _recover(h, **kw):
    return h.q.recover_uncertain_sends(finalize=h.be._finalize_lost_send, grace_s=0, **kw)


def _lost_upload(h):
    """An upload whose send started, never reached the broker, and whose reply
    was lost; the broker check is unavailable at send time."""
    h.b.reject_error = TimeoutError("reply lost")
    h.b.fetch_error = TimeoutError("broker unreachable")
    r = h.post()
    assert r.status_code == 202 and r.get_json()["dispatch_state"] == "pending_recovery"
    return r.get_json()["id"]


def test_http_confirmed_upload_is_201(http_upload):
    h = http_upload
    r = h.post()
    assert r.status_code == 201 and r.get_json()["dispatch_state"] == "confirmed"
    assert len(h.b.accepted) == 1 and h.docs.writes == [] and h.cleaned == []


def test_http_lost_send_reaches_one_terminal_state(http_upload):
    h = http_upload
    sid = _lost_upload(h)
    assert h.jobs.get_job(sid)["error_code"] == "send_uncertain"
    assert h.docs.state[sid] == "processing"
    out = _recover(h)
    assert out["claimed"] == [sid] and out["lost_final"] == [sid]
    job = h.jobs.get_job(sid)
    assert (job["status"], job["error_code"]) == ("interrupted", "send_lost")
    assert h.docs.state[sid] == "error" and h.docs.writes == [sid]
    assert h.b.accepted == [] and lifecycle.outstanding()["threads"] == 0
    again = _recover(h)                               # nothing more to do
    assert again["claimed"] == [] and again["lost_final"] == [] and h.docs.writes == [sid]
    assert lifecycle.pending_sends() == []


def test_failed_document_write_is_retried_until_both_states_agree(http_upload):
    """PD-005: the job is claimed but the document write fails. The marker stays
    'finalizing' and the next sweep finishes it; nothing reports it as done early."""
    h = http_upload
    sid = _lost_upload(h)
    h.docs.fail_next = 1
    first = _recover(h)
    assert first["claimed"] == [sid] and first["finalize_pending"] == [sid]
    assert first["lost_final"] == []
    job = h.jobs.get_job(sid)
    assert (job["status"], job["error_code"]) == ("interrupted", "send_lost_finalizing")
    assert h.docs.state[sid] == "processing"
    assert [p[0] for p in lifecycle.pending_sends()] == [sid]      # still open
    second = _recover(h)
    assert second["lost_final"] == [sid] and second["claimed"] == []
    assert h.jobs.get_job(sid)["error_code"] == "send_lost"
    assert h.docs.state[sid] == "error" and h.docs.writes == [sid]
    assert lifecycle.pending_sends() == []


def test_finalizing_marker_survives_a_new_process(http_upload):
    """The retry does not depend on this process's memory."""
    h = http_upload
    sid = _lost_upload(h)
    h.docs.fail_next = 1
    _recover(h)
    lifecycle._reset_for_tests()                      # a restarted worker
    out = _recover(h)
    assert out["lost_final"] == [sid] and h.docs.state[sid] == "error"


def test_retention_keeps_an_unfinished_marker_until_recovery_finishes(http_upload):
    """PD-005 delta: an aged 'finalizing' row survives retention; an aged settled
    row does not; the sweep then finishes the retained one."""
    import sqlite3
    h = http_upload
    sid = _lost_upload(h)
    h.docs.fail_next = 1
    _recover(h)                                       # claimed, finalize failed
    h.jobs.create_job("settled", "ingest", status="pending")
    assert h.jobs.claim_send_lost("settled") and h.jobs.complete_send_lost("settled")
    db = sqlite3.connect(str(h.jobs.db_path()))
    db.execute("UPDATE jobs SET updated_at='2000-01-01T00:00:00+00:00'")
    db.commit()
    db.close()
    assert h.jobs.cleanup_terminal_jobs(retention_days=1) == 1
    assert h.jobs.get_job("settled") is None
    assert h.jobs.get_job(sid)["error_code"] == "send_lost_finalizing"
    lifecycle._reset_for_tests()                      # and no process memory either
    out = _recover(h)
    assert out["lost_final"] == [sid] and h.docs.state[sid] == "error"
    assert h.jobs.get_job(sid)["error_code"] == "send_lost"


def _cold_start(h, monkeypatch, live, queue_on=True):
    """A restarted web process: no process memory, startup reconcile, then the
    first maintenance sweep. The generic document reconcile is a fake that, like
    the real one, sets every processing document outside `bo_qua` to error."""
    from app.domains.documents import repository as _docs

    def docs_reconcile(bo_qua=None):
        skip = set(bo_qua or ())
        hit = [d for d, v in h.docs.state.items() if v == "processing" and d not in skip]
        for d in hit:
            h.docs.state[d] = "error"
        return hit
    monkeypatch.setattr(_docs, "reconcile_interrupted_documents", docs_reconcile)
    monkeypatch.setattr(h.q, "queue_enabled", lambda: queue_on)
    monkeypatch.setattr(h.q, "_live_job_ids", lambda: set(live))
    lifecycle._reset_for_tests()
    accepted_before = list(h.b.accepted)
    rec = h.q.reconcile_interrupted()
    out = _recover(h)
    assert h.b.accepted == accepted_before            # nothing re-sent
    assert lifecycle.outstanding()["threads"] == 0     # nothing run locally
    return rec, out


def _reservation(monkeypatch, rid):
    import app.domains.usage as usage
    releases, state = [], {rid: "reserved"}

    def release(r, **kw):
        if state.get(r) != "reserved":
            return False
        state[r] = "released"
        releases.append(r)
        return True
    monkeypatch.setattr(usage, "release_reservation", release)
    monkeypatch.setattr(usage, "get_reservation", lambda r, **kw: {"status": state.get(r)})
    return releases, state


@pytest.mark.parametrize("queue_on", [True, False])
def test_restart_before_first_sweep_keeps_send_recovery(http_upload, monkeypatch, queue_on):
    """SEND-RECOVERY-PD-001: a persisted unknown send, broker absent, process
    restarts before any sweep. Startup must hand the row to the same durable
    finalization, so job, document and reservation end in one disposition."""
    h = http_upload
    releases, state = _reservation(monkeypatch, "r-cold")
    sid = _lost_upload(h)
    h.jobs.update_job(sid, usage_reservation_id="r-cold")
    rec, out = _cold_start(h, monkeypatch, live=set(), queue_on=queue_on)
    assert rec["send_lost"] == [sid]
    assert out["lost_final"] == [sid]
    job = h.jobs.get_job(sid)
    assert (job["status"], job["error_code"]) == ("interrupted", "send_lost")
    assert h.docs.state[sid] == "error"
    assert releases == ["r-cold"] and state["r-cold"] == "released"
    again = _recover(h)
    assert again["lost_final"] == [] and releases == ["r-cold"]


@pytest.mark.parametrize("queue_on", [True, False])
@pytest.mark.parametrize("failure", ["listing", "claim"])
def test_restart_with_a_failed_specialized_claim_fails_closed(
        http_upload, monkeypatch, queue_on, failure):
    """SEND-RECOVERY-PD-001 delta: the startup pre-pass is best-effort. If listing
    the tagged rows or one claim fails, the generic writes must still leave the
    tagged row (and its document) to send recovery, and the next maintenance
    sweep finishes it once, without a re-send."""
    h = http_upload
    releases, state = _reservation(monkeypatch, "r-fail")
    sid = _lost_upload(h)
    h.jobs.update_job(sid, usage_reservation_id="r-fail")
    real_list, real_claim = h.jobs.list_send_uncertain_jobs, h.jobs.claim_send_lost
    startup = {"on": True}

    def flaky_list():
        if startup["on"] and failure == "listing":
            raise OSError("db busy")
        return real_list()

    def flaky_claim(job_id):
        if startup["on"] and failure == "claim":
            raise OSError("db busy")
        return real_claim(job_id)
    monkeypatch.setattr(h.jobs, "list_send_uncertain_jobs", flaky_list)
    monkeypatch.setattr(h.jobs, "claim_send_lost", flaky_claim)
    from app.domains.documents import repository as _docs

    def docs_reconcile(bo_qua=None):
        skip = set(bo_qua or ())
        hit = [d for d, v in h.docs.state.items() if v == "processing" and d not in skip]
        for d in hit:
            h.docs.state[d] = "error"
        return hit
    monkeypatch.setattr(_docs, "reconcile_interrupted_documents", docs_reconcile)
    monkeypatch.setattr(h.q, "queue_enabled", lambda: queue_on)
    monkeypatch.setattr(h.q, "_live_job_ids", lambda: set())
    lifecycle._reset_for_tests()
    rec = h.q.reconcile_interrupted()
    assert rec["send_lost"] == []
    job = h.jobs.get_job(sid)
    assert (job["status"], job["error_code"]) == ("pending", "send_uncertain")
    assert h.docs.state[sid] == "processing" and releases == []
    assert rec.get("interrupted", []) == []
    startup["on"] = False                               # the store recovers
    out = _recover(h)
    assert out["claimed"] == [sid] and out["lost_final"] == [sid]
    job = h.jobs.get_job(sid)
    assert (job["status"], job["error_code"]) == ("interrupted", "send_lost")
    assert h.docs.state[sid] == "error" and releases == ["r-fail"]
    assert h.b.accepted == [] and lifecycle.outstanding()["threads"] == 0
    assert _recover(h)["lost_final"] == [] and releases == ["r-fail"]


def test_generic_startup_writes_skip_tagged_rows(jobs_db):
    js = jobs_db
    js.create_job("tagged", "ingest", status="pending")
    assert js.mark_send_uncertain("tagged") == "send_uncertain"
    js.create_job("plain", "ingest", status="pending")
    js.mark_interrupted_jobs()
    assert js.get_job("plain")["status"] == "interrupted"
    assert js.get_job("tagged")["status"] == "pending"
    js.create_job("plain2", "ingest", status="running")
    assert js.mark_reconciled("plain2") is True
    assert js.mark_reconciled("tagged") is False
    assert js.get_job("tagged")["error_code"] == "send_uncertain"


def test_restart_with_the_broker_holding_the_job_leaves_it_to_the_worker(
        http_upload, monkeypatch):
    h = http_upload
    releases, state = _reservation(monkeypatch, "r-held")
    h.b.accept_then_error = TimeoutError("reply lost")
    h.b.fetch_error = TimeoutError("broker unreachable")
    r = h.post()
    assert r.status_code == 202
    sid = r.get_json()["id"]
    h.jobs.update_job(sid, usage_reservation_id="r-held")
    rec, out = _cold_start(h, monkeypatch, live={sid})
    assert rec["send_lost"] == [] and rec["interrupted"] == []
    assert out["broker_has_it"] == [sid] and out["claimed"] == []
    job = h.jobs.get_job(sid)
    assert job["status"] == "pending" and job["error_code"] is None
    assert h.docs.state[sid] == "processing" and releases == []
    assert h.b.accepted == [sid]


def test_stuck_sweep_leaves_a_send_of_unknown_outcome_to_recovery(jobs_db):
    import sqlite3
    js = jobs_db
    js.create_job("uncertain", "ingest", status="processing")
    assert js.mark_send_uncertain("uncertain") == "send_uncertain"
    js.create_job("plain", "ingest", status="processing")      # control
    db = sqlite3.connect(str(js.db_path()))
    db.execute("UPDATE jobs SET updated_at='2000-01-01T00:00:00+00:00'")
    db.commit()
    db.close()
    assert js.sweep_stuck_jobs(stuck_after_seconds=60) == 1
    assert js.get_job("plain")["status"] == "interrupted"
    row = js.get_job("uncertain")
    assert (row["status"], row["error_code"]) == ("processing", "send_uncertain")


def test_terminal_job_winner_is_not_overwritten(http_upload):
    """The worker finished the job before the sweep: the claim loses, the
    document is not touched."""
    h = http_upload
    sid = _lost_upload(h)
    h.jobs.update_job(sid, status="done")
    h.docs.state[sid] = "ready"
    out = _recover(h)
    assert out["not_claimed"] == [sid] and out["claimed"] == []
    assert h.jobs.get_job(sid)["status"] == "done"
    assert h.docs.state[sid] == "ready" and h.docs.writes == []
    assert lifecycle.pending_sends() == []


def test_document_moved_on_is_not_overwritten(http_upload):
    h = http_upload
    sid = _lost_upload(h)
    h.docs.state[sid] = "ready"                       # another writer finished it
    out = _recover(h)
    assert out["lost_final"] == [sid]
    assert h.docs.state[sid] == "ready" and h.docs.writes == []


def test_competing_sweeps_claim_once(http_upload, monkeypatch):
    h = http_upload
    sid = _lost_upload(h)
    gate = threading.Barrier(2)

    def exists(job_id):
        gate.wait(5)                                  # both sweeps decide together
        return False
    monkeypatch.setattr(h.q, "_job_exists", exists)
    outs = []
    sweeps = [threading.Thread(target=lambda: outs.append(_recover(h))) for _ in range(2)]
    for t in sweeps:
        t.start()
    for t in sweeps:
        t.join(10)
    claimed = [j for o in outs for j in o["claimed"]]
    assert claimed == [sid]
    assert sorted(j for o in outs for j in o["not_claimed"]) == [sid]
    assert h.docs.writes == [sid] and h.jobs.get_job(sid)["error_code"] == "send_lost"


def test_reservation_released_once_and_input_kept(http_upload, monkeypatch):
    h = http_upload
    import app.domains.usage as usage
    releases, state = [], {"r-1": "reserved"}

    def release(rid, **kw):
        if state.get(rid) != "reserved":
            return False
        state[rid] = "released"
        releases.append(rid)
        return True
    monkeypatch.setattr(usage, "release_reservation", release)
    monkeypatch.setattr(usage, "get_reservation", lambda rid, **kw: {"status": state.get(rid)})
    sid = _lost_upload(h)
    h.jobs.update_job(sid, usage_reservation_id="r-1")
    staged = [p for p in h.tmp.iterdir() if p.is_file() and p.suffix == ".txt"]
    _recover(h)
    _recover(h)
    assert releases == ["r-1"] and state["r-1"] == "released"
    assert staged and all(p.exists() for p in staged) and h.cleaned == []


def test_reservation_release_failure_keeps_it_retryable(http_upload, monkeypatch):
    h = http_upload
    import app.domains.usage as usage
    calls = {"n": 0}

    def release(rid, **kw):
        calls["n"] += 1
        return calls["n"] > 1
    monkeypatch.setattr(usage, "release_reservation", release)
    monkeypatch.setattr(usage, "get_reservation", lambda rid, **kw: {"status": "reserved"})
    sid = _lost_upload(h)
    h.jobs.update_job(sid, usage_reservation_id="r-2")
    first = _recover(h)
    assert first["finalize_pending"] == [sid]
    assert h.jobs.get_job(sid)["error_code"] == "send_lost_finalizing"
    second = _recover(h)
    assert second["lost_final"] == [sid] and h.jobs.get_job(sid)["error_code"] == "send_lost"


def test_http_broker_has_it_is_left_to_the_worker(http_upload):
    h = http_upload
    h.b.accept_then_error = TimeoutError("reply lost")
    h.b.fetch_error = TimeoutError("broker unreachable")
    r = h.post()
    assert r.status_code == 202 and r.get_json()["dispatch_state"] == "pending_recovery"
    sid = r.get_json()["id"]
    out = _recover(h)
    assert out["broker_has_it"] == [sid] and out["claimed"] == []
    job = h.jobs.get_job(sid)
    assert job["status"] == "pending" and job["error_code"] is None
    assert h.docs.writes == [] and h.cleaned == [] and h.b.accepted == [sid]


def test_http_unknown_outcome_is_settled_from_the_process_record(http_upload, monkeypatch):
    h = http_upload
    monkeypatch.setattr(h.be, "_jobs_create_job", lambda *a, **k: None)   # no job row
    h.b.reject_error = TimeoutError("reply lost")
    h.b.fetch_error = TimeoutError("broker unreachable")
    r = h.post()
    assert r.status_code == 202 and r.get_json()["dispatch_state"] == "unknown"
    sid = r.get_json()["id"]
    receipt = lifecycle.drain(0.0)
    assert receipt["send_unresolved"] == 1 and receipt["all_accounted"] is False
    h.docs.fail_next = 1
    first = _recover(h)
    assert first["finalize_pending"] == [sid]
    assert [p[0] for p in lifecycle.pending_sends()] == [sid]
    second = _recover(h)
    assert second["lost_final"] == [sid] and h.docs.state[sid] == "error"
    assert lifecycle.pending_sends() == []


def test_recovery_with_broker_unreachable_changes_nothing(http_upload, monkeypatch):
    h = http_upload
    sid = _lost_upload(h)
    monkeypatch.setattr(h.q, "_job_exists", lambda job_id: (_ for _ in ()).throw(
        TimeoutError("broker down")))
    out = _recover(h)
    assert out["skipped"] is True and out["claimed"] == [] and h.docs.writes == []
    assert h.jobs.get_job(sid)["error_code"] == "send_uncertain"


def test_recovery_waits_for_the_grace_period(http_upload):
    h = http_upload
    _lost_upload(h)
    out = h.q.recover_uncertain_sends(finalize=h.be._finalize_lost_send, grace_s=3600)
    assert out["checked"] == 0 and h.docs.writes == []


def test_http_definite_refusal_is_503_and_cleans_up(http_upload):
    h = http_upload
    h.b.connection.error = ConnectionRefusedError(111, "Connection refused")
    r = h.post()
    assert r.status_code == 503
    assert list(h.docs.state.values()) == ["error"] and len(h.cleaned) == 1
    assert h.b.accepted == [] and lifecycle.pending_sends() == []


def test_fail_if_processing_on_the_real_documents_store():
    """Row-locked conditional write on the real repository (needs the test DB)."""
    import uuid as _uuid
    from app.domains.documents import repository as _docs
    try:
        a, b = str(_uuid.uuid4()), str(_uuid.uuid4())
        _docs.create(document_id=a, filename="a.txt", file_type="txt", file_path="/x/a",
                     user_id=None)
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"documents database not available: {type(exc).__name__}")
    _docs.create(document_id=b, filename="b.txt", file_type="txt", file_path="/x/b",
                 user_id=None)
    _docs.update_status(b, "ready", progress=1.0)
    assert _docs.fail_if_processing(a, "lost") == "error"
    assert _docs.fail_if_processing(a, "lost") == "error"      # idempotent
    assert _docs.fail_if_processing(b, "lost") == "ready"      # winner kept
    assert (_docs.get(b) or {}).get("status") != "failed"
    assert _docs.fail_if_processing(str(_uuid.uuid4()), "lost") is None


# ---- stored disposition (real job store) -----------------------------------

@pytest.fixture()
def jobs_db(tmp_path, monkeypatch):
    monkeypatch.setenv("JOBS_DB_PATH", str(tmp_path / "jobs.sqlite"))
    from app.domains.jobs import jobs_store
    jobs_store.init_db()
    return jobs_store


def test_mark_is_conditional_and_read_back(jobs_db):
    jobs_db.create_job("run", "query", status="running")
    jobs_db.create_job("fin", "query", status="running")
    jobs_db.update_job("fin", status="done")
    assert jobs_db.mark_interrupted_if_active("run", "drain_cut") == "interrupted"
    assert jobs_db.mark_interrupted_if_active("fin", "drain_cut") == "done"   # no overwrite
    assert jobs_db.mark_interrupted_if_active("missing", "drain_cut") is None
    assert jobs_db.get_job("run")["error_code"] == "drain_cut"


def test_handoff_tags_the_active_row_and_reads_it_back(jobs_db):
    jobs_db.create_job("u1", "ingest", status="pending")
    jobs_db.create_job("u2", "ingest", status="done")
    assert jobs_db.mark_send_uncertain("u1") == "send_uncertain"
    assert jobs_db.get_job("u1")["status"] == "pending"      # status unchanged
    assert jobs_db.mark_send_uncertain("u2") is None         # finished: nothing to hand off
    assert jobs_db.mark_send_uncertain("missing") is None
    assert lifecycle.hand_off("u1") is True and lifecycle.hand_off("missing") is False


def test_cut_and_refused_jobs_are_not_picked_up_again(jobs_db):
    jobs_db.create_job("cut", "query", status="running")
    jobs_db.create_job("ref", "query", status="pending")
    stop = threading.Event()
    lifecycle.start_background(lambda: stop.wait(10), job_id="cut")
    receipt = lifecycle.drain(0.1)
    with pytest.raises(lifecycle.DispatchRefused):
        lifecycle.start_background(lambda: None, job_id="ref")
    assert receipt["cut_status"] == {"cut": "interrupted"} and receipt["all_accounted"]
    active = {jid for jid, _t in jobs_db.list_active_jobs()}
    assert not active & {"cut", "ref"}
    assert jobs_db.get_job("ref")["status"] == "interrupted"
    stop.set()


# ---- RQ path through the same boundary -------------------------------------

def test_enqueue_job_rq_send_obeys_the_boundary(store, monkeypatch):
    from app.jobs import queue as q
    sent = []

    class FakeQueue:
        def enqueue(self, func, *args, **kwargs):
            sent.append(kwargs.get("job_id"))
    monkeypatch.setattr(q, "queue_enabled", lambda: True)
    monkeypatch.setattr(q, "get_queue", lambda name: FakeQueue())
    assert q.enqueue_job(lambda: None, (), queue="ingest", job_id="before")["mode"] == "rq"
    lifecycle.begin_drain()
    assert q.enqueue_job(lambda: None, (), queue="ingest", job_id="draining")["mode"] == "rq"
    lifecycle.drain(0.0)
    with pytest.raises(lifecycle.DispatchRefused):
        q.enqueue_job(lambda: None, (), queue="ingest", job_id="closed")
    assert sent == ["before", "draining"]
    assert store == [("closed", "drain_refused")]


def test_enqueue_job_thread_path_is_tracked(store, monkeypatch):
    from app.jobs import queue as q
    monkeypatch.setattr(q, "queue_enabled", lambda: False)
    ran = threading.Event()
    assert q.enqueue_job(ran.set, (), queue="ingest", job_id="t1")["mode"] == "thread"
    receipt = lifecycle.drain(2.0)
    assert ran.is_set() and receipt["dispatched_total"] == 1 and receipt["all_accounted"]


# ---- web app while draining -----------------------------------------------

@pytest.fixture()
def green_readiness(monkeypatch):
    import app.main as main
    monkeypatch.setattr(main, "QUERY_GRAPH", object())
    monkeypatch.setattr(main, "_admission_available", lambda: None)
    monkeypatch.setattr(main, "_queue_stats_safe", lambda: {})
    for name in ("SKIP_MODEL_LOAD", "RATE_LIMIT_REQUIRE_REDIS", "REDIS_URL", "PROCESS_ROLE"):
        monkeypatch.delenv(name, raising=False)


def test_readiness_refuses_while_draining(client, green_readiness):
    assert client.get("/ready").status_code == 200  # control
    lifecycle.begin_drain()
    resp = client.get("/ready")
    assert resp.status_code == 503
    assert resp.get_json()["reason"] == "draining"


def test_state_changing_requests_are_refused_while_draining(client):
    lifecycle.begin_drain()
    resp = client.post("/query", json={"query": "x"})
    assert resp.status_code == 503
    assert resp.headers["Retry-After"] == "30"
    assert resp.get_json()["error"] == "draining"


def test_reads_keep_working_while_draining(client):
    lifecycle.begin_drain()
    assert client.get("/health").status_code == 200


def test_control_post_is_not_refused_when_not_draining(client):
    resp = client.post("/query", json={})
    assert resp.status_code != 503 or (resp.get_json() or {}).get("error") != "draining"


def test_admitted_request_is_released_at_teardown(client):
    client.post("/query", json={})
    assert lifecycle._s.admitted == 0
    client.get("/health")
    assert lifecycle._s.admitted == 0


# ---- signal handler ownership ----------------------------------------------

_PROBE_HANDLER = (
    "import signal, app.main as m;"
    "h = signal.getsignal(signal.SIGTERM);"
    "print('app' if h is m._handle_sigterm else 'other')"
)


def _handler_owner(extra_env: dict) -> str:
    env = {**os.environ, "SKIP_MODEL_LOAD": "1", "MEMVID_DISABLE_LC_DEFAULTS": "1",
           "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("MEMVID_UNDER_GUNICORN", None)
    env.update(extra_env)
    out = subprocess.run([sys.executable, "-c", _PROBE_HANDLER], cwd=BE_DIR, env=env,
                         capture_output=True, text=True, timeout=180)
    assert out.returncode == 0, out.stderr[-2000:]
    return out.stdout.strip().splitlines()[-1]


def test_app_does_not_take_sigterm_from_gunicorn():
    assert _handler_owner({"MEMVID_UNDER_GUNICORN": "1"}) == "other"


def test_control_direct_run_keeps_the_app_handler():
    assert _handler_owner({}) == "app"


# ---- end to end under gunicorn ---------------------------------------------

_PROBE_APP = textwrap.dedent('''
    import atexit, sys, time, uuid
    from flask import request
    from app import lifecycle
    from app.main import app
    from app.domains.jobs import jobs_store

    @app.get("/__drain_probe/start")
    def _start():
        jid = "probe-" + uuid.uuid4().hex[:8]
        secs = float(request.args.get("secs", "3"))
        jobs_store.create_job(jid, "query", status="running")
        pool = request.args.get("pool") == "1"
        def work():
            time.sleep(secs)
            if pool:   # like LangGraph: the job submits to a thread pool late in its run
                from concurrent.futures import ThreadPoolExecutor
                with ThreadPoolExecutor(1) as ex:
                    ex.submit(lambda: None).result()
            jobs_store.update_job(jid, status="done")
        lifecycle.start_background(work, name="probe-job", job_id=jid)
        return jid

    # atexit runs only after Python has joined every non-daemon thread, so this
    # line proves the worker left on its own; a SIGKILL from the master (which
    # gunicorn does not always log) leaves no line.
    atexit.register(lambda: (sys.stdout.write("probe_clean_exit\\n"), sys.stdout.flush()))
''')


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _run_gunicorn_and_stop(tmp_path: Path, job_secs: float, graceful: int, pool: bool = False,
                           lock_store: bool = False):
    gunicorn = Path(sys.executable).with_name("gunicorn")
    if not gunicorn.exists():
        pytest.skip("gunicorn not installed in this environment")
    import urllib.request
    (tmp_path / "drain_probe_app.py").write_text(_PROBE_APP)
    db = tmp_path / "jobs.sqlite"
    port = _free_port()
    env = {**os.environ, "SKIP_MODEL_LOAD": "1", "MEMVID_DISABLE_LC_DEFAULTS": "1",
           "PYTHONDONTWRITEBYTECODE": "1", "JOBS_DB_PATH": str(db),
           "GUNICORN_GRACEFUL_TIMEOUT": str(graceful),
           "PYTHONPATH": os.pathsep.join([str(tmp_path), str(BE_DIR)])}
    env.pop("MEMVID_UNDER_GUNICORN", None)
    env.pop("PROCESS_ROLE", None)
    log = tmp_path / "gunicorn.log"
    with open(log, "w") as fh:
        proc = subprocess.Popen(
            [str(gunicorn), "-c", "gunicorn.conf.py", "-w", "1", "-k", "gthread",
             "--threads", "4", "-b", f"127.0.0.1:{port}", "--timeout", "300",
             "--graceful-timeout", str(graceful), "drain_probe_app:app"],
            cwd=BE_DIR, env=env, stdout=fh, stderr=subprocess.STDOUT)
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(240):
            try:
                urllib.request.urlopen(base + "/health", timeout=2)
                break
            except Exception:
                time.sleep(0.5)
        else:
            pytest.fail("gunicorn did not start:\n" + log.read_text()[-3000:])
        jid = urllib.request.urlopen(f"{base}/__drain_probe/start?secs={job_secs}&pool={int(pool)}",
                                     timeout=5).read().decode()
        time.sleep(0.5)
        locker = None
        if lock_store:   # another writer holds the job store's write lock throughout
            locker = sqlite3.connect(db, timeout=1, isolation_level=None)
            locker.execute("BEGIN IMMEDIATE")
        t0 = time.monotonic()
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=graceful + 30)
        elapsed = time.monotonic() - t0
        if locker is not None:
            locker.execute("ROLLBACK")
            locker.close()
    finally:
        if proc.poll() is None:
            proc.kill()
    status = sqlite3.connect(db).execute(
        "select status from jobs where job_id=?", (jid,)).fetchone()[0]
    return status, elapsed, proc.returncode, log.read_text()


@pytest.mark.timeout(240)
def test_gunicorn_sigterm_waits_for_a_running_job(tmp_path):
    status, elapsed, code, log = _run_gunicorn_and_stop(tmp_path, job_secs=4, graceful=30)
    assert status == "done", log[-3000:]
    assert 3.0 <= elapsed < 30, (elapsed, log[-3000:])
    assert code == 0
    assert "drain_done" in log and "finished=1" in log and "all_accounted=True" in log


@pytest.mark.timeout(240)
def test_gunicorn_sigterm_records_a_job_cut_by_the_budget(tmp_path):
    status, elapsed, code, log = _run_gunicorn_and_stop(tmp_path, job_secs=60, graceful=6)
    assert status == "interrupted", log[-3000:]
    assert elapsed < 6 + 5, (elapsed, log[-3000:])
    assert "cut_recorded=1" in log and "all_accounted=True" in log, log[-3000:]
    assert code == 0 and "probe_clean_exit" in log, log[-3000:]


@pytest.mark.timeout(240)
def test_gunicorn_drain_runs_before_interpreter_shutdown(tmp_path):
    """L-M1-4 finding: the drain ran in atexit, after Python had stopped thread
    pools, so a job that submits to a pool during the drain (as LangGraph does)
    failed and its document ended in error. The drain now runs in worker_exit."""
    status, elapsed, code, log = _run_gunicorn_and_stop(tmp_path, job_secs=3, graceful=30, pool=True)
    assert status == "done", log[-3000:]
    assert code == 0
    assert "finished=1" in log and "finished_left_active=0" in log and "all_accounted=True" in log, log[-3000:]


def test_worker_exit_hook_drains_only_in_the_worker(monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("gconf", BE_DIR / "gunicorn.conf.py")
    gconf = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gconf)
    calls = []
    monkeypatch.setattr(lifecycle, "drain", lambda budget: calls.append(budget))

    class W:
        pass
    master_side = W(); master_side.pid = os.getpid() + 1      # the master reaping a worker
    gconf.worker_exit(None, master_side)
    assert calls == []
    worker_side = W(); worker_side.pid = os.getpid()
    gconf.worker_exit(None, worker_side)
    assert len(calls) == 1


def test_finished_thread_that_left_its_job_active_is_recorded(store):
    """A thread can end without its job's own terminal write (it raised first).
    drain() records that job interrupted instead of reporting it as done."""
    states = {"j-ok": "done", "j-left": "running"}
    marked = []
    lifecycle.read_job = lambda jid: states.get(jid)

    def mark(jid, code):
        marked.append((jid, code))
        states[jid] = "interrupted"
        return "interrupted"
    lifecycle.mark_job = mark
    gate = threading.Event()
    for jid in ("j-ok", "j-left"):
        lifecycle.start_background(gate.wait, job_id=jid)
    lifecycle.begin_drain()
    threading.Timer(0.2, gate.set).start()
    r = lifecycle.drain(5.0)
    assert r["finished"] == 2 and r["finished_left_active"] == 1
    assert r["finished_left_active_unrecorded"] == 0 and r["all_accounted"] is True
    assert marked == [("j-left", "drain_finished_active")]


def test_finished_left_active_that_cannot_be_recorded_breaks_all_accounted(store):
    lifecycle.read_job = lambda jid: "running"

    def mark(jid, code):
        raise OSError("db down")
    lifecycle.mark_job = mark
    gate = threading.Event()
    lifecycle.start_background(gate.wait, job_id="j-left")
    lifecycle.begin_drain()
    threading.Timer(0.2, gate.set).start()
    r = lifecycle.drain(5.0)
    assert r["finished_left_active"] == 1 and r["finished_left_active_unrecorded"] == 1
    assert r["all_accounted"] is False



def test_job_left_active_by_a_thread_that_retires_before_the_snapshot_is_recorded(store):
    """DRAIN-PD-006: the thread finishes while an admitted request still holds the
    drain open, so it is gone from the close snapshot; its active job must still be
    recorded. A normally completed job (control) is left alone."""
    states = {"j-left": "running", "j-ok": "done"}
    marked = []
    lifecycle.read_job = lambda jid: states.get(jid)

    def mark(jid, code):
        marked.append((jid, code))
        states[jid] = "interrupted"
        return "interrupted"
    lifecycle.mark_job = mark
    gate = threading.Event()
    lifecycle.start_background(gate.wait, job_id="j-left")
    lifecycle.start_background(gate.wait, job_id="j-ok")
    assert lifecycle.admit_request()                  # a request admitted before SIGTERM
    lifecycle.begin_drain()
    gate.set()                                         # both threads finish during the drain
    deadline = time.time() + 5
    while lifecycle.outstanding()["threads"] and time.time() < deadline:
        time.sleep(0.01)
    assert lifecycle.outstanding()["threads"] == 0    # retired before the snapshot
    threading.Timer(0.2, lifecycle.release_request).start()
    r = lifecycle.drain(5.0)
    assert r["threads_at_close"] == 0
    assert r["finished_left_active"] == 1 and r["finished_left_active_unrecorded"] == 0
    assert marked == [("j-left", "drain_finished_active")]
    assert r["all_accounted"] is True


def test_unreadable_store_for_a_retired_job_still_tries_the_mark(store):
    lifecycle.read_job = lambda jid: (_ for _ in ()).throw(OSError("db down"))
    marked = []

    def mark(jid, code):
        marked.append(jid)
        return "interrupted"
    lifecycle.mark_job = mark
    gate = threading.Event()
    lifecycle.start_background(gate.wait, job_id="j-x")
    lifecycle.begin_drain()
    gate.set()
    r = lifecycle.drain(5.0)
    assert marked == ["j-x"] and r["finished_left_active"] == 1 and r["all_accounted"] is True


def test_thread_finishing_before_drain_is_not_rechecked(store):
    """Normal service: a thread that ends while the process is open is not part of
    the drain's accounting."""
    lifecycle.read_job = lambda jid: "running"
    marked = []
    lifecycle.mark_job = lambda jid, code: marked.append(jid) or "interrupted"
    t = lifecycle.start_background(lambda: None, job_id="j-early")
    t.join(5)
    r = lifecycle.drain(1.0)
    assert marked == [] and r["finished_left_active"] == 0


def test_slow_store_does_not_hold_the_drain_past_its_io_window(store):
    """Personal Dot 6432630746: dispositions after the deadline are synchronous
    store calls. A store that hangs must not hold the process past the window."""
    def slow_mark(jid, code):
        time.sleep(5)
        return "interrupted"
    lifecycle.mark_job = slow_mark
    gate = threading.Event()
    lifecycle.start_background(gate.wait, job_id="j-cut")
    lifecycle.begin_drain()
    t0 = time.monotonic()
    r = lifecycle.drain(0.2, io_seconds=0.5)
    took = time.monotonic() - t0
    gate.set()
    assert took < 1.5, took
    assert r["cut_unrecorded"] == 1 and r["cut_status"] == {"j-cut": "store_timeout"}
    assert r["settle_timed_out"] is True and r["all_accounted"] is False


def test_slow_read_leaves_finished_jobs_unchecked_and_unaccounted(store):
    lifecycle.read_job = lambda jid: (time.sleep(5), "done")[1]
    gate = threading.Event()
    lifecycle.start_background(gate.wait, job_id="j-fin")
    lifecycle.begin_drain()
    threading.Timer(0.05, gate.set).start()
    t0 = time.monotonic()
    r = lifecycle.drain(1.0, io_seconds=0.3)
    assert time.monotonic() - t0 < 2.0
    assert r["finished"] == 1 and r["finished_unchecked"] == 1
    assert r["finished_left_active_unrecorded"] == 1 and r["all_accounted"] is False


def test_fast_store_settles_inside_the_window(store):
    gate = threading.Event()
    lifecycle.start_background(gate.wait, job_id="j-cut")
    lifecycle.begin_drain()
    r = lifecycle.drain(0.2, io_seconds=0.5)
    gate.set()
    assert r["settle_timed_out"] is False and r["cut_recorded"] == 1 and r["all_accounted"] is True


@pytest.mark.timeout(240)
def test_gunicorn_exits_before_the_kill_when_the_job_store_is_locked(tmp_path):
    """Real SQLite job store, write-locked by another connection for the whole
    stop: the drain gives up on the dispositions inside its window, reports them
    unrecorded, and the worker exits on its own before graceful_timeout."""
    status, elapsed, code, log = _run_gunicorn_and_stop(tmp_path, job_secs=60, graceful=6,
                                                        lock_store=True)
    # elapsed also counts the master's own shutdown, so it only gets a loose bound;
    # the clean-exit line is what shows the worker was not killed.
    assert code == 0 and "probe_clean_exit" in log, log[-3000:]
    assert elapsed < 6 + 3, (elapsed, log[-3000:])
    assert "cut_unrecorded=1" in log and "settle_timed_out=True" in log, log[-3000:]
    assert "all_accounted=False" in log, log[-3000:]
    assert status == "running"     # left for the startup reconcile, as reported


def test_no_new_store_operation_starts_after_the_cutoff(store):
    """DRAIN-PD-007: the first disposition blocks past the I/O cutoff; the receipt
    fails closed, and once the first returns the helper starts no second one."""
    release, entered = threading.Event(), threading.Event()
    calls = []

    def blocking_mark(jid, code):
        calls.append(jid)
        entered.set()
        release.wait(10)
        return "interrupted"
    lifecycle.mark_job = blocking_mark
    gates = [threading.Event(), threading.Event()]
    lifecycle.start_background(gates[0].wait, job_id="j-first")
    lifecycle.start_background(gates[1].wait, job_id="j-second")
    lifecycle.begin_drain()
    r = lifecycle.drain(0.1, io_seconds=0.3)
    assert entered.is_set() and len(calls) == 1
    assert r["cut_unrecorded"] == 2 and r["settle_timed_out"] is True and r["all_accounted"] is False
    assert set(r["cut_status"].values()) == {"store_timeout"}
    release.set()
    lifecycle._last_settler.join(5)
    assert not lifecycle._last_settler.is_alive()
    assert len(calls) == 1, calls          # no second operation after the cutoff
    for g in gates:
        g.set()


def test_late_result_does_not_change_the_receipt(store):
    release = threading.Event()
    lifecycle.mark_job = lambda jid, code: (release.wait(10), "interrupted")[1]
    gate = threading.Event()
    lifecycle.start_background(gate.wait, job_id="j-late")
    lifecycle.begin_drain()
    r = lifecycle.drain(0.1, io_seconds=0.2)
    release.set()
    lifecycle._last_settler.join(5)
    assert r["cut_status"] == {"j-late": "store_timeout"} and r["cut_recorded"] == 0
    gate.set()
