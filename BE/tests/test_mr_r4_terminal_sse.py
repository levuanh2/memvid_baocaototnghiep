"""Positive legacy terminal SSE parity. The test waits for completion before GET."""
import json
from queue import Queue
from threading import current_thread

import pytest

from tests import _qg_build as qb


@pytest.mark.parametrize("drop", [False, True], ids=["observe", "drop"])
def test_authorized_legacy_terminal_sse(client, monkeypatch, tmp_path, drop):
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
        return f"{answer} (Nguồn: {stem}, đoạn 1)."

    graph, _ = qb.build(data_dir=tmp_path, retriever=Retriever(), summarize=generate)
    monkeypatch.setattr(api, "QUERY_GRAPH", graph)
    monkeypatch.setattr(api, "_langgraph_invoke", invoke_graph)

    def observe(result):
        assert calls[-1] == "terminal_consumed"
        assert answer in result["payload"]["answer"]
        calls.append("observer")
        if drop:
            raise BufferError("synthetic observer drop")

    def request(observed):
        start = len(calls)
        post = client.post("/query", json={"q": question, "sources": [stem], "use_memory_tree": False})
        assert post.status_code == 202, post.get_json()
        job_id, session = (post.get_json()[key] for key in ("job_id", "session_id"))
        worker = workers.get(timeout=10)
        worker.join(timeout=10)
        assert not worker.is_alive()
        stored = jobs_store.get_job(job_id)
        assert stored["status"] == "done" and stored["user_id"] == actor
        with client.get(f"/query-stream/{job_id}", buffered=False) as response:
            assert response.status_code == 200 and response.mimetype == "text/event-stream"
            frames = response.get_data(as_text=True).strip().split("\n\n")
            events = []
            for frame in frames:
                assert frame.startswith("data: ")
                event = json.loads(frame.removeprefix("data: "))
                assert event["job_id"] == job_id
                events.append(event)
        terminal, = events
        assert terminal["type"] == "status" and terminal["status"] == "done"
        result = terminal["result"]
        assert result["status"] == 200 and answer in result["payload"]["answer"]
        calls.append("terminal_consumed")
        assert calls[start:] == ["graph", "retrieve", "generate", "terminal_consumed"]
        if observed:
            if drop:
                with pytest.raises(BufferError, match="synthetic observer drop"):
                    observe(result)
            else:
                observe(result)
        history = sessions_store.get_history(session, user_id=actor)
        assert history == [{"role": "user", "content": question},
                           {"role": "assistant", "content": result["payload"]["answer"]}]
        return job_id, session, result, history

    baseline = request(False)
    candidate = request(True)
    assert candidate[0] != baseline[0] and candidate[1] != baseline[1]
    assert candidate[2:] == baseline[2:]
    assert calls == ["graph", "retrieve", "generate", "terminal_consumed"] * 2 + ["observer"]
