"""Persisted review schedule, scoped by the plan owner."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db import session_scope
from app.db.models import Document, ReviewAction, ReviewPlan, ReviewPlanItem

INITIAL_DAYS = {"critical_gap": 0, "review_needed": 1, "light_review": 3}
INTERVALS = (1, 3, 7, 14, 30)


def initial_due(status, now=None):
    now = now or datetime.now(timezone.utc)
    return now + timedelta(days=INITIAL_DAYS.get(status, 1))


def next_due(step, now):
    step = min(int(step or 0) + 1, len(INTERVALS))
    return step, now + timedelta(days=INTERVALS[step - 1])


def queue(user_id):
    now = datetime.now(timezone.utc)
    with session_scope() as s:
        rows = s.execute(select(ReviewPlanItem, ReviewPlan, Document)
            .join(ReviewPlan, ReviewPlan.id == ReviewPlanItem.review_plan_id)
            .join(Document, Document.id == ReviewPlan.document_id)
            .where(ReviewPlan.user_id == user_id, Document.status != "deleted",
                   ReviewPlanItem.archived_at.is_(None),
                   ReviewPlanItem.due_at.is_not(None), ReviewPlanItem.due_at <= now)
            .order_by(ReviewPlanItem.due_at, ReviewPlanItem.priority)).all()
        return {"items": [{"id": item.id, "topic": item.topic,
            "document_title": doc.title, "status": item.status,
            "priority": item.priority, "reason": item.reason,
            "review_tasks": list(item.review_tasks_json or [])[:5],
            "est_minutes": min(30, max(5, len(item.review_tasks_json or []) * 5)),
            "due_at": item.due_at.isoformat(), "review_plan_id": plan.id,
            "attempt_id": plan.attempt_id}
            for item, plan, doc in rows]}


def calendar(user_id, month, offset):
    start, end = month_bounds(month, offset)
    with session_scope() as s:
        due = s.execute(select(ReviewPlanItem.due_at)
            .join(ReviewPlan, ReviewPlan.id == ReviewPlanItem.review_plan_id)
            .join(Document, Document.id == ReviewPlan.document_id)
            .where(ReviewPlan.user_id == user_id, Document.status != "deleted",
                   ReviewPlanItem.archived_at.is_(None),
                   ReviewPlanItem.due_at >= start, ReviewPlanItem.due_at < end)).scalars()
        return {"days": _calendar_days(due, offset)}


def month_bounds(month, offset):
    try:
        start = datetime(month.year, month.month, 1, tzinfo=timezone.utc) - timedelta(minutes=offset)
        end_month = month.month + 1
        end_year = month.year
        if end_month == 13:
            end_month, end_year = 1, end_year + 1
        end = datetime(end_year, end_month, 1, tzinfo=timezone.utc) - timedelta(minutes=offset)
        return start, end
    except (OverflowError, ValueError) as exc:
        raise ValueError("month is outside the supported date range") from exc


def _calendar_days(due_times, offset):
    counts = {}
    for at in due_times:
        day = (at + timedelta(minutes=offset)).date().isoformat()
        counts[day] = counts.get(day, 0) + 1
    return [{"date": day, "count": counts[day]} for day in sorted(counts)]


def reviewed(user_id, item_id, key=None):
    now = datetime.now(timezone.utc)
    try:
        with session_scope() as s:
            receipt = None
            if key:
                receipt = s.execute(select(ReviewAction).where(
                    ReviewAction.user_id == user_id,
                    ReviewAction.idempotency_key == key)).scalar_one_or_none()
            if receipt is not None:
                if str(receipt.review_item_id) != str(item_id):
                    raise ValueError("Idempotency-Key already used for another review item")
                return _receipt_dict(receipt)
            row = s.execute(select(ReviewPlanItem)
                .join(ReviewPlan, ReviewPlan.id == ReviewPlanItem.review_plan_id)
                .where(ReviewPlanItem.id == item_id, ReviewPlan.user_id == user_id,
                       ReviewPlanItem.archived_at.is_(None)).with_for_update()).scalar_one_or_none()
            if row is None:
                return None
            # A same-item concurrent retry waits on the row lock above, then sees its receipt.
            if key:
                receipt = s.execute(select(ReviewAction).where(
                    ReviewAction.user_id == user_id,
                    ReviewAction.idempotency_key == key)).scalar_one_or_none()
            if receipt is not None:
                if str(receipt.review_item_id) != str(item_id):
                    raise ValueError("Idempotency-Key already used for another review item")
                return _receipt_dict(receipt)
            row.spacing_step, row.due_at = next_due(row.spacing_step, now)
            row.last_reviewed_at = now
            result = {"id": row.id, "last_reviewed_at": row.last_reviewed_at.isoformat(),
                      "due_at": row.due_at.isoformat(), "spacing_step": row.spacing_step}
            if key:
                s.add(ReviewAction(user_id=user_id, review_item_id=item_id,
                    idempotency_key=key, last_reviewed_at=now,
                    due_at=row.due_at, spacing_step=row.spacing_step))
            return result
    except IntegrityError:
        # Unique user/key handles concurrent requests for different items. The transaction
        # above rolls back; return the original receipt or report a key conflict.
        if key:
            with session_scope() as s:
                receipt = s.execute(select(ReviewAction).where(
                    ReviewAction.user_id == user_id,
                    ReviewAction.idempotency_key == key)).scalar_one_or_none()
                if receipt is not None:
                    if str(receipt.review_item_id) != str(item_id):
                        raise ValueError("Idempotency-Key already used for another review item")
                    return _receipt_dict(receipt)
        raise


def reschedule(user_id, item_id, day, offset):
    """Move an active user's item to midnight on their local calendar day."""
    due = datetime(day.year, day.month, day.day,
                   tzinfo=timezone(timedelta(minutes=offset))).astimezone(timezone.utc)
    with session_scope() as s:
        row = s.execute(select(ReviewPlanItem)
            .join(ReviewPlan, ReviewPlan.id == ReviewPlanItem.review_plan_id)
            .join(Document, Document.id == ReviewPlan.document_id)
            .where(ReviewPlanItem.id == item_id, ReviewPlan.user_id == user_id,
                   ReviewPlanItem.archived_at.is_(None), Document.status != "deleted")
            .with_for_update(of=ReviewPlanItem)).scalar_one_or_none()
        if row is None:
            return None
        row.due_at = due
        return {"id": row.id, "last_reviewed_at": row.last_reviewed_at.isoformat()
                if row.last_reviewed_at else None,
                "due_at": due.isoformat(), "spacing_step": row.spacing_step}


def _receipt_dict(receipt):
    return {"id": receipt.review_item_id,
            "last_reviewed_at": receipt.last_reviewed_at.isoformat(),
            "due_at": receipt.due_at.isoformat(),
            "spacing_step": receipt.spacing_step}
