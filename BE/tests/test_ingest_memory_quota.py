"""Post-index quota handling with the real chunk index and memory orchestration."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest


@pytest.mark.parametrize("overage", [True, False], ids=["summary-overage", "complete"])
def test_metered_document_memory_summary(client, monkeypatch, tmp_path, overage):
    import app.main as api
    import shared.config as cfg
    from app.clients import llm_factory
    from app.domains import usage
    from app.domains.documents import repository
    from app.domains.jobs import jobs_store
    from app.domains.memory import tree
    from app.domains.usage.accounting import INGEST_QUOTA_ERROR
    from app.domains.vectorstore import store
    from app.graphs.ingest_graph import build_ingest_graph

    for key, value in {
        "USAGE_DB_PATH": tmp_path / "usage.sqlite", "JOBS_DB_PATH": tmp_path / "jobs.sqlite",
        "DATA_DIR": tmp_path, "LOG_DB_PATH": tmp_path / "logs.sqlite", "USE_LC_INGEST": "0",
        "USE_MARKDOWN_INGEST": "0", "USE_LC_VECTOR_STORE": "0", "STORE_PREFIX_EMBEDDINGS": "0",
    }.items():
        monkeypatch.setenv(key, str(value))
    cfg.reload()
    monkeypatch.setattr(store, "INDEX_DIR", tmp_path)
    monkeypatch.setattr(store, "INDEX_PATH", str(tmp_path / "index.faiss"))
    monkeypatch.setattr(store, "META_PATH", str(tmp_path / "index.json"))
    for name in ("MEMORY_TREES_PATH", "MEMORY_INDEX_PATH", "MEMORY_INDEX_META_PATH"):
        monkeypatch.setattr(tree, name, tmp_path / getattr(tree, name).name)
    monkeypatch.setattr(tree, "_DIM_BY_IDENTITY", {})
    calls = []
    def encode(texts, **kwargs):
        return np.tile(np.array([1, 0], dtype="float32"), (len(texts), 1))

    def memory_encode(texts, **kwargs):
        calls.append("memory-embed")
        return encode(texts)

    monkeypatch.setattr(store, "_skip_faiss_in_ci", lambda: False)
    monkeypatch.setattr(store, "_require_embedding_model", lambda: SimpleNamespace(encode=encode))
    monkeypatch.setattr(llm_factory, "get_embeddings", lambda: SimpleNamespace())
    monkeypatch.setattr(tree, "_require_mem_model", lambda: SimpleNamespace(encode=memory_encode))
    def ask(prompt, *, usage_context, usage_attempt_id, **kwargs):
        calls.append(usage_attempt_id)
        usage.record_provider_response(usage_context, SimpleNamespace(usage_metadata={"total_tokens": 2}),
                                       attempt_id=usage_attempt_id, provider="fixture")
        return "Synthetic summary"

    monkeypatch.setattr(tree, "ask_ai", ask)
    for name in ("replace_sections", "replace_chunks", "set_counts"):
        monkeypatch.setattr(repository, name, Mock(return_value={}))
    statuses = []
    graph = build_ingest_graph(
        data_dir=tmp_path, extract_text=lambda p: Path(p).read_text(),
        split_text=lambda text: [text], jobs_update=jobs_store.update_job,
        update_source_status=lambda sid, status, **kw: statuses.append((status, kw)),
        append_to_index=store.append_to_index, build_memory_tree_for_sources=tree.build_memory_tree_for_sources,
    )
    monkeypatch.setattr(api, "INGEST_GRAPH", graph)
    job, owner = "fixture", "synthetic-owner"
    reservation = usage.reserve(owner, feature="upload", operation="ingest",
                                tokens=1 if overage else 20, idempotency_key=job)
    jobs_store.create_job(job, job_type="ingest", user_id=owner)
    source = tmp_path / "lesson.txt"
    source.write_text("Synthetic study material")
    api._run_ingest_job(job, str(source), source.name,
                        usage.UsageReservationContext.from_reservation(reservation).to_dict())

    assert store.search_index("fixture query", k=1) == ["Synthetic study material"]
    row = jobs_store.get_job(job)
    status, detail = statuses[-1]
    assert detail["capabilities"]["chunk_query"] is True
    if overage:
        assert calls == ["memory-embed", "upload:memory:lesson_txt:document-summary"]
        event, = usage.list_events(owner)
        assert event["attempt_id"] == calls[-1] and event["status"] == "overage"
        assert usage.get_summary(owner)["used"] == 2
        assert row["status"] == "error" and row["error"] == detail["error"] == INGEST_QUOTA_ERROR
        assert status == "index_ready" and detail["capabilities"]["memory_query"] is False
        assert not tree.MEMORY_TREES_PATH.exists()
    else:
        assert row["status"] == "done" and status == "ready"
        assert detail["capabilities"]["memory_query"] is True
        assert tree._load_memory_trees()[0]["status"] == "completed"
        assert tree.MEMORY_INDEX_PATH.exists()
        assert usage.get_reservation(reservation["id"])["status"] == "committed"
