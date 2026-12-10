"""Real PostgreSQL query bounds and JSON contracts for the read-only study APIs."""
from __future__ import annotations

import logging
import os
import json
import re
import statistics
import subprocess
import types
import uuid

import pytest
from sqlalchemy import event, select


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="requires disposable PostgreSQL")
def test_library_and_progress_query_counts_do_not_grow_with_documents(client, monkeypatch, caplog):
    import app.main as main
    from app.db import get_engine, session_scope
    from app.db.models import Document, User
    from app.domains.documents import repository as docs

    user_id = str(uuid.uuid4())
    with session_scope() as s:
        s.add(User(id=user_id, email=f"perf-{user_id}@example.test",
                   full_name="API fixture", password_hash="!", role="learner"))

    monkeypatch.setattr(main, "_require_app_user", lambda: (user_id, None))
    monkeypatch.setattr(main, "_require_usage_user", lambda: (user_id, None))
    monkeypatch.setattr(main, "_auth_protect_enabled", lambda: True)
    monkeypatch.setenv("API_PROFILE_ENABLED", "1")
    caplog.set_level(logging.INFO, logger="app.api_profile")
    engine = get_engine()
    # Exercise the missing-anonymous-account path deterministically, even when
    # another test has created that account in the shared disposable database.
    def missing_anonymous_user():
        with session_scope() as s:
            return s.execute(select(User.id).where(
                User.email == f"missing-{user_id}@example.test")).scalar_one_or_none()

    monkeypatch.setattr(docs, "anonymous_user_id", missing_anonymous_user)
    counts = {}
    bench = {}
    baseline_overview = None
    baseline_docs = None
    baseline_weekly = None
    if os.getenv("API_PROFILE_BENCHMARK") == "1":
        source = subprocess.check_output(
            ["git", "show", "bc67fb7:BE/app/domains/progress/service.py"],
            text=True, encoding="utf-8")
        module = types.ModuleType("baseline_progress_service")
        exec(compile(source, "baseline_progress_service.py", "exec"), module.__dict__)
        baseline_overview = module.overview
        docs_source = subprocess.check_output(
            ["git", "show", "bc67fb7:BE/app/domains/documents/repository.py"],
            text=True, encoding="utf-8")
        baseline_docs = types.ModuleType("baseline_documents_repository")
        exec(compile(docs_source, "baseline_documents_repository.py", "exec"),
             baseline_docs.__dict__)
        baseline_docs.anonymous_user_id = missing_anonymous_user
        jobs_source = subprocess.check_output(
            ["git", "show", "bc67fb7:BE/app/domains/activity/job_events.py"],
            text=True, encoding="utf-8")
        baseline_jobs = types.ModuleType("baseline_job_events")
        exec(compile(jobs_source, "baseline_job_events.py", "exec"), baseline_jobs.__dict__)
        activity_source = subprocess.check_output(
            ["git", "show", "bc67fb7:BE/app/domains/activity/service.py"],
            text=True, encoding="utf-8")
        baseline_activity = types.ModuleType("baseline_activity_service")
        exec(compile(activity_source, "baseline_activity_service.py", "exec"),
             baseline_activity.__dict__)
        baseline_activity.terminal_jobs = baseline_jobs.terminal_jobs
        baseline_weekly = baseline_activity.weekly
        from app.domains.progress import service as progress_service
        from app.domains.activity import service as activity_service
        original_overview = progress_service.overview
        original_weekly = activity_service.weekly
        original_all_rows = docs.all_rows

        def sample(path, key, variant):
            values = {}
            first_body = None
            first_bytes = None
            for _ in range(5):
                if key == "library":
                    docs.invalidate_cache()
                    if variant == "before":
                        baseline_docs.invalidate_cache()
                caplog.clear()
                response = client.get(path)
                assert response.status_code == 200
                if first_body is None:
                    first_body = response.get_json()
                    first_bytes = response.get_data()
                for record in caplog.records:
                    match = re.search(r"stage=(\w+) ms=([\d.]+) queries=(\d+)", record.message)
                    if match:
                        stage, ms, queries = match.groups()
                        values.setdefault(stage, []).append((float(ms), int(queries)))
            metrics = {stage: {"ms": round(statistics.median(v[0] for v in rows), 3),
                               "queries": int(statistics.median(v[1] for v in rows))}
                       for stage, rows in values.items()}
            return metrics, first_body, first_bytes
    try:
        for n in (0, 10, 50, 200):
            previous = max((k for k in counts), default=0)
            if n > previous:
                with session_scope() as s:
                    s.add_all(Document(id=str(uuid.uuid4()), user_id=user_id,
                                       title=f"Fixture {i}.pdf", file_type="pdf",
                                       file_path=f"fixture/{i}.pdf", status="completed",
                                       metadata_json={"source_stem": f"fixture_{i}"})
                              for i in range(previous, n))
            docs.invalidate_cache()
            for path, key in (("/api/library", "library"),
                              ("/api/progress/overview", "overview"),
                              ("/api/progress/concepts", "concepts"),
                              ("/api/progress/attempts?limit=200", "attempts"),
                              ("/api/progress/weekly", "weekly")):
                queries = 0

                def count(*_args):
                    nonlocal queries
                    queries += 1

                event.listen(engine, "before_cursor_execute", count)
                try:
                    response = client.get(path)
                finally:
                    event.remove(engine, "before_cursor_execute", count)
                assert response.status_code == 200, (path, response.get_json())
                body = response.get_json()
                if key == "library":
                    assert set(body) == {"documents", "collections"}
                    assert len(body["documents"]) == n
                    if n:
                        assert {"document_id", "title", "ai", "knowledge", "tags",
                                "collection_id", "last_opened_at"} <= set(body["documents"][0])
                elif key == "overview":
                    assert body["document_count"] == n
                    assert {"quiz_count", "attempt_count", "completion_rate",
                            "average_percentage", "weak_concept_count",
                            "mastered_concept_count"} <= set(body)
                elif key == "concepts":
                    assert set(body) == {"concepts"}
                elif key == "attempts":
                    assert set(body) == {"attempts"}
                else:
                    assert set(body) == {"days", "basis"} and len(body["days"]) == 7
                counts.setdefault(n, {})[key] = queries
                if baseline_overview is not None:
                    from app.domains.progress import service as progress_service
                    if key == "library":
                        monkeypatch.setattr(docs, "all_rows", baseline_docs.all_rows)
                    if key == "overview":
                        monkeypatch.setattr(progress_service, "overview", baseline_overview)
                    if key == "weekly":
                        monkeypatch.setattr(activity_service, "weekly", baseline_weekly)
                    before, before_body, before_bytes = sample(path, key, "before")
                    if key == "library":
                        monkeypatch.setattr(docs, "all_rows", original_all_rows)
                    if key == "overview":
                        monkeypatch.setattr(progress_service, "overview", original_overview)
                    if key == "weekly":
                        monkeypatch.setattr(activity_service, "weekly", original_weekly)
                    after, after_body, after_bytes = sample(path, key, "after")
                    assert before_body == after_body, (n, key)
                    assert before_bytes == after_bytes, (n, key)
                    bench.setdefault(n, {})[key] = {"before": before, "after": after}
        for key in ("library", "overview", "concepts", "attempts", "weekly"):
            # Empty libraries skip the language lookup and anonymous owner lookup.
            assert len({counts[n][key] for n in (10, 50, 200)}) == 1, counts
        assert counts[200]["overview"] <= 4, counts
        assert counts[200]["library"] <= 15, counts
        assert any("stage=total" in r.message for r in caplog.records)
        if bench:
            print("API_PROFILE_BENCHMARK=" + json.dumps(bench, sort_keys=True))
    finally:
        with session_scope() as s:
            s.delete(s.get(User, user_id))
        docs.invalidate_cache()
