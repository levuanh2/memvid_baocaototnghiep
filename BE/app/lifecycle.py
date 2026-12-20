"""Process lifecycle: drain before stop (M1 release gate L-M1-6).

Why this exists. Before this module the web process had no drain at all:
``app.main`` replaced gunicorn's graceful SIGTERM handler at import time and
exited about a second after SIGTERM, and background work ran in untracked
daemon threads that died with the process.

The contract (one boundary, three phases, under one lock):

``open``      Requests that may create work (state-changing methods) are
              admitted with ``admit_request()``; background work is dispatched
              with ``start_background()`` / ``check_dispatch()``.
``draining``  Set by ``begin_drain()`` (SIGTERM). New requests are refused at
              ``admit_request()`` (the web app answers 503 + Retry-After).
              Requests admitted BEFORE the switch are still in flight and may
              still dispatch: that work was accepted, so it is tracked.
``closed``    Set by ``drain()`` once admitted requests have finished, or at the
              budget deadline. From here every dispatch is refused. A refusal
              with a job id is written to the job store as ``interrupted``
              (``error_code=drain_refused``) and read back.

``drain()`` waits for admitted requests, then for tracked background work,
until one deadline measured from ``begin_drain()``. Every dispatched item ends
in exactly one bucket of the receipt: ``finished``, ``cut`` (still running at
the deadline; its job is marked ``interrupted`` only if still active, and the
stored status is read back) or ``refused``. RQ sends go through the same
boundary (``check_dispatch``); once sent, RQ holds the job durably and the web
process does not count it as its own.

Under gunicorn (``BE/gunicorn.conf.py``) the worker keeps gunicorn's own SIGTERM
handling; ``post_worker_init`` wraps it to call ``begin_drain()`` and registers
``drain()`` at worker exit, inside the master's ``graceful_timeout``.
"""
from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Optional

OPEN, DRAINING, CLOSED = "open", "draining", "closed"
_TERMINAL_OR_RECORDED = frozenset({"interrupted", "done", "error", "cancelled", "failed"})


class DispatchRefused(RuntimeError):
    """Raised when work is dispatched after the process closed for drain."""


@dataclass
class _Item:
    thread: threading.Thread
    job_id: Optional[str]


@dataclass
class _State:
    phase: str = OPEN
    drain_started_at: Optional[float] = None
    admitted: int = 0                            # state-changing requests in flight
    items: list = field(default_factory=list)    # every dispatched _Item
    refused: list = field(default_factory=list)  # [job_id, stored_status]
    drained: bool = False


_cond = threading.Condition()
_s = _State()


def _default_mark(job_id: str, error_code: str) -> Optional[str]:
    from app.domains.jobs import jobs_store
    return jobs_store.mark_interrupted_if_active(job_id, error_code)


# Seam: how a job's disposition is written and read back (tests replace it).
mark_job: Callable[[str, str], Optional[str]] = _default_mark


def under_gunicorn() -> bool:
    """Set by BE/gunicorn.conf.py in the master, inherited by forked workers."""
    return os.environ.get("MEMVID_UNDER_GUNICORN", "").strip() == "1"


def drain_budget_seconds() -> float:
    """``graceful_timeout`` minus a margin: the master SIGKILLs the worker
    ``graceful_timeout`` seconds after its SIGTERM."""
    try:
        graceful = float(os.environ.get("GUNICORN_GRACEFUL_TIMEOUT", "30"))
    except ValueError:
        graceful = 30.0
    try:
        margin = float(os.environ.get("DRAIN_MARGIN_SECONDS", "3"))
    except ValueError:
        margin = 3.0
    return max(0.0, graceful - margin)


def phase() -> str:
    with _cond:
        return _s.phase


def is_draining() -> bool:
    return phase() != OPEN


def begin_drain() -> None:
    with _cond:
        if _s.phase != OPEN:
            return
        _s.phase = DRAINING
        _s.drain_started_at = time.monotonic()
        running = sum(1 for i in _s.items if i.thread.is_alive())
        admitted = _s.admitted
        _cond.notify_all()
    print(f"lifecycle drain_begin admitted_requests={admitted} running={running}", flush=True)


# ---- the admission boundary -------------------------------------------------

def admit_request() -> bool:
    """Admit a request that may create work. False once draining has begun."""
    with _cond:
        if _s.phase != OPEN:
            return False
        _s.admitted += 1
        return True


def release_request() -> None:
    with _cond:
        _s.admitted = max(0, _s.admitted - 1)
        _cond.notify_all()


