"""Process lifecycle: drain before stop (M1 release gate L-M1-6).

Why this exists. Before this module the web process had no drain at all:
``app.main`` replaced gunicorn's graceful SIGTERM handler at import time and
exited about a second after SIGTERM, and background work ran in untracked
daemon threads that died with the process.

The contract (one boundary, three phases, under one lock):

``open``      Requests that may create work (state-changing methods) are
              admitted with ``admit_request()``. Work is dispatched with
              ``start_background()`` (a thread in this process) or between
              ``begin_send()`` and ``end_send()`` (a send to the RQ broker).
``draining``  Set by ``begin_drain()`` (SIGTERM). New requests are refused at
              ``admit_request()`` (the web app answers 503 + Retry-After).
              Requests admitted BEFORE the switch are still in flight and may
              still dispatch: that work was accepted, so it is tracked.
``closed``    Set by ``drain()`` once admitted requests have finished, or at the
              budget deadline. From here every dispatch is refused. A refusal
              with a job id is written to the job store as ``interrupted``
              (``error_code=drain_refused``) and read back.

Only OUTSTANDING work is tracked: a thread or a broker send leaves the registry
when it completes, so tracking and shutdown cost depend on what is in flight,
not on how long the worker has run. Lifetime totals are plain counters.

``drain()`` waits for admitted requests, then for outstanding threads and
sends, until one deadline measured from ``begin_drain()``. Its receipt puts
every item outstanding at close into exactly one bucket and keeps what could
not be accounted separate from what was recorded:

- threads: ``finished`` (a thread that finished after ``begin_drain()``, before or
  after the close snapshot, whose job is still active is marked ``interrupted``,
  ``error_code=drain_finished_active``, and counted in ``finished_left_active``;
  if the store cannot be read the conditional mark is still tried, and a job
  that cannot be recorded counts as unrecorded and makes ``all_accounted``
  false) /
  ``cut_recorded`` (job marked ``interrupted`` only if
  still active, status read back) / ``cut_unrecorded`` (no job id, or the store
  write failed);
- broker sends: ``sent`` / ``failed`` (definitely not accepted: the queue
  could not be built or the pre-flight ping failed, so nothing was sent) /
  ``handed_off`` / ``unresolved``. Any error once the send has started is an
  unknown outcome; it is never read as "not accepted" from its type, message
  or cause. A send with an unknown outcome (or still open at the deadline) is
  never re-run locally, in any phase, so it cannot run twice. It is first
  checked against the broker; if the broker has it, it counts as sent.
  Otherwise it is handed off for recovery: the job row is tagged
  ``send_uncertain`` and the startup reconcile in queue mode resolves it
  against the RQ registries (kept if RQ has it, marked interrupted
  otherwise). Only a send that could be neither verified nor handed off is
  ``unresolved``. Unresolved sends are retained from the moment they happen,
  before or after the drain snapshot, until drain reports them;
- ``refused`` / ``refused_unrecorded``; ``requests_unfinished``.

Job-store reads and writes after the wait deadline run in one helper thread
bounded by ``drain_io_seconds()`` (``DRAIN_MARGIN_SECONDS`` minus ``DRAIN_EXIT_HEADROOM_SECONDS``),
so a slow or locked store cannot hold the process past the master's SIGKILL.
What is not settled in that window counts as ``store_timeout`` (unrecorded),
``finished_unchecked`` and ``settle_timed_out`` say so, and the startup
reconcile is the recovery for those jobs.

``all_accounted`` is true only when every bucket outside ``finished``,
``cut_recorded``, ``sent``, ``failed`` and recorded refusals is empty.
"""
from __future__ import annotations

import itertools
import os
import stat
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Optional

OPEN, DRAINING, CLOSED = "open", "draining", "closed"
_RECORDED = frozenset({"interrupted", "done", "error", "cancelled", "failed"})
SENT, FAILED, UNCERTAIN, HANDED_OFF = "sent", "failed", "uncertain", "handed_off"


class DispatchRefused(RuntimeError):
    """Raised when work is dispatched after the process closed for drain."""


@dataclass(eq=False)
class _Item:
    thread: threading.Thread
    job_id: Optional[str]


