"""Activity derived only from persisted rows; no synthetic study time."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import load_only

from app.db import session_scope
from app.db.models import Document, Quiz, QuizAttempt
from app.domains.activity.job_events import terminal_jobs, utc

BASIS = "minutes_from_submitted_attempt_duration_only; events_count_real_rows"


def _events(s, user_id, start=None, end=None):
    events = []
    attempts = s.execute(select(QuizAttempt, Quiz, Document)
        .options(load_only(QuizAttempt.submitted_at, QuizAttempt.duration_seconds),
                 load_only(Quiz.quiz_type), load_only(Document.title))
        .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
        .join(Document, Document.id == Quiz.document_id)
        .where(QuizAttempt.user_id == user_id, QuizAttempt.submitted_at.is_not(None))).all()
    for attempt, quiz, doc in attempts:
        link = (f"/app/study/practice/{quiz.id}" if quiz.quiz_type == "practice"
                else f"/app/study/result/{attempt.id}")
        events.append((utc(attempt.submitted_at), "attempt_submitted", "Hoàn thành bài kiểm tra",
                       doc.title, link, max(0, attempt.duration_seconds or 0), doc.id))
    docs = s.execute(select(Document)
        .options(load_only(Document.title, Document.created_at,
                           Document.last_opened_at, Document.metadata_json))
        .where(Document.user_id == user_id,
                 Document.status != "deleted")).scalars().all()
    for doc in docs:
        events.append((utc(doc.created_at), "document_uploaded", "Đã tải tài liệu lên", doc.title,
                       f"/app/study/map/{doc.id}", 0, doc.id))
        if doc.last_opened_at:
            events.append((utc(doc.last_opened_at), "document_opened", "Đã mở tài liệu", doc.title,
                           f"/app/study/map/{doc.id}", 0, doc.id))
    kinds = {"query": ("chat_query", "Đã hỏi trợ lý"),
             "summary": ("summary_generated", "Đã tạo tóm tắt"),
             "mindmap": ("mindmap_generated", "Đã tạo sơ đồ tư duy")}
    for _, kind, outcome, at, document_id in terminal_jobs(s, user_id, documents=docs):
        if outcome != "completed" or at is None:
            continue
        events.append((at, kinds[kind][0], kinds[kind][1], "Hoàn thành",
                       f"/app/study/map/{document_id}" if document_id else "/app/study",
                       0, document_id))
    return [event for event in events if event[0] and
            (start is None or event[0] >= start) and (end is None or event[0] < end)]


def weekly(user_id, start_date, offset):
    try:
        start = datetime.combine(start_date, datetime.min.time(), timezone.utc) - timedelta(minutes=offset)
        end = start + timedelta(days=7)
        dates = [start_date + timedelta(days=index) for index in range(7)]
    except (OverflowError, ValueError) as exc:
        raise ValueError("week_start is outside the supported date range") from exc
    with session_scope() as s:
        events = _events(s, user_id, start, end)
    days = []
    for date in dates:
        matching = [e for e in events if (e[0] + timedelta(minutes=offset)).date() == date]
        days.append({"date": date.isoformat(), "minutes": sum(e[5] for e in matching) // 60,
                     "events": len(matching)})
    return {"days": days, "basis": BASIS}


def recent(user_id, limit):
    with session_scope() as s:
        events = _events(s, user_id)
    events.sort(key=lambda e: e[0], reverse=True)
    return {"items": [{"kind": kind, "title": title, "subtitle": subtitle,
                       "at": at.isoformat(), "link": link, "document_id": document_id}
                      for at, kind, title, subtitle, link, _, document_id in events[:limit]]}
