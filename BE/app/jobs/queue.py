"""Phase 5 — RQ job queue abstraction (Step 1: ingest only).

RQ is TRANSPORT only; job STATUS/result stays in jobs.sqlite so the FE polling
contract is unchanged. Everything is behind QUEUE_ENABLED (default OFF): flag off
reproduces today's daemon-thread behaviour exactly. All Redis/RQ access is lazy and
fail-open — a broken queue never blocks work (falls back to a thread).
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from app import lifecycle as _lifecycle

# Active queues. Step 1: ingest. Step 2: + summary. Step 3: + mindmap.
# Step 4: + rebuild (rebuild-index) + memory (memory-tree build).
QUEUE_NAMES = ("ingest", "summary", "mindmap", "rebuild", "memory")


def queue_enabled() -> bool:
    return (os.getenv("QUEUE_ENABLED", "false") or "").strip().lower() in ("1", "true", "yes", "on")


def _qlog(event: str, **kv: object) -> None:
    parts = " ".join(f"{k}={v}" for k, v in kv.items())
    print(f"queue {event} {parts}".rstrip(), flush=True)


def _redis_url() -> str:
    return (os.getenv("REDIS_URL") or "").strip()


def _conn():
    """A redis.Redis connection for RQ (separate from the fail-open cache client)."""
    import redis  # lazy: only needed when the queue is used
    return redis.from_url(_redis_url() or "redis://redis:6379/0")


def get_queue(name: str = "ingest"):
    from rq import Queue  # lazy: rq only required in queue mode
    return Queue(name, connection=_conn())


def _job_timeout() -> int:
    try:
        return int(os.getenv("RQ_JOB_TIMEOUT_SEC", "1800"))
    except ValueError:
        return 1800


class EnqueueFailed(RuntimeError):
    """Bật queue mà không đẩy được việc ra ngoài, và người gọi CẤM chạy tại chỗ.

    Chỉ ném khi `fail_closed=True`. Xem `enqueue_job` để biết vì sao đường ingest
    dùng cờ đó còn các đường khác thì không.
    """


def enqueue_job(func, args=(), queue: str = "ingest", job_id: str | None = None,
                *, fail_closed: bool = False) -> dict:
    """Single switch point for heavy background work.

    QUEUE_ENABLED=false -> run in a daemon thread (today's behaviour).
    QUEUE_ENABLED=true  -> enqueue on RQ; on ANY enqueue failure fall back to a
                           thread (fail-safe, so uploads keep working if Redis/RQ is down).

    `fail_closed=True` tắt CHỈ cái fallback ở nhánh cuối: bật queue mà đẩy hỏng thì
    NÉM `EnqueueFailed` thay vì chạy tại chỗ. Vì sao cần một cờ chứ không đổi hành vi
    chung: fallback ấy đúng cho summary/mindmap (nhẹ, hỏng thì mất một tính năng), và
    sai cho ingest — đo trên production 2026-09-05, ingest một PDF 190 KB đẩy tiến
    trình web từ 332 MB lên >425 MB rồi bị OOM killer giết, kéo theo cả `/health` và
    `/sources/<id>/status` cùng chết 61 giây. "Chạy tạm trong web" ở đây không phải
    dự phòng, nó là chính cái đã làm sập dịch vụ.

    Cờ này KHÔNG đụng nhánh `QUEUE_ENABLED=false`: ở đó thread là chế độ chạy được
    chọn có chủ đích (máy dev, demo), không phải một lượt dự phòng sau khi hỏng.
    """
    args = tuple(args)
    # L-M1-6: both paths go through the lifecycle boundary. A thread is started
    # (and tracked) only while the process is not closed for drain; a broker
    # send is opened with begin_send, so drain waits for it and accounts its
    # outcome. Once closed, both refuse, record the job as interrupted
    # (drain_refused) and raise DispatchRefused (503).
    #
    # Caller contract: EnqueueFailed means definitely NOT sent (safe to clean
    # up). A send whose outcome is unknown returns mode "rq_pending" (handed to
    # recovery) or "rq_unknown" (could not be handed off) and must be treated
    # like an accepted job: keep its row, document and input.
    if not queue_enabled():
        _lifecycle.start_background(func, args, name=f"bg-{queue}", job_id=job_id)
        _qlog("enqueue_thread", queue=queue, mode="disabled", job_id=job_id)
        return {"mode": "thread"}
    token = _lifecycle.begin_send(job_id)
    outcome = _lifecycle.UNCERTAIN
    q = None
    attempted = False
    try:
        q = get_queue(queue)
        _preflight(q)
        # From here bytes may reach the broker. No error after this line is read
        # as "not accepted": not by type, not by message, not by a nested cause.
        attempted = True
        q.enqueue(func, *args, job_timeout=_job_timeout(), job_id=job_id,
                  result_ttl=3600, failure_ttl=86400)
        outcome = _lifecycle.SENT
        _qlog("enqueue_rq", queue=queue, job_id=job_id)
        return {"mode": "rq"}
    except Exception as exc:  # noqa: BLE001 — never let a broken queue block work
        if not attempted:
            # get_queue or the pre-flight ping failed: nothing was sent, so a
            # local fallback (or a definite refusal) cannot duplicate it.
            outcome = _lifecycle.FAILED
            if fail_closed:
                _qlog("enqueue_failed_fail_closed", queue=queue, job_id=job_id, err=str(exc)[:80])
                raise EnqueueFailed(f"không đẩy được việc vào hàng đợi {queue}: "
                                    f"{type(exc).__name__}") from None
            _qlog("enqueue_failed_fallback_thread", queue=queue, job_id=job_id, err=str(exc)[:80])
            _lifecycle.start_background(func, args, name=f"bg-{queue}", job_id=job_id)
            return {"mode": "thread_fallback", "error": str(exc)[:120]}
        # The broker may already hold this job. Never run it here as well, and
        # never report it to the caller as refused: a refused result makes the
        # caller clean up the job row, the document and the staged input that the
        # broker's copy (or recovery) still needs.
        outcome = _resolve_uncertain_send(q, job_id)
        if outcome == _lifecycle.SENT:
            _qlog("enqueue_rq_verified_after_error", queue=queue, job_id=job_id,
                  err=str(exc)[:80])
            return {"mode": "rq", "verified_after_error": True}
        _qlog("enqueue_outcome_pending", queue=queue, job_id=job_id, outcome=outcome,
              err=str(exc)[:80])
        if outcome == _lifecycle.HANDED_OFF:
            return {"mode": "rq_pending", "handed_off": True}
        return {"mode": "rq_unknown", "handed_off": False}
    finally:
        _lifecycle.end_send(token, outcome, kind=queue)


def _preflight(q) -> None:
    """Reach the broker before sending. A failure here means nothing was sent."""
    conn = getattr(q, "connection", None)
    if conn is not None:
        conn.ping()


def _job_exists(job_id: str) -> bool:
    """Does the broker still hold this job (queued, running, deferred, or kept
    after it finished or failed)? Raises when the broker cannot be reached."""
    from rq.job import Job
    return bool(Job.exists(job_id, connection=_conn()))


SEND_RECOVERY_GRACE_SEC = int(os.environ.get("SEND_RECOVERY_GRACE_SEC", "60"))


def recover_uncertain_sends(finalize=None, grace_s: float | None = None,
                            now_monotonic=None, now_utc=None) -> dict:
    """Settle broker sends whose outcome was unknown, without a restart.

    Candidates: sends this process recorded (handed off or not), and active job
    rows tagged ``send_uncertain`` by any process. Once a candidate is older than
    the grace period, the broker is asked whether it holds the job:

    - yes -> RQ owns it; the tag is cleared and nothing else changes.
    - no  -> the send was lost. Two durable steps, so a crash or a failed write
      between them is retried by the next sweep instead of being forgotten:
        1. claim: the job row moves active -> interrupted with
           ``error_code=send_lost_finalizing``, by one conditional update. Only
           the winner goes on; a job a worker (or another sweeper) already moved
           on is left alone.
        2. finalize(job_id, kind, reservation_id): settles the document (only if
           still processing) and the usage reservation; it raises if it cannot.
           On success the marker becomes ``send_lost``. On failure it stays
           ``send_lost_finalizing`` and every later sweep retries step 2.
      A send with no job row has no claim step; it stays in this process's
      record until finalize succeeds.
    - broker unreachable -> nothing changes; the next sweep tries again.
    Nothing is ever re-sent here.
    """
    import time as _time
    grace = SEND_RECOVERY_GRACE_SEC if grace_s is None else grace_s
    mono = _time.monotonic() if now_monotonic is None else now_monotonic
    now = datetime.now(timezone.utc) if now_utc is None else now_utc
    from app.domains.jobs import jobs_store
    out = {"checked": 0, "broker_has_it": [], "claimed": [], "lost_final": [],
           "finalize_pending": [], "not_claimed": [], "skipped": False}

    def _finalize(job_id, kind, reservation_id, *, has_row):
        try:
            if finalize is not None:
                finalize(job_id, kind, reservation_id)
        except Exception:  # noqa: BLE001 — retried by the next sweep
            out["finalize_pending"].append(job_id)
            return
        if has_row and not jobs_store.complete_send_lost(job_id):
            out["finalize_pending"].append(job_id)
            return
        out["lost_final"].append(job_id)
        _lifecycle.resolve_send(job_id)

    # Step 2 retries first: claimed earlier (by any process), not yet finalized.
    try:
        finalizing = jobs_store.list_send_lost_finalizing()
    except Exception:  # noqa: BLE001
        finalizing = []
    for job_id, job_type, reservation_id in finalizing:
        _finalize(job_id, job_type, reservation_id, has_row=True)

    cands: dict = {}
    for job_id, since, kind, _handed in _lifecycle.pending_sends():
        if mono - since >= grace:
            cands[job_id] = kind
    try:
        rows = jobs_store.list_send_uncertain_jobs()
    except Exception:  # noqa: BLE001
        rows = []
    for job_id, job_type, updated_at in rows:
        try:
            age = (now - datetime.fromisoformat(updated_at)).total_seconds()
        except Exception:  # noqa: BLE001
            age = grace
        if age >= grace:
            cands.setdefault(job_id, job_type)
    done_already = {j for j, _t, _r in finalizing}
    for job_id, kind in cands.items():
        if job_id in done_already:
            continue
        try:
            held = _job_exists(job_id)
        except Exception:  # noqa: BLE001 — broker unreachable: decide nothing
            out["skipped"] = True
            break
        out["checked"] += 1
        if held:
            jobs_store.clear_send_uncertain(job_id)
            out["broker_has_it"].append(job_id)
            _lifecycle.resolve_send(job_id)
            continue
        row = jobs_store.get_job(job_id)
        if row is None:
            _finalize(job_id, kind, None, has_row=False)
            continue
        if not jobs_store.claim_send_lost(job_id):
            out["not_claimed"].append(job_id)   # someone else moved it on
            if (jobs_store.get_job(job_id) or {}).get("status") not in (
                    "pending", "running", "processing"):
                _lifecycle.resolve_send(job_id)
            continue
        out["claimed"].append(job_id)
        _finalize(job_id, kind or row.get("job_type"), row.get("usage_reservation_id"),
                  has_row=True)
    if out["claimed"] or out["broker_has_it"] or out["finalize_pending"]:
        _qlog("send_recovery", claimed=len(out["claimed"]), final=len(out["lost_final"]),
              pending=len(out["finalize_pending"]), broker_has_it=len(out["broker_has_it"]))
    return out


def _resolve_uncertain_send(q, job_id: str | None) -> str:
    """SENT if the broker has the job, HANDED_OFF if the job row was tagged for
    recovery, UNCERTAIN (unresolved) if neither could be done."""
    if q is not None and job_id:
        try:
            if q.fetch_job(job_id) is not None:
                return _lifecycle.SENT
        except Exception:  # noqa: BLE001 — verification is best effort
            pass
    return _lifecycle.HANDED_OFF if _lifecycle.hand_off(job_id) else _lifecycle.UNCERTAIN


def queue_stats() -> dict:
    """Queue depth view for /stats and /ready. Per-queue breakdown + aggregate totals.
    Fail-open (Redis down -> zeros + error). Aggregate keys (queued_count/started_count/
    failed_count/worker_count) are kept for /ready and backward compatibility."""
    stats: dict = {
        "enabled": queue_enabled(), "queued_count": 0, "started_count": 0,
        "failed_count": 0, "worker_count": 0, "oldest_queued_age_sec": None,
    }
    for name in QUEUE_NAMES:
        stats[name] = {"queued": 0, "started": 0, "failed": 0}
    if not queue_enabled():
        return stats
    try:
        from rq import Queue, Worker
        from rq.registry import StartedJobRegistry, FailedJobRegistry
        conn = _conn()
        oldest = None
        for name in QUEUE_NAMES:
            q = Queue(name, connection=conn)
            qn = int(q.count)
            sn = int(StartedJobRegistry(name, connection=conn).count)
            fn = int(FailedJobRegistry(name, connection=conn).count)
            stats[name] = {"queued": qn, "started": sn, "failed": fn}
            stats["queued_count"] += qn
            stats["started_count"] += sn
            stats["failed_count"] += fn
            ids = q.job_ids
            if ids:
                j = q.fetch_job(ids[0])
                if j is not None and getattr(j, "enqueued_at", None):
                    enq = j.enqueued_at
                    if enq.tzinfo is None:
                        enq = enq.replace(tzinfo=timezone.utc)
                    age = round((datetime.now(timezone.utc) - enq).total_seconds(), 1)
                    oldest = age if oldest is None else max(oldest, age)
        stats["oldest_queued_age_sec"] = oldest
        try:
            stats["worker_count"] = int(Worker.count(connection=conn))
        except Exception:
            pass
    except Exception as exc:  # noqa: BLE001
        stats["error"] = str(exc)[:80]
    return stats


def _live_job_ids() -> "set[str] | None":
    """Job ids visible in RQ registries (queued + started + deferred).
    Returns None if RQ/Redis is unreachable (caller must then fail safe)."""
    try:
        from rq import Queue
        from rq.registry import StartedJobRegistry, DeferredJobRegistry
        conn = _conn()
        live: set[str] = set()
        for name in QUEUE_NAMES:
            live.update(Queue(name, connection=conn).job_ids)
            live.update(StartedJobRegistry(name, connection=conn).get_job_ids())
            live.update(DeferredJobRegistry(name, connection=conn).get_job_ids())
        return live
    except Exception as exc:  # noqa: BLE001
        _qlog("reconcile_rq_unavailable", err=str(exc)[:80])
        return None


def reconcile_interrupted(*, workers_quiesced: bool = False) -> dict:
    """Mark orphaned active jobs interrupted on restart/shutdown — queue-aware.

    QUEUE_ENABLED=false -> today's behaviour: mark ALL active jobs interrupted
                           (single process; its threads all died).
    QUEUE_ENABLED=true  -> registry-aware: only mark jobs that are NOT visible in
                           RQ's queued/started/deferred registries. A live worker's
                           job (in StartedJobRegistry) and queued jobs are preserved.
                           If RQ is unreachable -> FAIL SAFE: touch nothing.
    Upload reservation settlement in EITHER mode requires affirmative
    worker quiescence (workers_quiesced). Default False: importing the app,
    a pre-stop marker, one configured worker, registry absence, and even a
    missing broker Job cannot prove that an old provider attempt cannot still
    commit. Only an isolated controller which has stopped ALL previous
    upload execution and blocked new admission (including broker dispatch)
    may supply this proof. No current runtime caller supplies it; the True
    branch is exercised only by isolated tests. Otherwise retain the lease:
    metering.reserve defaults to 900s since reservation (or last lease renewal);
    quota totals exclude it when expires_at <= now, independently of whether
    its status has been explicitly reconciled to expired. Already metered
    attempts remain charged. No atomic cross-SQLite/PostgreSQL claim.
    """
    from app.domains.jobs import jobs_store
    if not queue_enabled():
        lost = _claim_lost_sends_at_startup(jobs_store, live=None)
        jobs_store.mark_interrupted_jobs()      # skips rows still tagged send_uncertain
        if workers_quiesced is True:
            _settle_interrupted_uploads(jobs_store, live=None)
        keep = _still_uncertain(jobs_store)
        tai_lieu = _don_tai_lieu_ket(bo_qua=keep) if keep is not None else []
        _qlog("reconcile_mark_all", mode="disabled", tai_lieu=len(tai_lieu),
              send_lost=len(lost), documents_skipped=keep is None)
        return {"mode": "mark_all", "documents": tai_lieu, "send_lost": lost,
                "documents_skipped": keep is None}
    live = _live_job_ids()
    if live is None:
        return {"mode": "skipped"}  # RQ down -> don't corrupt live state
    lost = _claim_lost_sends_at_startup(jobs_store, live=live)
    active = jobs_store.list_active_jobs()
    stale = [jid for (jid, _t) in active if jid not in live]
    interrupted = []
    for jid in stale:
        try:
            if jobs_store.mark_reconciled(jid):   # never a row tagged send_uncertain
                interrupted.append(jid)
        except Exception:
            pass
    if workers_quiesced is True:
        _settle_interrupted_uploads(jobs_store, live=live)
    # `job_id == source_id` cho ingest, nên tập job còn sống dùng thẳng được làm tập
    # tài liệu KHÔNG được đụng tới: một worker đang chạy dở không bị web hạ xuống lỗi.
    # Tài liệu của job còn gắn send_uncertain cũng để cho send recovery; không đọc
    # được tập đó thì không hạ tài liệu nào (fail closed).
    keep = _still_uncertain(jobs_store)
    tai_lieu = _don_tai_lieu_ket(bo_qua=set(live) | keep) if keep is not None else []
    _qlog("reconcile_registry_aware", live=len(live), active=len(active),
          interrupted=len(interrupted), tai_lieu=len(tai_lieu), send_lost=len(lost),
          documents_skipped=keep is None)
    return {"mode": "registry", "interrupted": interrupted, "live_count": len(live),
            "documents": tai_lieu, "send_lost": lost, "documents_skipped": keep is None}


def _settle_interrupted_uploads(jobs_store, live: "set[str] | None") -> None:
    """Startup only: settle the reservations of non-resumable interrupted uploads.

    Caller must already prove that all previous upload workers are quiesced
    and new admission/dispatch is blocked, in either transport mode.
    These sequential reads and the metering write are NOT a cross-store fence.
    Queue ownership checks are further conservative exclusions only, not proof
    of quiescence. Never do this in worker_exit/drain. An unknown broker outcome
    or unreadable ledger leaves the lease alone; retry only at another proven
    quiescent point. Normal lease expiry remains the safety net.
    """
    try:
        rows = jobs_store.list_interrupted_upload_reservations()
        if not rows:
            return
        from app.domains.usage import get_reservation, get_operation_usage, finalize_reservation
    except Exception:
        _qlog("reconcile_upload_usage_unavailable")
        return
    settled = pending = 0
    for job_id, uid, reservation_id in rows:
        if not uid or not reservation_id or (live is not None and job_id in live):
            continue
        try:
            if live is not None and _job_exists(job_id):
                continue  # RQ still owns it, including a possibly stale registry
            row = jobs_store.get_job(job_id) or {}
            if (row.get("status") != "interrupted" or row.get("job_type") != "ingest"
                    or row.get("error_code") in ("send_uncertain", "send_lost_finalizing", "send_lost")
                    or row.get("user_id") != uid or row.get("usage_reservation_id") != reservation_id):
                continue
            reservation = get_reservation(reservation_id, user_id=uid) or {}
            if (reservation.get("status") != "reserved" or
                    str(reservation.get("job_id")) != job_id or
                    reservation.get("feature") != "upload" or reservation.get("operation") != "ingest"
                    or reservation.get("lease_owner") != f"ingest:{job_id}"):
                continue
            usage = get_operation_usage(reservation_id, user_id=uid)
            if usage is None:
                pending += 1
                continue
            # Preserve prior metered attempts; do not fabricate usage for a
            # provider call whose completion was lost when the process died.
            # Existing terminal reservations are never reopened/overwritten.
            if finalize_reservation(reservation_id, status="failed" if usage["total_tokens"] else "released"):
                settled += 1
        except Exception:
            pending += 1
    if settled or pending:
        _qlog("reconcile_upload_usage", settled=settled, pending=pending)


def _still_uncertain(jobs_store) -> "set[str] | None":
    """Job ids still tagged send_uncertain after the startup claims, or None if
    they cannot be read (then startup leaves documents alone)."""
    try:
        return {r[0] for r in jobs_store.list_send_uncertain_jobs()}
    except Exception as exc:  # noqa: BLE001
        _qlog("reconcile_send_uncertain_unreadable", err=str(exc)[:80])
        return None


def _claim_lost_sends_at_startup(jobs_store, live: "set[str] | None") -> list:
    """Sends of unknown outcome keep their own recovery across a restart.

    A row tagged ``send_uncertain`` that startup would mark interrupted (absent
    from the RQ registries, or every active row when the queue is off) is moved
    by ``claim_send_lost`` instead of the generic update. It then carries the
    ``send_lost_finalizing`` marker, so the maintenance sweep finishes it
    (document and usage reservation) the same way as a sweep that found the
    send lost during service. A row the broker still holds is left untouched.
    Nothing is re-sent. Never raises: startup must not be blocked. This pass is
    best-effort; the generic writes below exclude rows still tagged
    send_uncertain themselves, so a failed claim leaves the row to the sweep.
    """
    try:
        rows = jobs_store.list_send_uncertain_jobs()
    except Exception as exc:  # noqa: BLE001
        _qlog("reconcile_send_uncertain_failed", err=str(exc)[:80])
        return []
    lost = []
    for job_id, _job_type, _updated in rows:
        if live is not None and job_id in live:
            continue
        try:
            if jobs_store.claim_send_lost(job_id):
                lost.append(job_id)
        except Exception as exc:  # noqa: BLE001
            _qlog("reconcile_send_lost_claim_failed", job_id=job_id, err=str(exc)[:80])
    return lost


def _don_tai_lieu_ket(bo_qua: "set[str] | None" = None) -> list:
    """Hạ những tài liệu kẹt `processing` xuống lỗi. Hỏng thì nuốt — đây là dọn dẹp
    lúc khởi động, không được phép ngăn ứng dụng lên."""
    try:
        from app.domains.documents import repository as _docs
        return _docs.reconcile_interrupted_documents(bo_qua=bo_qua)
    except Exception as exc:  # noqa: BLE001
        _qlog("reconcile_documents_failed", err=str(exc)[:80])
        return []
