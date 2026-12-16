"""Disposable upload worker, real graph and SQLite accounting, synthetic provider replies."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.mark.parametrize("case,limit", [
    ("first_batch", 1), ("last_batch", 3), ("enrichment", 1), ("complete", 8),
])
def test_ingest_stops_at_accounted_overage(client, tmp_path, monkeypatch, case, limit):
    import app.main as api
    import shared.config as cfg
    from app.clients import llm_factory
    from app.domains import usage
    from app.domains.documents import repository
    from app.domains.ingest import enrich
    from app.domains.jobs import jobs_store
    from app.domains.usage.accounting import INGEST_QUOTA_ERROR
    from app.domains.vectorstore import persistence
    from app.graphs.ingest_graph import build_ingest_graph

    enriched = case == "enrichment"
    for key, value in {
        "USAGE_DB_PATH": tmp_path / "usage.sqlite", "JOBS_DB_PATH": tmp_path / "jobs.sqlite",
        "DATA_DIR": tmp_path, "LOG_DB_PATH": tmp_path / "logs.sqlite", "MD_DIR": tmp_path / "md",
        "USE_LC_INGEST": "0", "USE_MARKDOWN_INGEST": str(int(enriched)),
        "CHUNK_STRATEGY": "markdown_header", "CONTEXTUAL_EMBEDDINGS": str(int(enriched)),
        "HYPO_QA": str(int(enriched)), "LATE_CHUNKING": "0",
    }.items():
        monkeypatch.setenv(key, str(value))
    cfg.reload()
    user, job = "fixture-owner", "fixture-upload"
    reservation = usage.reserve(user, feature="upload", operation="ingest", tokens=limit,
                                idempotency_key=job)
    context = usage.UsageReservationContext.from_reservation(reservation)
    jobs_store.create_job(job, job_type="ingest", user_id=user)
    source = tmp_path / "fixture.md"
    source.write_text("# Lesson\n\nFirst section.\n\nSecond section.", encoding="utf-8")

    chat = Mock()
    def fake_ask(prompt, *, usage_context, usage_attempt_id):
        chat(usage_attempt_id)
        usage.record_provider_response(usage_context, SimpleNamespace(usage_metadata={"total_tokens": 2}),
                                       attempt_id=usage_attempt_id, provider="fixture")
        return "Synthetic context"

    monkeypatch.setattr(enrich, "_default_ask", fake_ask)
    adapter = llm_factory.FptEmbeddings("fixture", batch_size=1)
    reply = {"data": [{"index": 0, "embedding": [0.1, 0.2]}], "usage": {"total_tokens": 2}}
    send = Mock(return_value=SimpleNamespace(status_code=200, json=lambda: reply))
    monkeypatch.setattr(adapter, "_goi_mot_lan", send)
    monkeypatch.setattr(llm_factory, "get_embeddings", lambda: adapter)
    for method in ("replace_sections", "replace_chunks", "set_counts"):
        monkeypatch.setattr(repository, method, Mock(return_value={}))
    publish = Mock(return_value={"published": False})
    monkeypatch.setattr(persistence, "cong_bo_sau_ingest", publish)
    append, tree, statuses = Mock(return_value=[0, 1]), Mock(), []
    graph = build_ingest_graph(
        data_dir=tmp_path, extract_text=lambda p: Path(p).read_text(encoding="utf-8"),
        split_text=lambda text: ["First section.", "Second section."],
        update_source_status=lambda sid, status, **kw: statuses.append((status, kw)),
        append_to_index=append, build_memory_tree_for_sources=tree, jobs_update=jobs_store.update_job,
    )
    monkeypatch.setattr(api, "INGEST_GRAPH", graph)
    api._run_ingest_job(job, str(source), source.name, context.to_dict())
    events = usage.list_events(user)
    row = jobs_store.get_job(job)
    if case == "complete":
        assert row["status"] == "done" and statuses[-1][0] == "ready"
        assert send.call_count == 2 and len(events) == 2
        assert usage.get_summary(user)["used"] == 4
        assert usage.get_reservation(reservation["id"])["status"] == "committed"
        append.assert_called_once()
        publish.assert_called_once()
        tree.assert_called_once()
    else:
        assert row["status"] == "error" and row["error"] == INGEST_QUOTA_ERROR
        assert statuses[-1][0] == "error" and statuses[-1][1]["error"] == INGEST_QUOTA_ERROR
        assert all(status not in {"index_ready", "ready"} for status, _ in statuses)
        assert send.call_count == {"first_batch": 1, "last_batch": 2, "enrichment": 0}[case]
        assert chat.call_count == int(enriched)
        assert usage.get_reservation(reservation["id"])["status"] == "overage"
        overage, = [e for e in events if e["status"] == "overage"]
        assert len(events) == send.call_count + chat.call_count
        replay = usage.commit_reservation(reservation["id"], attempt_id=overage["attempt_id"],
                                          close_reservation=False, total_tokens=2)
        assert replay["id"] == overage["id"]
        assert usage.get_summary(user)["used"] == 2 * len(events)
        append.assert_not_called()
        publish.assert_not_called()
        tree.assert_not_called()
