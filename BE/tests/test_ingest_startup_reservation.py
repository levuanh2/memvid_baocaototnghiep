"""Startup reconcile uses real temporary SQLite ledgers; no providers/broker."""
import pytest

from app.domains.jobs import jobs_store as js
from app.domains.usage import metering as usage
from app.jobs import queue as q


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("JOBS_DB_PATH", str(tmp_path / "jobs.sqlite"))
    monkeypatch.setenv("USAGE_DB_PATH", str(tmp_path / "usage.sqlite"))
    monkeypatch.setenv("QUEUE_ENABLED", "false")
    monkeypatch.setattr(q, "_don_tai_lieu_ket", lambda **kwargs: [])


def upload(jid, *, status="running", error_code=None, feature="upload", operation="ingest",
           user_id="user", reservation_user="user", reservation_job=None, job_type="ingest",
           lease_owner=None):
    r = usage.reserve(reservation_user, feature=feature, operation=operation, tokens=100,
                      idempotency_key=f"upload:{jid}", job_id=reservation_job or jid,
                      lease_seconds=900, lease_owner=lease_owner or f"ingest:{jid}")
    js.create_job(jid, job_type, status=status, user_id=user_id,
                  usage_reservation_id=r["id"], error_code=error_code)
    return r["id"]


def test_startup_thread_releases_orphan_and_preserves_paid_attempt():
    empty = upload("empty")
    partial = upload("partial", status="interrupted", error_code="drain_cut")
    done = upload("done", status="done")
    terminal = upload("terminal")
    usage.commit_reservation(terminal, input_tokens=5)
    usage.commit_reservation(partial, attempt_id="embed-1", embedding_tokens=12,
                             close_reservation=False)
    assert usage.get_summary("user")["reserved"] == 288
    q.reconcile_interrupted(workers_quiesced=True)
    assert js.get_job("empty")["status"] == "interrupted"
    assert usage.get_reservation(empty)["status"] == "released"
    assert usage.get_reservation(partial)["status"] == "failed"
    assert usage.get_reservation(terminal)["status"] == "committed"
    assert usage.get_reservation(done)["status"] == "reserved"
    assert usage.get_summary("user")["used"] == 17
    assert usage.get_summary("user")["reserved"] == 100
    q.reconcile_interrupted(workers_quiesced=True)
    assert usage.get_summary("user")["used"] == 17
    assert usage.get_operation_usage(partial)["attempt_count"] == 1


def test_rq_preserves_live_and_broker_owned_rows(monkeypatch):
    monkeypatch.setenv("QUEUE_ENABLED", "true")
    live = upload("live")
    owned = upload("owned")
    stale = upload("stale")
    monkeypatch.setattr(q, "_live_job_ids", lambda: {"live"})
    monkeypatch.setattr(q, "_job_exists", lambda jid: jid == "owned")
    q.reconcile_interrupted(workers_quiesced=True)
    assert js.get_job("live")["status"] == "running"
    assert usage.get_reservation(live)["status"] == "reserved"
    assert usage.get_reservation(owned)["status"] == "reserved"
    assert usage.get_reservation(stale)["status"] == "released"


def test_rq_unknown_registry_or_job_ownership_leaves_lease(monkeypatch):
    monkeypatch.setenv("QUEUE_ENABLED", "true")
    r = upload("stale")
    monkeypatch.setattr(q, "_live_job_ids", lambda: None)
    assert q.reconcile_interrupted()["mode"] == "skipped"
    assert js.get_job("stale")["status"] == "running"
    def unavailable(_jid):
        raise RuntimeError("broker unavailable")
    monkeypatch.setattr(q, "_live_job_ids", set)
    monkeypatch.setattr(q, "_job_exists", unavailable)
    q.reconcile_interrupted(workers_quiesced=True)
    assert usage.get_reservation(r)["status"] == "reserved"
    # Even with broker absence, default startup cannot prove worker quiescence.
    monkeypatch.setattr(q, "_job_exists", lambda jid: False)
    q.reconcile_interrupted()
    assert usage.get_reservation(r)["status"] == "reserved"
    # Only an isolated fixture with no worker running can assert quiescence.
    q.reconcile_interrupted(workers_quiesced=True)
    assert usage.get_reservation(r)["status"] == "released"


