"""Process lifecycle: drain before stop (M1 release gate L-M1-6).

Why this exists. Before this module the web process had no drain at all:

- ``app.main`` installed its own SIGTERM handler at import time. Under gunicorn
  that replaced the worker's graceful ``handle_exit`` (the app is imported after
  gunicorn installs its handlers), so a SIGTERM marked every active job
  ``interrupted`` and called ``sys.exit(0)`` about a second later, whatever
  ``--graceful-timeout`` said.
- Background work (query jobs, resumes, the thread path of ``queue.enqueue``)
  runs in daemon threads, which die with the process, so even a graceful exit
  cut them.

What it does now:

1. ``begin_drain()`` flips the process into draining. From then on readiness
   refuses (reason ``draining``) and the web app answers state-changing requests
   with 503 + ``Retry-After``, so no new work is admitted. Reads (status polling)
   keep working so clients can collect results of jobs that finish during drain.
2. ``start_background()`` runs background work in a tracked daemon thread.
3. ``drain()`` waits for tracked threads until a deadline, then hands the rest
   to ``reconcile`` (the existing job reconciliation), so cut work ends in a
   recorded state instead of staying ``running``. It returns a receipt.

Under gunicorn (``BE/gunicorn.conf.py``) the worker keeps gunicorn's own
SIGTERM handling; ``post_worker_init`` wraps it to call ``begin_drain()`` and
registers ``drain()`` to run when the worker exits, within the master's
``graceful_timeout`` budget. Outside gunicorn ``app.main`` keeps a direct
handler that drains with the same budget, then exits.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any, Callable, Iterable, Optional

log = logging.getLogger("memvid.lifecycle")

_lock = threading.Lock()
_draining = threading.Event()
_drain_started_at: Optional[float] = None  # time.monotonic() of begin_drain
_threads: set[threading.Thread] = set()
_drained_once = False


def under_gunicorn() -> bool:
    """Set by BE/gunicorn.conf.py in the master, inherited by forked workers."""
    return os.environ.get("MEMVID_UNDER_GUNICORN", "").strip() == "1"


def drain_budget_seconds() -> float:
    """Seconds a draining process may wait for background work.

    Gunicorn's master sends SIGKILL ``graceful_timeout`` seconds after its
    SIGTERM, and in-flight requests are waited for inside the same window, so
    the drain budget is ``graceful_timeout`` minus a margin for reconciliation.
    """
    try:
        graceful = float(os.environ.get("GUNICORN_GRACEFUL_TIMEOUT", "30"))
    except ValueError:
        graceful = 30.0
    try:
        margin = float(os.environ.get("DRAIN_MARGIN_SECONDS", "3"))
    except ValueError:
        margin = 3.0
    return max(0.0, graceful - margin)


def begin_drain() -> None:
    global _drain_started_at
    with _lock:
        if _draining.is_set():
            return
        _drain_started_at = time.monotonic()
        _draining.set()
    # print, not log: gunicorn's stdout reaches docker logs either way, and the
    # root logger may also echo to stdout (seen as a duplicate line in-image).
    print(f"lifecycle drain_begin active_threads={active_count()}", flush=True)


def is_draining() -> bool:
    return _draining.is_set()


def active_count() -> int:
    with _lock:
        return sum(1 for t in _threads if t.is_alive())


def start_background(target: Callable[..., Any], args: Iterable[Any] = (),
                     name: Optional[str] = None) -> threading.Thread:
    """Run ``target(*args)`` in a tracked daemon thread and return it.

    Daemon so a hung job can never keep the process alive past its budget;
    tracked so ``drain()`` can wait for it.
    """
    args = tuple(args)

    def _run() -> None:
        try:
            target(*args)
        finally:
            with _lock:
                _threads.discard(threading.current_thread())

    t = threading.Thread(target=_run, name=name or getattr(target, "__name__", "bg"),
                         daemon=True)
    with _lock:
        _threads.add(t)
    t.start()
    return t


def drain(budget_seconds: float, reconcile: Optional[Callable[[], Any]] = None,
          *, clock: Callable[[], float] = time.monotonic) -> dict:
    """Stop admitting work, wait for tracked threads, then reconcile the rest.

    The wait is measured from ``begin_drain()``, so time already spent on
    in-flight requests counts against the budget. Returns a receipt:
    ``{"waited_s", "finished", "cut", "reconciled"}``. Runs once per process;
    later calls return ``{"skipped": True}``.
    """
    global _drained_once
    with _lock:
        if _drained_once:
            return {"skipped": True}
        _drained_once = True
    begin_drain()
    with _lock:
        started = _drain_started_at if _drain_started_at is not None else clock()
        pending = [t for t in _threads if t.is_alive()]
    deadline = started + max(0.0, budget_seconds)
    finished = 0
    for t in pending:
        remaining = deadline - clock()
        if remaining > 0:
            t.join(remaining)
        if not t.is_alive():
            finished += 1
    cut = sum(1 for t in pending if t.is_alive())
    reconciled = False
    if reconcile is not None:
        try:
            reconcile()
            reconciled = True
        except Exception as exc:  # noqa: BLE001 — shutdown path must not raise
            log.warning("lifecycle reconcile_failed err=%s", type(exc).__name__)
    receipt = {"waited_s": round(max(0.0, clock() - started), 3),
               "finished": finished, "cut": cut, "reconciled": reconciled}
    print("lifecycle drain_done " + " ".join(f"{k}={v}" for k, v in receipt.items()),
          flush=True)
    return receipt


def _reset_for_tests() -> None:
    """Test helper: forget drain state and tracked threads."""
    global _drain_started_at, _drained_once
    with _lock:
        _draining.clear()
        _drain_started_at = None
        _drained_once = False
        _threads.clear()