@dataclass
class _State:
    phase: str = OPEN
    drain_started_at: Optional[float] = None
    admitted: int = 0                             # state-changing requests in flight
    threads: set = field(default_factory=set)     # outstanding _Item only
    sends: dict = field(default_factory=dict)     # token -> job_id, outstanding only
    send_outcomes: dict = field(default_factory=dict)  # token -> outcome, sends open at close
    unresolved: list = field(default_factory=list)     # job ids of unresolved sends, any time
    pending: dict = field(default_factory=dict)        # job_id -> (since, kind, handed_off), until recovered
    handed_off_total: int = 0
    refused: list = field(default_factory=list)   # [job_id, stored_status], after close only
    # Jobs whose thread finished after begin_drain(): checked by drain() like the
    # snapshot's finished items. Bounded: only items outstanding at begin_drain or
    # dispatched by requests admitted before it.
    retired_while_draining: list = field(default_factory=list)
    dispatched_total: int = 0
    completed_total: int = 0
    drained: bool = False


_cond = threading.Condition()
_s = _State()
_tokens = itertools.count(1)


def _default_mark(job_id: str, error_code: str) -> Optional[str]:
    from app.domains.jobs import jobs_store
    return jobs_store.mark_interrupted_if_active(job_id, error_code)


def _default_handoff(job_id: str) -> Optional[str]:
    from app.domains.jobs import jobs_store
    return jobs_store.mark_send_uncertain(job_id)


def _default_read(job_id: str) -> Optional[str]:
    from app.domains.jobs import jobs_store
    row = jobs_store.get_job(job_id)
    return (row or {}).get("status")


# Seams: how a job's disposition is written and read back (tests replace them).
mark_job: Callable[[str, str], Optional[str]] = _default_mark
handoff_job: Callable[[str], Optional[str]] = _default_handoff
read_job: Callable[[str], Optional[str]] = _default_read
_ACTIVE = frozenset({"pending", "running", "processing"})


def hand_off(job_id: Optional[str]) -> bool:
    """Durably hand an uncertain send to recovery. True only on read-back."""
    if not job_id:
        return False
    try:
        return handoff_job(job_id) == "send_uncertain"
    except Exception:  # noqa: BLE001 — shutdown/dispatch path must not raise
        return False


def under_gunicorn() -> bool:
    """Set by BE/gunicorn.conf.py in the master, inherited by forked workers."""
    return os.environ.get("MEMVID_UNDER_GUNICORN", "").strip() == "1"


def _env_seconds(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, str(default)))
    except ValueError:
        return default


# The master SIGKILLs the worker graceful_timeout seconds after its SIGTERM. The
# last DRAIN_MARGIN_SECONDS of that are kept from the wait: first the drain's
# job-store writes, then DRAIN_EXIT_HEADROOM_SECONDS for the process to leave.
# L-M1-4 measured about one second from the drain receipt to process exit in the
# candidate image, so the headroom is two.
DEFAULT_DRAIN_MARGIN = 5.0
DEFAULT_EXIT_HEADROOM = 2.0


_last_settler: Optional[threading.Thread] = None   # for tests: the last drain's store helper


def drain_budget_seconds() -> float:
    """``graceful_timeout`` minus the margin."""
    graceful = _env_seconds("GUNICORN_GRACEFUL_TIMEOUT", 30.0)
    return max(0.0, graceful - _env_seconds("DRAIN_MARGIN_SECONDS", DEFAULT_DRAIN_MARGIN))


def drain_io_seconds() -> float:
    """Time for the drain's job-store writes after the wait deadline: the margin
    minus the headroom kept for the process to exit before the master's SIGKILL."""
    margin = _env_seconds("DRAIN_MARGIN_SECONDS", DEFAULT_DRAIN_MARGIN)
    return max(0.0, margin - _env_seconds("DRAIN_EXIT_HEADROOM_SECONDS", DEFAULT_EXIT_HEADROOM))


PRESTOP_MARKER = "pre_stop"


