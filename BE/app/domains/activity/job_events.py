"""Terminal generation jobs from the stores used by the current pipelines."""
import json
from datetime import datetime, timezone

from sqlalchemy import select

from app.db.models import Document, GuidedMindmapJob, Job, KnowledgeMap


def utc(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _sources(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    return value if isinstance(value, list) else []


def terminal_jobs(s, user_id, *, documents=None):
    """Return (id, type, outcome, timestamp, document_id) for visible jobs."""
    docs = documents if documents is not None else s.execute(
        select(Document).where(Document.user_id == user_id,
                               Document.status != "deleted")).scalars().all()
    by_id = {str(doc.id): doc for doc in docs}
    by_stem = {}
    for doc in docs:
        meta = doc.metadata_json if isinstance(doc.metadata_json, dict) else {}
        stem = meta.get("source_stem")
        if stem:
            by_stem.setdefault(stem, set()).add(str(doc.id))

    def resolve(candidate=None, sources=None, map_id=None):
        if candidate and str(candidate) in by_id:
            return str(candidate)
        if map_id:
            mapping = s.execute(select(KnowledgeMap.document_id).where(
                KnowledgeMap.id == map_id, KnowledgeMap.user_id == user_id)).scalar_one_or_none()
            if mapping and str(mapping) in by_id:
                return str(mapping)
        names = _sources(sources)
        if len(names) == 1:
            if str(names[0]) in by_id:
                return str(names[0])
            matches = by_stem.get(names[0], set())
            if len(matches) == 1:
                return next(iter(matches))
        return None

    result = []
    seen = set()
    for job in s.execute(select(Job).where(Job.user_id == user_id,
        Job.job_type.in_(("query", "summary", "mindmap")),
        Job.status.in_(("completed", "failed")))).scalars():
        inputs = job.input_json if isinstance(job.input_json, dict) else {}
        result.append((str(job.id), job.job_type, job.status, utc(job.updated_at),
                       resolve(inputs.get("document_id"))))
        seen.add(str(job.id))
    for job in s.execute(select(GuidedMindmapJob).where(GuidedMindmapJob.user_id == user_id,
        GuidedMindmapJob.status.in_(("done", "error", "failed")))).scalars():
        if job.job_id in seen:
            continue
        result.append((job.job_id, "mindmap", "completed" if job.status == "done" else "failed",
                       utc(job.completed_at or job.updated_at), resolve(sources=job.source_ids_json)))
        seen.add(job.job_id)

    from app.domains.jobs.jobs_store import db_path, get_conn
    if db_path().exists():
        conn = get_conn()
        try:
            rows = conn.execute("SELECT job_id, job_type, status, updated_at, result_json, "
                "source_ids_json, map_id, result_map_id FROM jobs WHERE user_id=? "
                "AND job_type IN ('query','summary','mindmap','study_map_generation') "
                "AND status IN ('done','error')", (user_id,)).fetchall()
        finally:
            conn.close()
        for job_id, kind, status, at, raw_result, sources, map_id, result_map_id in rows:
            if job_id in seen:
                continue
            try:
                payload = json.loads(raw_result) if raw_result else {}
            except ValueError:
                payload = {}
            payload = payload if isinstance(payload, dict) else {}
            document_id = resolve(payload.get("document_id"), sources,
                                  payload.get("map_id") if kind == "study_map_generation" else None)
            result.append((job_id, "mindmap" if kind == "study_map_generation" else kind,
                           "completed" if status == "done" else "failed", utc(at), document_id))
            seen.add(job_id)
    return result
