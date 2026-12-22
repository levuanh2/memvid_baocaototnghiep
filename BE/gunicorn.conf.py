"""Gunicorn settings and lifecycle hooks for the web role (M1 L-M1-6 drain).

Loaded explicitly by the image CMD (`-c gunicorn.conf.py`); gunicorn would also
pick it up from the working directory by default.

- MEMVID_UNDER_GUNICORN=1 tells app.main not to install its own SIGTERM handler,
  so the worker keeps gunicorn's graceful `handle_exit` (stop accepting, finish
  in-flight requests within graceful_timeout).
- post_worker_init runs in each worker after the app is imported. It wraps the
  SIGTERM handler to start draining (readiness 503, state-changing requests 503)
  and registers an exit hook that waits for tracked background jobs within the
  remaining budget, then records every tracked job still running as
  interrupted (only if still active) and reads the stored status back. The
  startup reconcile in app.main stays the recovery for anything untracked.

The drain runs from `worker_exit`, which gunicorn calls in the worker process
(the `finally` of spawn_worker) before the interpreter starts shutting down.
An `atexit` drain is too late for real work: by then Python has stopped
thread pools (`concurrent.futures` refuses new work after interpreter
shutdown begins), so a job that still had to submit to a pool, as LangGraph
does, failed during the drain (found by the L-M1-4 rehearsal on 2026-12-20).
gunicorn also calls `worker_exit` in the master when it reaps a worker; the
pid check keeps the drain to the worker. The `atexit` registration stays as a
fallback; `lifecycle.drain` runs once per process.
"""
import os

os.environ["MEMVID_UNDER_GUNICORN"] = "1"

graceful_timeout = int(os.environ.get("GUNICORN_GRACEFUL_TIMEOUT", "30"))


def post_worker_init(worker):
    import atexit
    import signal

    from app import lifecycle

    original = worker.handle_exit

    def _sigterm(sig, frame):
        lifecycle.begin_drain()
        original(sig, frame)

    signal.signal(signal.SIGTERM, _sigterm)

    def _drain_on_exit():
        lifecycle.drain(lifecycle.drain_budget_seconds())

    atexit.register(_drain_on_exit)


def worker_exit(server, worker):
    if os.getpid() != worker.pid:      # the master reaping a worker
        return
    from app import lifecycle
    lifecycle.drain(lifecycle.drain_budget_seconds())