def prestop_reason() -> Optional[str]:
    """Readiness reason from the opt-in pre-stop marker (L-M1-5a).

    ``READINESS_PRESTOP_DIR`` names a fixed per-instance runtime directory that
    only the lifecycle controller writes (for example a container tmpfs, via
    ``docker exec … touch``). Requests never choose a path or a value. When the
    variable is unset this returns ``None`` and readiness is unchanged.

    - marker present: ``pre_stop``. The app keeps serving; the controller waits
      for ingress to stop routing to this instance before it sends SIGTERM.
    - directory missing, a symlink, not a directory or not readable, or the
      marker cannot be checked or is not a regular file (a symlink, a
      directory…): ``pre_stop_unobservable``. Nothing is followed. An enabled
      probe that cannot see its marker reports not ready rather than passing.
    - The directory must be a per-instance mount that only the controller can
      write; the app cannot verify that, so it is a deployment prerequisite.
    - a marker left from an earlier run (a shared, non-tmpfs directory) keeps a
      new instance not ready until the controller removes it: startup never
      clears it, so a restart cannot reopen by accident.

    It only adds a reason; it never removes another, and /health ignores it.
    It is not admission control: requests that still arrive are served.
    """
    d = (os.environ.get("READINESS_PRESTOP_DIR") or "").strip()
    if not d:
        return None
    # lstat, not stat: no symlink is followed, for the directory or the marker.
    try:
        if not stat.S_ISDIR(os.lstat(d).st_mode) or not os.access(d, os.R_OK | os.X_OK):
            return "pre_stop_unobservable"
    except OSError:
        return "pre_stop_unobservable"
    try:
        mode = os.lstat(os.path.join(d, PRESTOP_MARKER)).st_mode
    except FileNotFoundError:
        return None                      # valid directory, no marker: ready as before
    except OSError:
        return "pre_stop_unobservable"
    # Only a regular file is a marker; any other entry (symlink, directory, fifo…)
    # under that name fails closed rather than being read as absent.
    return "pre_stop" if stat.S_ISREG(mode) else "pre_stop_unobservable"


def phase() -> str:
    with _cond:
        return _s.phase


def is_draining() -> bool:
    return phase() != OPEN


def outstanding() -> dict:
    with _cond:
        return {"threads": len(_s.threads), "sends": len(_s.sends),
                "admitted": _s.admitted, "dispatched_total": _s.dispatched_total,
                "completed_total": _s.completed_total}


def begin_drain() -> None:
    with _cond:
        if _s.phase != OPEN:
            return
        _s.phase = DRAINING
        _s.drain_started_at = time.monotonic()
        counts = (_s.admitted, len(_s.threads), len(_s.sends))
        _cond.notify_all()
    print("lifecycle drain_begin admitted_requests=%d threads=%d sends=%d" % counts, flush=True)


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


def _refuse(job_id: Optional[str]) -> None:
    """Record a refusal (lock NOT held) and raise."""
    stored: Optional[str] = None
    if job_id:
        try:
            stored = mark_job(job_id, "drain_refused")
        except Exception as exc:  # noqa: BLE001 — shutdown path must not raise
            stored = f"store_failed:{type(exc).__name__}"
    with _cond:
        _s.refused.append([job_id, stored])
        _cond.notify_all()
    raise DispatchRefused(f"process closed for drain; job {job_id or '-'} refused")


def start_background(target: Callable[..., Any], args: Iterable[Any] = (),
                     name: Optional[str] = None, job_id: Optional[str] = None) -> threading.Thread:
    """Run ``target(*args)`` in a tracked daemon thread, or refuse.

    The phase check, registration and start happen under the lock that
    ``drain()`` holds to close and to take its snapshot, so an item is either
    in the snapshot or refused. The item leaves the registry when it finishes.
    """
    args = tuple(args)
    holder: list = []

    def _run() -> None:
        try:
            target(*args)
        finally:
            with _cond:
                st, item = holder  # the state this item was registered in
                st.threads.discard(item)
                st.completed_total += 1
                if st.phase == DRAINING and item.job_id:
                    st.retired_while_draining.append(item.job_id)
                _cond.notify_all()

    with _cond:
        if _s.phase != CLOSED:
            t = threading.Thread(target=_run, daemon=True,
                                 name=name or getattr(target, "__name__", "bg"))
            item = _Item(t, job_id)
            holder.extend((_s, item))
            _s.threads.add(item)
            _s.dispatched_total += 1
            t.start()
            return t
    _refuse(job_id)
    raise AssertionError("unreachable")  # pragma: no cover


def begin_send(job_id: Optional[str]) -> int:
    """Open a broker send under the boundary; refuse once closed.

    Returns a token for ``end_send``. While the send is outstanding, drain
    waits for it (within the deadline) and accounts it.
    """
    with _cond:
        if _s.phase != CLOSED:
            token = next(_tokens)
            _s.sends[token] = job_id
            _s.dispatched_total += 1
            return token
    _refuse(job_id)
    raise AssertionError("unreachable")  # pragma: no cover


