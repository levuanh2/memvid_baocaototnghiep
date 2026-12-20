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


# ---- lifecycle.drain -------------------------------------------------------

def test_drain_waits_for_a_job_that_finishes_within_budget():
    done = threading.Event()
    lifecycle.start_background(lambda: (time.sleep(0.3), done.set()))
    calls = []
    receipt = lifecycle.drain(5.0, lambda: calls.append("reconcile"))
    assert done.is_set()
    assert receipt["finished"] == 1 and receipt["cut"] == 0
    assert receipt["reconciled"] is True and calls == ["reconcile"]


def test_drain_cuts_a_job_past_budget_and_still_reconciles():
    stop = threading.Event()
    lifecycle.start_background(lambda: stop.wait(10))
    calls = []
    t0 = time.monotonic()
    receipt = lifecycle.drain(0.3, lambda: calls.append("reconcile"))
    assert time.monotonic() - t0 < 2.0
    assert receipt["finished"] == 0 and receipt["cut"] == 1
    assert calls == ["reconcile"]
    stop.set()


def test_drain_budget_counts_from_begin_drain():
    stop = threading.Event()
    lifecycle.start_background(lambda: stop.wait(10))
    lifecycle.begin_drain()
    time.sleep(0.4)  # time spent on in-flight requests before the exit hook runs
    t0 = time.monotonic()
    receipt = lifecycle.drain(0.5, None)
    assert time.monotonic() - t0 < 0.4
    assert receipt["cut"] == 1
    stop.set()


def test_drain_runs_once_and_survives_a_failing_reconcile():
    def boom():
        raise RuntimeError("db down")
    first = lifecycle.drain(0.0, boom)
    assert first["reconciled"] is False
    assert lifecycle.drain(0.0, boom) == {"skipped": True}


def test_control_finished_threads_are_not_tracked():
    t = lifecycle.start_background(lambda: None)
    t.join(2)
    assert lifecycle.active_count() == 0
    assert lifecycle.is_draining() is False


def test_drain_budget_follows_graceful_timeout(monkeypatch):
    monkeypatch.setenv("GUNICORN_GRACEFUL_TIMEOUT", "30")
    monkeypatch.delenv("DRAIN_MARGIN_SECONDS", raising=False)
    assert lifecycle.drain_budget_seconds() == 27.0
    monkeypatch.setenv("GUNICORN_GRACEFUL_TIMEOUT", "2")
    assert lifecycle.drain_budget_seconds() == 0.0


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
        lifecycle.start_background(work, name="probe-job")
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
    assert "drain_done" in log and "cut=0" in log


@pytest.mark.timeout(240)
def test_gunicorn_sigterm_records_a_job_cut_by_the_budget(tmp_path):
    status, elapsed, code, log = _run_gunicorn_and_stop(tmp_path, job_secs=60, graceful=6)
    assert status == "interrupted", log[-3000:]
    assert elapsed < 6 + 5, (elapsed, log[-3000:])
    assert "cut=1" in log, log[-3000:]
