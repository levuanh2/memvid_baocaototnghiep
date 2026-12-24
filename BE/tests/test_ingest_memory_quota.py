"""Persisted upload quota outcome through the owner-visible status route."""
from contextlib import contextmanager
from pathlib import Path
from sqlite3 import OperationalError
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session


@pytest.fixture
def document_database(monkeypatch, tmp_path):
    from app.db.models import Collection, Document, User
    from app.domains.documents import repository

    engine = create_engine(f"sqlite:///{tmp_path / 'documents.sqlite'}")
    # JSONB uses SQLAlchemy's JSON codec here; adapt only this engine's DDL.
    compiler = engine.dialect.type_compiler_instance
    compiler.visit_JSONB = compiler.visit_JSON

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    for model in (User, Collection, Document):
        model.__table__.create(engine)

    @contextmanager
    def scope():
        with Session(engine) as session, session.begin():
            yield session

    monkeypatch.setattr(repository, "session_scope", scope)
    # This SQLite fixture has no document_chunks table: number the private index from 0 (the
    # PostgreSQL floor has its own tests, test_chunk_id_floor*.py).
    from app.domains.vectorstore import store
    monkeypatch.setattr(store, "_chunk_id_floor", lambda: 0)
    yield scope, engine
    repository.invalidate_cache()
    engine.dispose()


@pytest.mark.parametrize("case", ["embedding-overage", "summary-overage", "summary-write-failure", "complete"])
def test_metered_document_memory_summary(client, monkeypatch, tmp_path, document_database, case):
    import app.main as api
    import shared.config as cfg
    from app.clients import llm_factory
    from app.db.models import Document, User
    from app.domains import usage
    from app.domains.documents import repository
    from app.domains.jobs import jobs_store
    from app.domains.memory import tree
    from app.domains.usage.accounting import INGEST_QUOTA_ERROR
    from app.domains.vectorstore import store
    from app.graphs.ingest_graph import build_ingest_graph

    scope, engine = document_database
    rejected_writes = []
    if case == "summary-write-failure":
        @event.listens_for(engine, "before_cursor_execute")
        def reject_quota_source_write(_, __, statement, parameters, *args):
            if statement.startswith("UPDATE documents SET") and INGEST_QUOTA_ERROR in parameters:
                rejected_writes.append(1)
                raise OperationalError("synthetic document write failure")

    for key, value in {
        "USAGE_DB_PATH": tmp_path / "usage.sqlite", "JOBS_DB_PATH": tmp_path / "jobs.sqlite",
        "DATA_DIR": tmp_path, "LOG_DB_PATH": tmp_path / "logs.sqlite", "USE_LC_INGEST": "0",
        "USE_MARKDOWN_INGEST": "0", "USE_LC_VECTOR_STORE": "0", "STORE_PREFIX_EMBEDDINGS": "0",
        "AUTH_PROTECT_APP_APIS": "1",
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
    if case == "embedding-overage":
        adapter = llm_factory.FptEmbeddings("fixture", batch_size=1)

        def send(_):
            calls.append("embedding")
            return SimpleNamespace(status_code=200, json=lambda: {
                "data": [{"index": 0, "embedding": [1.0, 0.0]}],
                "usage": {"total_tokens": 2},
            })

        monkeypatch.setattr(adapter, "_goi_mot_lan", send)
        monkeypatch.setattr(llm_factory, "get_embeddings", lambda: adapter)
    else:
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
    graph = build_ingest_graph(
        data_dir=tmp_path, extract_text=lambda p: Path(p).read_text(),
        split_text=lambda text: [text], jobs_update=jobs_store.update_job,
        update_source_status=api._update_source_status,
        append_to_index=store.append_to_index, build_memory_tree_for_sources=tree.build_memory_tree_for_sources,
    )
    monkeypatch.setattr(api, "INGEST_GRAPH", graph)
    job = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
    owner = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    monkeypatch.setattr(api, "_current_user_id", lambda: owner)
    with scope() as session:
        session.add(User(id=owner, full_name="Fixture owner", email="owner@example.test",
                         password_hash="fixture-only"))
    reservation = usage.reserve(owner, feature="upload", operation="ingest",
                                tokens=20 if case == "complete" else 1, idempotency_key=job)
    jobs_store.create_job(job, job_type="ingest", user_id=owner)
    source = tmp_path / "lesson.txt"
    source.write_text("Synthetic study material")
    repository.create(document_id=job, filename=source.name, file_type="txt",
                      file_path=str(source), user_id=owner, input_path=str(source))
    api._run_ingest_job(job, str(source), source.name,
                        usage.UsageReservationContext.from_reservation(reservation).to_dict())

    row = jobs_store.get_job(job)
    persisted = repository.get(job)
    response = client.get(f"/sources/{job}/status")
    assert response.status_code == 200
    visible = response.get_json()
    assert visible["status"] == persisted["status"]
    assert visible["capabilities"] == persisted.get("capabilities")
    assert visible.get("error") == persisted.get("error")
    with scope() as session:
        document = session.get(Document, job)
        assert document.user_id == owner
        assert document.metadata_json["ingest_status"] == visible["status"]
        assert document.error_message == visible.get("error")
        assert document.status == {"embedding-overage": "failed", "summary-overage": "processing",
                                   "summary-write-failure": "processing", "complete": "completed"}[case]

    if case == "embedding-overage":
        assert calls == ["embedding"]
        usage_event, = usage.list_events(owner)
        assert usage_event["status"] == "overage" and usage.get_summary(owner)["used"] == 2
        assert row["status"] == "error" and row["error"] == visible["error"] == INGEST_QUOTA_ERROR
        assert visible["status"] == "error" and visible["can_query"] is False
        assert visible["capabilities"] is None
        assert not (tmp_path / "index.faiss").exists()
        assert not tree.MEMORY_TREES_PATH.exists()
    elif case.startswith("summary-"):
        assert store.search_index("fixture query", k=1) == ["Synthetic study material"]
        assert calls == ["memory-embed", "upload:memory:lesson_txt:document-summary"]
        usage_event, = usage.list_events(owner)
        assert usage_event["attempt_id"] == calls[-1] and usage_event["status"] == "overage"
        assert usage.get_summary(owner)["used"] == 2
        assert row["status"] == "error" and row["error"] == INGEST_QUOTA_ERROR
        if case == "summary-write-failure":
            # The previous committed source row stays queryable; only the job has
            # the quota explanation when the document database rejects that write.
            assert rejected_writes == [1]
            assert "error" not in visible and visible["substatus"] == "building_memory_tree"
        else:
            assert visible["error"] == INGEST_QUOTA_ERROR
            assert visible["substatus"] == "memory_tree_failed"
        assert visible["status"] == "index_ready" and visible["can_query"] is True
        assert visible["capabilities"]["chunk_query"] is True
        assert visible["capabilities"]["memory_query"] is False
        assert not tree.MEMORY_TREES_PATH.exists()
    else:
        assert store.search_index("fixture query", k=1) == ["Synthetic study material"]
        assert row["status"] == "done" and visible["status"] == "ready" and visible["can_query"] is True
        assert visible["capabilities"]["memory_query"] is True
        assert tree._load_memory_trees()[0]["status"] == "completed"
        assert tree.MEMORY_INDEX_PATH.exists()
        assert usage.get_reservation(reservation["id"])["status"] == "committed"
