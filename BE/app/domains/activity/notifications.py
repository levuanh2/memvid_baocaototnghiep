"""Notifications materialized idempotently from stored user events."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.db import session_scope
from app.db.models import Document, Notification, ReviewPlan, ReviewPlanItem, UserPreference
from app.domains.activity.job_events import terminal_jobs, utc

# Document and job events older than this never become notifications: without it the
# first poll after release turned every user's whole upload history into unread items.
RECENT_EVENTS = timedelta(days=7)


def _insert(s, user_id, key, kind, title, body, link, at=None):
    dialect = s.get_bind().dialect.name
    values = dict(user_id=user_id, event_key=key, kind=kind,
                  title=title, body=body, link=link)
    if at is not None:
        values["created_at"] = at  # the event's own time, so the list shows its real age
    if dialect == "sqlite":
        statement = sqlite_insert(Notification).values(**values).on_conflict_do_nothing(
            index_elements=(Notification.user_id, Notification.event_key))
    else:
        statement = pg_insert(Notification).values(**values).on_conflict_do_nothing(
            constraint="uq_notifications_user_event")
    s.execute(statement)


def materialize(s, user_id):
    prefs = next(iter(s.execute(select(UserPreference).where(
        UserPreference.user_id == user_id)).scalars()), None)
    review_enabled = prefs is None or prefs.notify_review_due
    ingest_enabled = prefs is None or prefs.notify_ingest
    jobs_enabled = prefs is None or prefs.notify_jobs
    now = datetime.now(timezone.utc)
    today = now.date().isoformat()
    review_rows = s.execute(select(ReviewPlanItem).join(ReviewPlan,
        ReviewPlan.id == ReviewPlanItem.review_plan_id).join(Document,
        Document.id == ReviewPlan.document_id).where(
        ReviewPlan.user_id == user_id, ReviewPlanItem.archived_at.is_(None),
        Document.status != "deleted", ReviewPlanItem.due_at.is_not(None),
        ReviewPlanItem.due_at <= now)).scalars() if review_enabled else ()
    for item in review_rows:
        _insert(s, user_id, f"review:{item.id}:{today}", "review_due", "Đến hạn ôn",
                item.topic, "/app/study/review")
    since = now - RECENT_EVENTS
    for doc in s.execute(select(Document).where(Document.user_id == user_id,
                  Document.status.in_(("completed", "failed")),
                  # created_at, not updated_at: opening a document bumps updated_at.
                  Document.created_at >= since)).scalars() if ingest_enabled else ():
        kind = "ingest_completed" if doc.status == "completed" else "ingest_failed"
        _insert(s, user_id, f"{kind}:{doc.id}", kind,
                "Đã xử lý xong tài liệu" if doc.status == "completed" else "Xử lý tài liệu thất bại",
                doc.title, "/app/study", at=utc(doc.created_at))
    for job_id, job_type, outcome, at, document_id in (terminal_jobs(s, user_id) if jobs_enabled else ()):
        if job_type not in ("mindmap", "summary"):
            continue
        at = utc(at)
        if at is None or at < since:
            continue
        kind = f"{job_type}_{outcome}"
        title = {("mindmap", "completed"): "Đã tạo sơ đồ tư duy",
                 ("mindmap", "failed"): "Tạo sơ đồ tư duy thất bại",
                 ("summary", "completed"): "Đã tạo tóm tắt",
                 ("summary", "failed"): "Tạo tóm tắt thất bại"}[(job_type, outcome)]
        _insert(s, user_id, f"job:{job_id}:{outcome}", kind,
                title, "Đã hoàn thành" if outcome == "completed" else "Vui lòng thử lại",
                f"/app/study/map/{document_id}" if document_id else "/app/study", at=at)


def as_dict(row):
    return {"id": row.id, "kind": row.kind, "title": row.title, "body": row.body,
            "category": "system" if row.kind.startswith("ingest_") else "study",
            "link": row.link, "created_at": row.created_at.isoformat(),
            "read_at": row.read_at.isoformat() if row.read_at else None}


def list_items(user_id, unread_only=False):
    with session_scope() as s:
        materialize(s, user_id)
        q = select(Notification).where(Notification.user_id == user_id)
        if unread_only:
            q = q.where(Notification.read_at.is_(None))
        rows = s.execute(q.order_by(Notification.created_at.desc(), Notification.id.desc())).scalars()
        return {"items": [as_dict(row) for row in rows]}


def unread_count(user_id):
    with session_scope() as s:
        materialize(s, user_id)
        count = s.execute(select(func.count(Notification.id)).where(
            Notification.user_id == user_id, Notification.read_at.is_(None))).scalar_one()
        return {"count": count}


def mark_read(user_id, notification_id):
    with session_scope() as s:
        row = s.execute(select(Notification).where(Notification.id == notification_id,
            Notification.user_id == user_id).with_for_update()).scalar_one_or_none()
        if row is None:
            return None
        if row.read_at is None:
            row.read_at = datetime.now(timezone.utc)
        return as_dict(row)


def mark_all_read(user_id):
    with session_scope() as s:
        result = s.execute(update(Notification).where(Notification.user_id == user_id,
            Notification.read_at.is_(None)).values(read_at=datetime.now(timezone.utc)))
        return {"updated": result.rowcount}
