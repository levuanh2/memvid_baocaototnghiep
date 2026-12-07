"""Activity derived only from persisted rows; no synthetic study time."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.db import session_scope
from app.db.models import Document, Job, Quiz, QuizAttempt

BASIS = "minutes_from_submitted_attempt_duration_only; events_count_real_rows"


def _events(s, user_id, start=None, end=None):
    events = []
    attempts = s.execute(select(QuizAttempt, Quiz, Document)
        .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
        .join(Document, Document.id == Quiz.document_id)
        .where(QuizAttempt.user_id == user_id, QuizAttempt.submitted_at.is_not(None))).all()
    for attempt, quiz, doc in attempts:
        link = (f"/app/study/practice/{quiz.id}" if quiz.quiz_type == "practice"
                else f"/app/study/result/{attempt.id}")
        events.append((attempt.submitted_at, "attempt_submitted", "Hoàn thành bài kiểm tra",
                       doc.title, link, max(0, attempt.duration_seconds or 0), doc.id))
    docs = s.execute(select(Document).where(Document.user_id == user_id,
                 Document.status != "deleted")).scalars().all()
    for doc in docs:
        events.append((doc.created_at, "document_uploaded", "Đã tải tài liệu lên", doc.title,
                       f"/app/study/map/{doc.id}", 0, doc.id))
        if doc.last_opened_at:
            events.append((doc.last_opened_at, "document_opened", "Đã mở tài liệu", doc.title,
                           f"/app/study/map/{doc.id}", 0, doc.id))
    jobs = s.execute(select(Job).where(Job.user_id == user_id,
        Job.status == "completed", Job.job_type.in_(("query", "summary", "mindmap")))).scalars().all()
    kinds = {"query": ("chat_query", "Đã hỏi trợ lý"),
             "summary": ("summary_generated", "Đã tạo tóm tắt"),
             "mindmap": ("mindmap_generated", "Đã tạo sơ đồ tư duy")}
    seen_jobs = set()
    for job in jobs:
        seen_jobs.add(str(job.id))
        inputs = job.input_json if isinstance(job.input_json, dict) else {}
        document_id = inputs.get("document_id")
        events.append((job.updated_at, kinds[job.job_type][0], kinds[job.job_type][1],
                       "Hoàn thành", f"/app/study/map/{document_id}" if document_id else "/app/study",
                       0, document_id))
    from app.domains.jobs.jobs_store import db_path, get_conn
    if db_path().exists():
        conn = get_conn()
        try:
            rows = conn.execute("SELECT job_id, job_type, updated_at FROM jobs "
                "WHERE user_id=? AND status='done' AND job_type IN ('query','summary','mindmap')",
                (user_id,)).fetchall()
        finally:
            conn.close()
        for job_id, job_type, at in rows:
            if job_id in seen_jobs or not at:
                continue
            at = datetime.fromisoformat(at.replace("Z", "+00:00"))
            if at.tzinfo is None:
                at = at.replace(tzinfo=timezone.utc)
            events.append((at, kinds[job_type][0], kinds[job_type][1], "Hoàn thành",
                           "/app/study", 0, None))
    return [event for event in events if event[0] and
            (start is None or event[0] >= start) and (end is None or event[0] < end)]


def weekly(user_id, start_date, offset):
    start = datetime.combine(start_date, datetime.min.time(), timezone.utc) - timedelta(minutes=offset)
    end = start + timedelta(days=7)
    with session_scope() as s:
        events = _events(s, user_id, start, end)
    days = []
    for index in range(7):
        date = start_date + timedelta(days=index)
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