def _store_refusal(job_id: Optional[str]) -> Optional[str]:
    if not job_id:
        return None
    try:
        return mark_job(job_id, "drain_refused")
    except Exception as exc:  # noqa: BLE001 — shutdown path must not raise
        return f"store_failed:{type(exc).__name__}"


def _refuse(job_id: Optional[str]) -> None:
    """Record a refusal (caller has released the lock) and raise."""
    stored = _store_refusal(job_id)
    with _cond:
        _s.refused.append([job_id, stored])
        _cond.notify_all()
    raise DispatchRefused(f"process closed for drain; job {job_id or '-'} refused")


def check_dispatch(job_id: Optional[str] = None) -> None:
    """The dispatch boundary for work that does not run in this process (RQ).

    Raises DispatchRefused once closed, after recording the refusal.
    """
    with _cond:
        closed = _s.phase == CLOSED
    if closed:
        _refuse(job_id)


def start_background(target: Callable[..., Any], args: Iterable[Any] = (),
                     name: Optional[str] = None, job_id: Optional[str] = None) -> threading.Thread:
    """Run ``target(*args)`` in a tracked daemon thread, or refuse.

    The phase check, registration and start happen under the lock that
    ``drain()`` holds to close and to take its snapshot, so an item is either
    in the snapshot or refused; there is no state in between.
    """
    args = tuple(args)

    def _run() -> None:
        try:
            target(*args)
        finally:
            with _cond:
                _cond.notify_all()

    with _cond:
        if _s.phase != CLOSED:
            t = threading.Thread(target=_run, daemon=True,
                                 name=name or getattr(target, "__name__", "bg"))
            _s.items.append(_Item(t, job_id))
            t.start()
            return t
    _refuse(job_id)
    raise AssertionError("unreachable")  # pragma: no cover


def active_count() -> int:
    with _cond:
        return sum(1 for i in _s.items if i.thread.is_alive())


# ---- drain ------------------------------------------------------------------

def drain(budget_seconds: float, *, clock: Callable[[], float] = time.monotonic) -> dict:
    """Close admission, wait for admitted requests and tracked work, account.

    Returns a receipt. ``persisted_ok`` is true only when every cut or refused
    job with an id reads back from the store as interrupted or terminal.
    Runs once per process; later calls return ``{"skipped": True}``.
    """
    begin_drain()
    with _cond:
        if _s.drained:
            return {"skipped": True}
        _s.drained = True
        started = _s.drain_started_at or clock()
        deadline = started + max(0.0, budget_seconds)
        # 1. Requests admitted before the switch finish; they may still dispatch.
        while _s.admitted > 0 and clock() < deadline:
            _cond.wait(max(0.0, deadline - clock()))
        requests_unfinished = _s.admitted
        # 2. Close and snapshot under the same lock: nothing dispatches after this.
        _s.phase = CLOSED
        snapshot = list(_s.items)
        # 3. Tracked work finishes, within the same deadline.
        while any(i.thread.is_alive() for i in snapshot) and clock() < deadline:
            _cond.wait(min(0.5, max(0.0, deadline - clock())))
        finished = [i for i in snapshot if not i.thread.is_alive()]
        cut = [i for i in snapshot if i.thread.is_alive()]
    cut_status = {}
    for item in cut:
        if item.job_id:
            try:
                cut_status[item.job_id] = mark_job(item.job_id, "drain_cut")
            except Exception as exc:  # noqa: BLE001
                cut_status[item.job_id] = f"store_failed:{type(exc).__name__}"
    with _cond:
        refused = [list(r) for r in _s.refused]
    persisted_ok = (all(v in _TERMINAL_OR_RECORDED for v in cut_status.values())
                    and all(r[1] in _TERMINAL_OR_RECORDED for r in refused if r[0]))
    receipt = {
        "waited_s": round(max(0.0, clock() - started), 3),
        "dispatched": len(snapshot),
        "finished": len(finished),
        "cut": len(cut),
        "cut_without_job_id": sum(1 for i in cut if not i.job_id),
        "refused": len(refused),
        "requests_unfinished": requests_unfinished,
        "persisted_ok": persisted_ok,
        "cut_status": cut_status,
    }
    print("lifecycle drain_done " + " ".join(
        f"{k}={v}" for k, v in receipt.items() if k != "cut_status"), flush=True)
    return receipt


def refused_dispositions() -> list:
    with _cond:
        return [tuple(r) for r in _s.refused]


def _reset_for_tests() -> None:
    global _s, mark_job
    with _cond:
        _s = _State()
    mark_job = _default_mark
