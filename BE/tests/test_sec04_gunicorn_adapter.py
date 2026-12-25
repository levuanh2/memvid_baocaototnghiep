"""SEC-04 2c on Gunicorn, the production adapter family (synthetic, test-only).

Production runs Gunicorn (`BE/Dockerfile`: one gthread worker). These cases run the
fixture gate under a real Gunicorn arbiter with its own hooks (`_sec04_gunicorn_conf.py`):
the arbiter issues each worker's incarnation id in `pre_fork` and fences it in
`child_exit`, after it has reaped that worker. Invented payloads, loopback only.
Skipped where Gunicorn is not installed; on GitHub Actions that is a failure instead
(`_sec04_ci.require`), since CI installs it from requirements.txt.
"""
from __future__ import annotations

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

require(importlib.util.find_spec("gunicorn") is not None, "gunicorn not installed")
require(hasattr(signal, "SIGKILL"), "POSIX only")

from _sec04_gunicorn_harness import DOC, Gunicorn, wait as _wait  # noqa: E402


def _seq(ev, kind, trace=None):
    return [e[0] for e in ev if e[1] == kind and (trace is None or e[2] == trace)]


@pytest.mark.parametrize("worker_class", ["sync", "gthread"])
def test_gunicorn_stream_withdrawal_waits_for_ack_and_refuses_next_grant(tmp_path, worker_class):
    g = Gunicorn(tmp_path, worker_class, timeout=30)
    try:
        trace = uuid.uuid4().hex
        open(g.pause, "w").close()
        box = {}
        t = threading.Thread(target=g.get, args=(trace, box), daemon=True)
        t.start()
        assert _wait(lambda: g.store.lease_states(trace) == ["outstanding"])
        g.store.begin_withdrawal(DOC)
        assert g.store.try_finalize(DOC) == "pending"
        os.remove(g.pause)
        t.join(30)
        assert box.get("status") == 200, box
        assert f"<<U:{trace}:0>>".encode() in box["body"] and f"<<U:{trace}:1>>".encode() not in box["body"]
        assert _wait(lambda: g.store.lease_states(trace) == ["acked"])
        assert g.store.try_finalize(DOC) == "finalized"
        ev = g.store.events()
        (fin,) = _seq(ev, "finalized")
        accepts = _seq(ev, "server_accept", trace)
        assert accepts and all(a < fin for a in accepts)
    finally:
        g.stop()


def test_gunicorn_sync_hung_worker_is_fenced_by_the_arbiter_timeout(tmp_path):
    """sync worker: Gunicorn's own timeout kills a worker stuck between grant and yield;
    the arbiter reaps it and `child_exit` fences that incarnation only."""
    g = Gunicorn(tmp_path, "sync", timeout=3)
    try:
        (first, _pid) = g.workers()[0]
        trace = uuid.uuid4().hex
        open(g.pause, "w").close()
        box = {}
        threading.Thread(target=g.get, args=(trace, box), daemon=True).start()
        assert _wait(lambda: g.store.lease_states(trace) == ["outstanding"])
        g.store.begin_withdrawal(DOC)
        assert g.store.try_finalize(DOC) == "pending"
        assert _wait(lambda: g.store.lease_states(trace) == ["fenced"], 30)
        assert _wait(lambda: len(g.workers()) >= 2, 30)      # arbiter started a new incarnation
        assert g.workers()[-1][0] != first
        assert g.store.try_finalize(DOC) == "finalized"
        assert _seq(g.store.events(), "server_accept", trace) == []
    finally:
        g.stop()


def test_gunicorn_gthread_hung_request_stays_pending_until_worker_is_killed(tmp_path):
    """gthread worker: the arbiter's timeout watches the worker's main loop, not a stuck
    request thread, so a hung writer is NOT fenced by timeout. Withdrawal stays pending
    (safe) until the worker process dies; then the arbiter reaps and fences it."""
    g = Gunicorn(tmp_path, "gthread", timeout=3)
    try:
        (first, pid) = g.workers()[0]
        trace = uuid.uuid4().hex
        open(g.pause, "w").close()
        box = {}
        threading.Thread(target=g.get, args=(trace, box), daemon=True).start()
        assert _wait(lambda: g.store.lease_states(trace) == ["outstanding"])
        g.store.begin_withdrawal(DOC)
        time.sleep(8)                                         # well past --timeout 3
        assert g.store.lease_states(trace) == ["outstanding"]
        assert g.store.try_finalize(DOC) == "pending"
        os.kill(int(pid), signal.SIGKILL)
        assert _wait(lambda: g.store.lease_states(trace) == ["fenced"], 30)
        assert g.store.try_finalize(DOC) == "finalized"
        assert _seq(g.store.events(), "server_accept", trace) == []
    finally:
        g.stop()
