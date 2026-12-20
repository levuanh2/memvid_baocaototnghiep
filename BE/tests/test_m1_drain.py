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
    assert lifecycle.drain_budget_seconds() == 27.0
    monkeypatch.setenv("GUNICORN_GRACEFUL_TIMEOUT", "2")
    assert lifecycle.drain_budget_seconds() == 0.0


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
def broker(monkeypatch):
    """Fake RQ queue whose enqueue can be held, failed or timed out."""
    from app.jobs import queue as q

    class Broker:
        def __init__(self):
            self.entered = threading.Event()
            self.release = threading.Event()
            self.release.set()
            self.error = None
            self.accepted = []

        def enqueue(self, func, *args, **kwargs):
            self.entered.set()
            self.release.wait(10)
            if self.error is not None:
                raise self.error
            self.accepted.append(kwargs.get("job_id"))
    b = Broker()
    monkeypatch.setattr(q, "queue_enabled", lambda: True)
    monkeypatch.setattr(q, "get_queue", lambda name: b)
    return q, b


def test_send_in_flight_at_drain_finishes_and_is_counted_sent(store, broker):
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
    assert (r["sends_at_close"], r["sent"], r["send_uncertain"]) == (1, 1, 0)
    assert r["all_accounted"] is True and b.accepted == ["s1"]


def test_send_still_in_flight_at_deadline_is_uncertain_and_not_retried(store, broker, capsys):
    q, b = broker
    b.release.clear()
    lifecycle.begin_drain()
    results = []

    def send():
        try:
            results.append(q.enqueue_job(lambda: None, (), job_id="s2"))
        except Exception as exc:  # noqa: BLE001
            results.append(exc)
    sender = threading.Thread(target=send)
    sender.start()
    assert b.entered.wait(5)
    receipt = lifecycle.drain(0.3)
    assert receipt["send_uncertain"] == 1 and receipt["send_uncertain_ids"] == ["s2"]
    assert receipt["all_accounted"] is False
    assert store == []                          # not marked: RQ may hold it
    b.release.set()                             # the broker acknowledges late
    sender.join(5)
    assert results == [{"mode": "rq"}] and b.accepted == ["s2"]
    assert "late_send job=s2 outcome=sent" in capsys.readouterr().out
    assert lifecycle.outstanding()["threads"] == 0  # no fallback thread started


def test_send_timeout_while_draining_is_uncertain_without_fallback(store, broker):
    q, b = broker
    b.release.clear()
    b.error = TimeoutError("broker ack timed out")
    lifecycle.begin_drain()
    errors = []

    def send():
        try:
            q.enqueue_job(lambda: None, (), job_id="s3")
        except q.EnqueueFailed as exc:
            errors.append(exc)
    sender = threading.Thread(target=send)
    sender.start()
    assert b.entered.wait(5)
    receipts = []
    drainer = threading.Thread(target=lambda: receipts.append(lifecycle.drain(5.0)))
    drainer.start()
    time.sleep(0.1)
    b.release.set()
    sender.join(5)
    drainer.join(5)
    r = receipts[0]
    assert len(errors) == 1                      # surfaced, not run locally as well
    assert (r["sent"], r["send_failed"], r["send_uncertain"]) == (0, 0, 1)
    assert r["threads_at_close"] == 0 and r["all_accounted"] is False


def test_send_definite_failure_falls_back_to_a_tracked_thread(store, broker):
    q, b = broker
    b.error = ValueError("cannot serialise")
    ran = threading.Event()
    lifecycle.begin_drain()
    assert q.enqueue_job(ran.set, (), job_id="s4")["mode"] == "thread_fallback"
    receipt = lifecycle.drain(5.0)
    assert ran.is_set()
    assert receipt["all_accounted"] is True and receipt["send_uncertain"] == 0


def test_classify_send_error():
    class RedisTimeout(Exception):
        pass
    RedisTimeout.__name__ = "TimeoutError"
    assert lifecycle.classify_send_error(TimeoutError()) == lifecycle.UNCERTAIN
    assert lifecycle.classify_send_error(ConnectionResetError()) == lifecycle.UNCERTAIN
    assert lifecycle.classify_send_error(RedisTimeout()) == lifecycle.UNCERTAIN
    assert lifecycle.classify_send_error(ValueError()) == lifecycle.FAILED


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
    import time, uuid
    from flask import request
    from app import lifecycle
    from app.main import app
    from app.domains.jobs import jobs_store

    @app.get("/__drain_probe/start")
    def _start():
        jid = "probe-" + uuid.uuid4().hex[:8]
        secs = float(request.args.get("secs", "3"))
        jobs_store.create_job(jid, "query", status="running")
        def work():
            time.sleep(secs)
            jobs_store.update_job(jid, status="done")
        lifecycle.start_background(work, name="probe-job", job_id=jid)
        return jid
''')


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _run_gunicorn_and_stop(tmp_path: Path, job_secs: float, graceful: int):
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
        jid = urllib.request.urlopen(f"{base}/__drain_probe/start?secs={job_secs}",
                                     timeout=5).read().decode()
        time.sleep(0.5)
        t0 = time.monotonic()
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=graceful + 30)
        elapsed = time.monotonic() - t0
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
