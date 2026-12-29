"""R4-SERVE-S01: authorized legacy poll parity with a test-owned observer.

No observer runs in the application's request path. The test invokes one only
after reading the complete legacy response. This does not test a runtime router,
streaming, concurrent collection, provider I/O, or application release policy.
"""
from __future__ import annotations

from queue import Queue
from threading import current_thread

import pytest

from tests import _qg_build as qb


@pytest.mark.parametrize("observer_fails", [False, True], ids=["observe", "drop"])
def test_authorized_legacy_poll_precedes_optional_observation(client, monkeypatch, tmp_path, observer_fails):
    import app.main as api
    from app.domains.auth.query_scope import check_state_scope
    from app.domains.cache import llm_cache
    from app.domains.jobs import sessions_store

    qb.base_env(
        monkeypatch, AUTH_PROTECT_APP_APIS="1", RAG_EVIDENCE_GATE="1",
        SUPERVISOR_ENABLED="0", SINGLE_FLIGHT_ENABLED="0",
    )
    actor, stem = "synthetic-owner", "fixture_source"
    question = "Tài liệu nói gì về lịch học?"
    answer = "Buổi học bắt đầu lúc 9 giờ."
    monkeypatch.setattr(api, "_current_user_id", lambda: actor)
    monkeypatch.setattr(api, "_load_source_registry", lambda: {stem: {"owner_id": actor}})
    monkeypatch.setattr(api, "owned_stems", lambda user: {stem} if user == actor else set())
    # Keep the authorization and polling code real; isolate identities, access
    # store, checkpoint files and provider dependencies. Metering uses temporary SQLite.
    monkeypatch.setenv("USAGE_DB_PATH", str(tmp_path / "usage.sqlite"))
    monkeypatch.setattr(sessions_store, "get_history", lambda *args, **kwargs: [])
    monkeypatch.setattr(api, "_save_conversation_turns", lambda *args, **kwargs: None)
    monkeypatch.setattr(llm_cache, "_RETRIEVAL_ENABLED", False)
    monkeypatch.setattr(llm_cache, "data_version", lambda scope="public": "synthetic-index#1")
    calls, history, scope_counts = [], [], []
    workers = Queue()
    monkeypatch.setattr(
        sessions_store, "append_messages",
        lambda _session, messages, *, user_id: history.append((user_id, messages)),
    )
    invoke = api._langgraph_invoke

    def invoke_graph(graph, state, **kwargs):
        workers.put_nowait(current_thread())
        calls.append("graph")
        scope, reason = check_state_scope(state, auth_required=True)
        if reason is None and scope is not None and scope.auth_protected:
            scope_counts.append(len(scope.source_stems))
        return invoke(graph, state, **kwargs)

    monkeypatch.setattr(api, "_langgraph_invoke", invoke_graph)

    class Retriever:
        def retrieve(self, _query, **kwargs):
            calls.append("retrieve")
            return [qb.StubChunk(answer, stem, 1)]

    def generate(*args, **kwargs):
        calls.append("generate")
        return f"{answer} (Nguồn: {stem}, đoạn 1)."

    graph, _ = qb.build(data_dir=tmp_path, retriever=Retriever(), summarize=generate)
    monkeypatch.setattr(api, "QUERY_GRAPH", graph)
    def request():
        post = client.post("/query", json={"q": question, "sources": [stem], "use_memory_tree": False})
        assert post.status_code == 202, post.get_json()
        # Synchronize with the actual invoking worker instead of guessing how
        # long the graph/finalizer takes or replacing its terminal state.
        worker = workers.get(timeout=10)
        worker.join(timeout=10)
        assert not worker.is_alive()
        response = client.get(f"/query-status/{post.get_json()['job_id']}")
        assert response.status_code == 200
        terminal = response.get_json()
        assert terminal["status"] == "done"
        assert terminal["result"]["status"] == 200
        payload = terminal["result"]["payload"]
        assert answer in payload["answer"]
        assert payload["evidence_status"] == "VERIFIED_PROVENANCE"
        assert payload["answer_render_mode"] == "checked_plaintext_v2"
        assert payload["answer_citations"] == [{"stem": stem, "chunk_id": "1"}]
        assert terminal["usage"]["status"] == "committed"
        calls.append("poll_consumed")
        return response.get_data()

    baseline = request()
    assert calls == ["graph", "retrieve", "generate", "poll_consumed"]
    candidate = request()

    def observe(source_count):
        assert calls[-1] == "poll_consumed"
        calls.append("observer")
        assert source_count == 1
        if observer_fails:
            raise BufferError("synthetic observer drop")
        return ("B", "A")  # invented prediction; no dispatch

    try:
        observation = observe(scope_counts[-1])
    except BufferError:
        observation = None
    assert observation == (None if observer_fails else ("B", "A"))
    assert baseline == candidate
    assert scope_counts == [1, 1]
    assert calls == ["graph", "retrieve", "generate", "poll_consumed"] * 2 + ["observer"]
    assert len(history) == 2
    assert history[0] == history[1]
    assert history[0][0] == actor
