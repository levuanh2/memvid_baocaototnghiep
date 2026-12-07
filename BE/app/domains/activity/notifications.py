"""Notifications materialized idempotently from stored user events."""
from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert

from app.db import session_scope
from app.db.models import Document, Job, Notification, ReviewPlan, ReviewPlanItem


def _insert(s, user_id, key, kind, title, body, link):
    s.execute(insert(Notification).values(user_id=user_id, event_key=key, kind=kind,
        title=title, body=body, link=link).on_conflict_do_nothing(
        constraint="uq_notifications_user_event"))


def materialize(s, user_id):
    now = datetime.now(timezone.utc)
    today = now.date().isoformat()
    review_rows = s.execute(select(ReviewPlanItem).join(ReviewPlan,
        ReviewPlan.id == ReviewPlanItem.review_plan_id).where(
        ReviewPlan.user_id == user_id, ReviewPlanItem.archived_at.is_(None),
        ReviewPlanItem.due_at.is_not(None), ReviewPlanItem.due_at <= now)).scalars()
    for item in review_rows:
        _insert(s, user_id, f"review:{item.id}:{today}", "review_due", "Đến hạn ôn",
                item.topic, "/app/study/review")
    for doc in s.execute(select(Document).where(Document.user_id == user_id,
                  Document.status.in_(("completed", "failed")))).scalars():
        kind = "ingest_completed" if doc.status == "completed" else "ingest_failed"
        _insert(s, user_id, f"{kind}:{doc.id}", kind,
                "Đã xử lý xong tài liệu" if doc.status == "completed" else "Xử lý tài liệu thất bại",
                doc.title, "/app/study")
    for job in s.execute(select(Job).where(Job.user_id == user_id,
        Job.job_type.in_(("mindmap", "summary")),
        Job.status.in_(("completed", "failed")))).scalars():
        kind = f"{job.job_type}_{job.status}"
        inputs = job.input_json if isinstance(job.input_json, dict) else {}
        document_id = inputs.get("document_id")
        title = {("mindmap", "completed"): "Đã tạo sơ đồ tư duy",
                 ("mindmap", "failed"): "Tạo sơ đồ tư duy thất bại",
                 ("summary", "completed"): "Đã tạo tóm tắt",
                 ("summary", "failed"): "Tạo tóm tắt thất bại"}[(job.job_type, job.status)]
        _insert(s, user_id, f"job:{job.id}:{job.status}", kind,
                title, "Đã hoàn thành" if job.status == "completed" else "Vui lòng thử lại",
                f"/app/study/map/{document_id}" if document_id else "/app/study")
    from app.domains.jobs.jobs_store import db_path, get_conn
    if db_path().exists():
        conn = get_conn()
        try:
            rows = conn.execute("SELECT job_id, job_type, status FROM jobs WHERE user_id=? "
                "AND job_type IN ('mindmap','summary') AND status IN ('done','error')",
                (user_id,)).fetchall()
        finally:
            conn.close()
        for job_id, job_type, status in rows:
            result = "completed" if status == "done" else "failed"
            kind = f"{job_type}_{result}"
            title = {("mindmap", "completed"): "Đã tạo sơ đồ tư duy",
                     ("mindmap", "failed"): "Tạo sơ đồ tư duy thất bại",
                     ("summary", "completed"): "Đã tạo tóm tắt",
                     ("summary", "failed"): "Tạo tóm tắt thất bại"}[(job_type, result)]
            _insert(s, user_id, f"job:{job_id}:{result}", kind, title,
                    "Đã hoàn thành" if result == "completed" else "Vui lòng thử lại",
                    "/app/study")


def as_dict(row):
    return {"id": row.id, "kind": row.kind, "title": row.title, "body": row.body,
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
