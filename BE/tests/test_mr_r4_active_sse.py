"""Positive SSE status delivery across an active legacy query and its completion."""
import json
from queue import Queue
from threading import Event, current_thread

import pytest

from tests import _qg_build as qb


def test_authorized_legacy_active_sse(client, monkeypatch, tmp_path):
    import app.main as api
    from app.domains.auth.query_scope import check_state_scope
    from app.domains.cache import llm_cache
    from app.domains.jobs import jobs_store, sessions_store

    actor, stem = "synthetic-owner", "fixture_source"
    question = "Tài liệu nói gì về lịch học?"
    answer = "Buổi học bắt đầu lúc 9 giờ."
    qb.base_env(monkeypatch, AUTH_PROTECT_APP_APIS="1", RAG_EVIDENCE_GATE="1",
                SUPERVISOR_ENABLED="0", SINGLE_FLIGHT_ENABLED="0", USE_SQLITE_JOBS="1",
                DATA_DIR=str(tmp_path), JOBS_DB_PATH=str(tmp_path / "jobs.sqlite"),
                SSE_TIMEOUT_SEC="2", SSE_POLL_INTERVAL_SEC="0.02")
    jobs_store.init_db()
    monkeypatch.setattr(api, "_current_user_id", lambda: actor)
    monkeypatch.setattr(api, "_load_source_registry", lambda: {stem: {"owner_id": actor}})
    monkeypatch.setattr(api, "owned_stems", lambda uid: {stem} if uid == actor else set())
    monkeypatch.setattr(api, "_reserve_usage_context", lambda *args, **kwargs: None)
    monkeypatch.setattr(api, "_save_conversation_turns", lambda *args, **kwargs: None)
    monkeypatch.setattr(llm_cache, "_RETRIEVAL_ENABLED", False)
    monkeypatch.setattr(llm_cache, "data_version", lambda scope="public": "synthetic-index#1")

    entered = Event()
    release = Event()
    workers = Queue()
    calls = []
    invoke = api._langgraph_invoke

    def invoke_graph(graph, state, **kwargs):
        workers.put_nowait(current_thread())
        scope, reason = check_state_scope(state, auth_required=True)
        assert reason is None and scope.auth_protected and set(scope.source_stems) == {stem}
        calls.append("graph")
        return invoke(graph, state, **kwargs)

    class Retriever:
        def retrieve(self, query, **kwargs):
            calls.append("retrieve")
            return [qb.StubChunk(answer, stem, 1)]

    def generate(*args, **kwargs):
        calls.append("generate")
        entered.set()
        assert release.wait(timeout=10), "test did not release the generator"
        return f"{answer} (Nguồn: {stem}, đoạn 1)."

    graph, _ = qb.build(data_dir=tmp_path, retriever=Retriever(), summarize=generate,
                        jobs_update=jobs_store.update_job)
    monkeypatch.setattr(api, "QUERY_GRAPH", graph)
    monkeypatch.setattr(api, "_langgraph_invoke", invoke_graph)

    def next_status(frames):
        raw = next(frames).decode()
        assert raw.startswith("data: ") and raw.endswith("\n\n")
        event = json.loads(raw.removeprefix("data: "))
        assert event["type"] == "status" and event["job_id"] == job_id
        return event

    post = client.post("/query", json={"q": question, "sources": [stem], "use_memory_tree": False})
    assert post.status_code == 202, post.get_json()
    job_id = post.get_json()["job_id"]
    session = post.get_json()["session_id"]
    worker = workers.get(timeout=10)
    try:
        assert entered.wait(timeout=10), "generator never reached its checkpoint"
        row = jobs_store.get_job(job_id)
        assert row["user_id"] == actor and row["status"] == "running"
        with client.get(f"/query-stream/{job_id}", buffered=False) as response:
            assert response.status_code == 200 and response.mimetype == "text/event-stream"
            frames = iter(response.response)
            active = next_status(frames)
            assert active["status"] == "running" and active["result"] is None
            assert 0 < active["progress"] < 100
            assert active["current_node"] == row["current_node"]
            assert worker.is_alive()
            release.set()
            worker.join(timeout=10)
            assert not worker.is_alive()
            done = next_status(frames)
            assert done["status"] == "done" and done["error"] is None
            assert done["result"]["status"] == 200
            delivered = done["result"]["payload"]["answer"]
            assert answer in delivered
            with pytest.raises(StopIteration):
                next(frames)
    finally:
        release.set()
        worker.join(timeout=10)
        assert not worker.is_alive()
    assert calls == ["graph", "retrieve", "generate"]
    assert sessions_store.get_history(session, user_id=actor) == [
        {"role": "user", "content": question}, {"role": "assistant", "content": delivered},
    ]