def end_send(token: int, outcome: str, kind: Optional[str] = None) -> None:
    """Record a broker send's outcome: SENT, FAILED, HANDED_OFF or UNCERTAIN.

    UNCERTAIN here means neither verified nor handed off: it is retained in
    the unresolved list whatever the phase, so drain always reports it.
    """
    with _cond:
        job_id = _s.sends.pop(token, None)
        _s.completed_total += 1
        if outcome == UNCERTAIN:
            _s.unresolved.append(job_id or "-")
        elif outcome == HANDED_OFF:
            _s.handed_off_total += 1
        if outcome in (UNCERTAIN, HANDED_OFF) and job_id:
            _s.pending[job_id] = (time.monotonic(), kind, outcome == HANDED_OFF)
        late = token in _s.send_outcomes and _s.send_outcomes[token] is None
        if token in _s.send_outcomes:
            _s.send_outcomes[token] = outcome
        _cond.notify_all()
    if late:
        print(f"lifecycle late_send job={job_id or '-'} outcome={outcome}", flush=True)


# ---- drain ------------------------------------------------------------------

def drain(budget_seconds: float, *, io_seconds: Optional[float] = None,
          clock: Callable[[], float] = time.monotonic) -> dict:
    """Close admission, wait for admitted requests and outstanding work, account.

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
        threads = list(_s.threads)
        send_jobs = dict(_s.sends)
        for token in send_jobs:
            _s.send_outcomes[token] = None
        # 3. Outstanding threads and sends finish, within the same deadline.
        while ((any(i.thread.is_alive() for i in threads) or any(
                _s.send_outcomes[t] is None for t in send_jobs)) and clock() < deadline):
            _cond.wait(min(0.5, max(0.0, deadline - clock())))
        finished = [i for i in threads if not i.thread.is_alive()]
        cut = [i for i in threads if i.thread.is_alive()]
        outcomes = {t: _s.send_outcomes[t] for t in send_jobs}
        # Sends still open at the deadline: hand them off now (outside the lock).
        still_open = [t for t, o in outcomes.items() if o is None]
    # 4. Dispositions: job-store reads and writes. They are synchronous and a slow
    # or locked store can wait on a connection or a lock, so they run in one helper
    # thread bounded by io_deadline (the margin left before the master's SIGKILL).
    # Anything not settled by then is counted as unrecorded, never as done.
    with _cond:
        retired = list(_s.retired_while_draining)
    to_check = list(dict.fromkeys(retired + [i.job_id for i in finished if i.job_id]))
    io_s = drain_io_seconds() if io_seconds is None else max(0.0, io_seconds)
    io_deadline = deadline + io_s
    io_lock = threading.Lock()
    io = {"cut": {}, "checked": {}, "left": {}, "handed": {}, "done": False}
    # DRAIN-PD-007: the receipt is taken at the cutoff, so the helper must not start
    # a store operation after it. ``stop`` is set and the snapshot taken under the
    # same lock the helper holds while it checks ``stop`` and claims the next
    # operation. An operation already in flight at the cutoff may still finish; its
    # result is dropped, the receipt has already counted that job as unrecorded, and
    # the startup reconcile owns it (the marks are conditional on an active status,
    # so a late mark that lands only does what the reconcile would do).
    stop = threading.Event()

    def _may_start() -> bool:
        with io_lock:
            return not stop.is_set()

    def _put(key, k, v) -> None:
        with io_lock:
            if not stop.is_set():
                io[key][k] = v

    def _settle() -> None:
        for item in cut:
            if item.job_id:
                if not _may_start():
                    return
                try:
                    v = mark_job(item.job_id, "drain_cut")
                except Exception as exc:  # noqa: BLE001
                    v = f"store_failed:{type(exc).__name__}"
                _put("cut", item.job_id, v)
        # A thread that finished can still leave its job active (it raised before
        # the job's own terminal write). Record that now instead of reporting done.
        for job_id in to_check:
            if not _may_start():
                return
            try:
                stored = read_job(job_id)
            except Exception as exc:  # noqa: BLE001
                stored = f"store_failed:{type(exc).__name__}"
            # Unreadable store: try the conditional mark anyway; if that fails too
            # the job counts as unrecorded and all_accounted is false.
            if stored in _ACTIVE or str(stored).startswith("store_failed"):
                if not _may_start():
                    return
                try:
                    v = mark_job(job_id, "drain_finished_active")
                except Exception as exc:  # noqa: BLE001
                    v = f"store_failed:{type(exc).__name__}"
                _put("left", job_id, v)
            _put("checked", job_id, True)
        for t in still_open:
            if not _may_start():
                return
            _put("handed", t, hand_off(send_jobs[t]))
        with io_lock:
            if not stop.is_set():
                io["done"] = True

    global _last_settler
    settler = threading.Thread(target=_settle, daemon=True, name="drain-settle")
    _last_settler = settler
    settler.start()
    settler.join(max(0.0, io_deadline - clock()))
    with io_lock:
        stop.set()
        cut_status = dict(io["cut"])
        left_active = dict(io["left"])
        checked = set(io["checked"])
        handed = dict(io["handed"])
        settled = io["done"]
    for item in cut:
        if item.job_id and item.job_id not in cut_status:
            cut_status[item.job_id] = "store_timeout"
    unchecked = [j for j in to_check if j not in checked]
    for j in unchecked:
        left_active.setdefault(j, "store_timeout")
    left_active_unrecorded = [j for j, v in left_active.items() if v not in _RECORDED]
    cut_recorded = [j for j, v in cut_status.items() if v in _RECORDED]
    cut_unrecorded = ([j for j, v in cut_status.items() if v not in _RECORDED]
                      + ["-"] * sum(1 for i in cut if not i.job_id))
    handed_at_cutoff = 0
    for t in still_open:
        if handed.get(t):
            handed_at_cutoff += 1
        else:
            with _cond:
                _s.unresolved.append(send_jobs[t] or "-")
    with _cond:
        refused = [list(r) for r in _s.refused]
        totals = (_s.dispatched_total, _s.completed_total)
        sends_unresolved = list(_s.unresolved)
        handed_off = _s.handed_off_total + handed_at_cutoff
    refused_unrecorded = [r[0] or "-" for r in refused if r[0] and r[1] not in _RECORDED]
    receipt = {
        "waited_s": round(max(0.0, clock() - started), 3),
        "threads_at_close": len(threads),
        "finished": len(finished),
        "finished_left_active": len(left_active),
        "finished_left_active_unrecorded": len(left_active_unrecorded),
        "finished_unchecked": len(unchecked),
        "cut_recorded": len(cut_recorded),
        "cut_unrecorded": len(cut_unrecorded),
        "sends_at_close": len(send_jobs),
        "sent": sum(1 for o in outcomes.values() if o == SENT),
        "send_failed": sum(1 for o in outcomes.values() if o == FAILED),
        "send_open_at_deadline": len(still_open),
        "send_handed_off": handed_off,
        "send_unresolved": len(sends_unresolved),
        "settle_timed_out": not settled,
        "refused": len(refused),
        "refused_unrecorded": len(refused_unrecorded),
        "requests_unfinished": requests_unfinished,
        "dispatched_total": totals[0],
        "all_accounted": not (cut_unrecorded or sends_unresolved or refused_unrecorded
                              or requests_unfinished or left_active_unrecorded),
    }
    print("lifecycle drain_done " + " ".join(f"{k}={v}" for k, v in receipt.items()),
          flush=True)
    receipt.update(cut_status=cut_status, cut_unrecorded_ids=cut_unrecorded,
                   finished_left_active_status=left_active,
                   send_unresolved_ids=sends_unresolved,
                   refused_unrecorded_ids=refused_unrecorded)
    return receipt


def pending_sends() -> list:
    """Sends of unknown outcome this process still has to settle:
    [(job_id, since_monotonic, kind, handed_off)]."""
    with _cond:
        return [(j, v[0], v[1], v[2]) for j, v in _s.pending.items()]


def resolve_send(job_id: str) -> None:
    """Recovery settled this send (the broker has it, or it was marked lost)."""
    with _cond:
        _s.pending.pop(job_id, None)
        try:
            _s.unresolved.remove(job_id)
        except ValueError:
            pass


def refused_dispositions() -> list:
    with _cond:
        return [tuple(r) for r in _s.refused]


def _reset_for_tests() -> None:
    global _s, mark_job, handoff_job, read_job
    with _cond:
        _s = _State()
    mark_job = _default_mark
    handoff_job = _default_handoff
    read_job = _default_read