def test_unrelated_or_uncertain_reservations_not_settled():
    wrong_owner = upload("owner", reservation_user="other")
    wrong_job = upload("job", reservation_job="different")
    wrong_kind = upload("kind", feature="chat", operation="ask")
    wrong_lease = upload("lease", lease_owner="another-worker")
    resumable = upload("query", job_type="query")
    uncertain = upload("lost", error_code="send_uncertain")
    q.reconcile_interrupted(workers_quiesced=True)
    assert js.get_job("lost")["error_code"] == "send_lost_finalizing"
    for rid in (wrong_owner, wrong_job, wrong_kind, wrong_lease, resumable, uncertain):
        assert usage.get_reservation(rid)["status"] == "reserved"


def test_usage_failure_does_not_block_startup_and_next_startup_retries(monkeypatch):
    r = upload("retry")
    from app.domains import usage as api
    def unavailable(*args, **kwargs):
        raise RuntimeError("ledger unavailable")
    with monkeypatch.context() as m:
        m.setattr(api, "get_operation_usage", unavailable)
        q.reconcile_interrupted(workers_quiesced=True)
    assert js.get_job("retry")["status"] == "interrupted"
    assert usage.get_reservation(r)["status"] == "reserved"
    q.reconcile_interrupted(workers_quiesced=True)
    assert usage.get_reservation(r)["status"] == "released"

def test_unproven_thread_startup_retains_lease():
    r = upload("default")
    q.reconcile_interrupted()
    assert js.get_job("default")["status"] == "interrupted"
    assert usage.get_reservation(r)["status"] == "reserved"
    q.reconcile_interrupted(workers_quiesced=True)
    assert usage.get_reservation(r)["status"] == "released"


def test_rq_stale_snapshot_and_missing_job_cannot_finalize_active_attempt(monkeypatch):
    monkeypatch.setenv("QUEUE_ENABLED", "true")
    r = upload("active-but-unseen")
    monkeypatch.setattr(q, "_live_job_ids", set)
    monkeypatch.setattr(q, "_job_exists", lambda jid: False)
    # Even repeated snapshots of a missing broker Job do not fence a worker.
    q.reconcile_interrupted()
    q.reconcile_interrupted()
    assert js.get_job("active-but-unseen")["status"] == "interrupted"
    assert usage.get_reservation(r)["status"] == "reserved"
    # Synthetic in-flight attempt can still commit after the startup sweep.
    event = usage.commit_reservation(r, attempt_id="late-provider",
                                     embedding_tokens=19, close_reservation=False)
    assert event["total_tokens"] == 19
    assert usage.get_summary("user")["used"] == 19
    assert usage.get_summary("user")["reserved"] == 81
    assert usage.get_reservation(r)["status"] == "reserved"
    # Explicitly isolated fixture: no outstanding worker/dispatch now.
    q.reconcile_interrupted(workers_quiesced=True)
    assert usage.get_reservation(r)["status"] == "failed"
    assert usage.get_summary("user")["used"] == 19
    assert usage.get_summary("user")["reserved"] == 0


@pytest.mark.parametrize("queue_enabled", ["false", "true"])
def test_unproven_startup_lease_expiry_frees_admission_at_900_seconds(monkeypatch, queue_enabled):
    from datetime import datetime, timedelta, timezone

    t0 = datetime(2026, 12, 10, tzinfo=timezone.utc)
    now = [t0]
    monkeypatch.setattr(usage, "_now", lambda: now[0])
    monkeypatch.setenv("QUEUE_ENABLED", queue_enabled)
    monkeypatch.setattr(q, "_live_job_ids", set)
    monkeypatch.setattr(q, "_job_exists", lambda jid: False)
    r = upload("lease")
    usage.commit_reservation(r, attempt_id="partial", embedding_tokens=12,
                             close_reservation=False)
    now[0] = t0 + timedelta(seconds=899)
    q.reconcile_interrupted()
    assert usage.get_reservation(r)["status"] == "reserved"
    assert usage.get_summary("user")["reserved"] == 88
    now[0] = t0 + timedelta(seconds=900)
    assert usage.get_summary("user")["reserved"] == 0
    assert usage.get_summary("user")["used"] == 12
    # Admission expiry is not terminalization; reaper is explicit.
    assert usage.get_reservation(r)["status"] == "reserved"
    assert usage.reconcile_stale_reservations() == 1
    assert usage.get_reservation(r)["status"] == "expired"
    assert usage.get_summary("user")["used"] == 12
