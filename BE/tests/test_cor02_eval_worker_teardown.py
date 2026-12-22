"""COR-02 — evaluation worker teardown on timeout and cancellation.

The self-exit case is covered in test_evaluation_process_isolation.py. These checks add
the two paths that end the worker from the supervisor side: a timeout, and a cancel
(KeyboardInterrupt) raised while the supervisor waits. In both, the worker's own
descendant must be gone within a bounded time, and the run must end as a typed failure.

Isolated fixture only: a throwaway `evaluation._worker` package in tmp_path, a lease
file the descendant holds with flock, no network, no model, no real evaluation data.
The OS releases the lease when the descendant dies, so no PID is reused or guessed.
"""
from __future__ import annotations

import os
import subprocess
import time

import pytest

from evaluation import process_isolation

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX process-group cleanup")

# The worker starts a descendant that takes the lease and idles for 30 s; the worker idles
# for 20 s. Both outlast every bound below, so only supervisor teardown ends them in time.
# If teardown regresses, the elapsed-time assertions fail after ~20 s instead of hanging.
_WORKER = '''import json, subprocess, sys, time
from pathlib import Path

request = json.load(sys.stdin)
lease = Path(request["lease"])
ready = Path(request["ready"])
idle = """
import fcntl, sys, time
from pathlib import Path
with open(sys.argv[1], "r+") as lease:
    fcntl.flock(lease, fcntl.LOCK_EX)
    Path(sys.argv[2]).touch()
    time.sleep(30)
"""
subprocess.Popen([sys.executable, "-c", idle, str(lease), str(ready)])
time.sleep(20)
'''

TEARDOWN_BOUND_S = 2.0


def _fixture(tmp_path):
    package = tmp_path / "evaluation"
    package.mkdir()
    (package / "__init__.py").touch()
    (package / "_worker.py").write_text(_WORKER, encoding="utf-8")
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    lease, ready = tmp_path / "lease", tmp_path / "ready"
    lease.touch()
    env = {**process_isolation.worker_environment(runtime, 233), "PYTHONPATH": str(tmp_path)}
    return {"lease": str(lease), "ready": str(ready)}, env, lease, ready


def _assert_lease_released(lease, bound=TEARDOWN_BOUND_S):
    import fcntl

    deadline = time.monotonic() + bound
    with lease.open("r+") as handle:
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    pytest.fail("worker descendant survived supervisor teardown")
                time.sleep(0.01)


def _wait_until(path, bound=5.0):
    deadline = time.monotonic() + bound
    while not path.exists():
        if time.monotonic() >= deadline:
            pytest.fail("fixture descendant never took the lease")
        time.sleep(0.01)


def test_timeout_kills_worker_and_descendant(tmp_path):
    request, env, lease, ready = _fixture(tmp_path)
    started = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        process_isolation._wait_worker(request, env, timeout=1.5)
    assert ready.exists(), "the descendant held the lease before the timeout"
    assert time.monotonic() - started < 1.5 + TEARDOWN_BOUND_S
    _assert_lease_released(lease)


def test_cancel_while_waiting_kills_worker_and_descendant(tmp_path, monkeypatch):
    request, env, lease, ready = _fixture(tmp_path)
    real_sleep = process_isolation.sleep

    def cancel_once_descendant_is_ready(seconds):
        if ready.exists():
            raise KeyboardInterrupt
        real_sleep(seconds)

    monkeypatch.setattr(process_isolation, "sleep", cancel_once_descendant_is_ready)
    started = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        process_isolation._wait_worker(request, env, timeout=30)
    assert time.monotonic() - started < 5 + TEARDOWN_BOUND_S
    _assert_lease_released(lease)


def test_timeout_run_is_a_typed_failure_without_aggregates(tmp_path, monkeypatch):
    request, env, lease, ready = _fixture(tmp_path)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    monkeypatch.setattr(process_isolation, "worker_environment", lambda tmp, seed: {
        **env, "TMPDIR": str(tmp), "EVAL_WORKER_OUTPUT": str(tmp)})
    started = time.monotonic()
    with pytest.raises(process_isolation.EvaluationWorkerError, match="timed out"):
        process_isolation.run_isolated(run_dir, request, seed=233, timeout=1.5)
    assert time.monotonic() - started < 1.5 + TEARDOWN_BOUND_S
    _assert_lease_released(lease)
    status = process_isolation._status(run_dir)
    assert status.get("status") == "FAILED"
    assert not any((run_dir / name).exists() for name in process_isolation._AGGREGATES)
    assert not any(p.name.startswith(".runtime-") for p in run_dir.iterdir())
