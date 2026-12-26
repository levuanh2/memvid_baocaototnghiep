"""Same-owner post-delivery parity for a legacy, in-graph exact L1 hit."""
from collections import OrderedDict
from queue import Queue
from threading import current_thread
from time import time
from unittest.mock import Mock

from tests import _qg_build as qb


def test_authorized_exact_l1_poll_parity(client, monkeypatch, tmp_path):
    import app.main as api
    from app.domains.cache import llm_cache
    from app.domains.jobs import sessions_store
    from app.domains.usage import list_events

    owner, stem, session = "lantern-reader", "lantern-notes", "lantern-session"
    question, answer = "What color is the lantern?", "The lantern is amber."
    entry = {"status": 200, "payload": {"answer": answer, "chunks": [{"chunk_id": "lamp-1"}]}}
    qb.base_env(monkeypatch, AUTH_PROTECT_APP_APIS="1", RAG_EVIDENCE_GATE="0",
                SINGLE_FLIGHT_ENABLED="0", SUPERVISOR_ENABLED="0")
    monkeypatch.setenv("USAGE_DB_PATH", str(tmp_path / "usage.sqlite"))
    monkeypatch.setenv("REDIS_URL", "")
    monkeypatch.setattr(api, "_current_user_id", lambda: owner)
    monkeypatch.setattr(api, "_load_source_registry", lambda: {stem: {"owner_id": owner}})
    monkeypatch.setattr(api, "owned_stems", lambda uid: {stem} if uid == owner else set())
    monkeypatch.setattr(sessions_store, "get_history", lambda *args, **kwargs: [])
    history = []
    monkeypatch.setattr(sessions_store, "append_messages",
                        lambda sid, msgs, *, user_id: history.append((sid, user_id, msgs)))
    monkeypatch.setattr(api, "_save_conversation_turns", lambda *args, **kwargs: None)

    key = api._make_query_cache_key(question, [stem], False, cache_scope=owner)
    monkeypatch.setattr(api, "_query_cache", OrderedDict([(key, {"ts": time(), "value": entry})]))
    semantic, judge, retriever, generator = Mock(), Mock(), Mock(), Mock()
    monkeypatch.setattr(llm_cache, "semantic_lookup", semantic)
    monkeypatch.setattr(llm_cache, "judge_reuse", judge)
    graph, _ = qb.build(data_dir=tmp_path, retriever=retriever, summarize=generator,
                        make_cache_key=api._make_query_cache_key, get_cached=api._get_cached_query)
    monkeypatch.setattr(api, "QUERY_GRAPH", graph)
    workers = Queue()
    paths = []
    invoke = api._langgraph_invoke

    def invoke_graph(compiled, state, **kwargs):
        workers.put(current_thread())
        assert state["authorized_scope"]["user_id"] == owner
        assert tuple(state["authorized_scope"]["source_stems"]) == (stem,)
        out = invoke(compiled, state, **kwargs)
        paths.append((state["job_id"], out["runtime_path"], out["cache_key"], out["usage_cache_hit"]))
        return out

    monkeypatch.setattr(api, "_langgraph_invoke", invoke_graph)
    jobs = []
    observer = Mock()

    def deliver(observe=None):
        post = client.post("/query", json={"q": question, "sources": [stem], "session_id": session,
                                           "use_memory_tree": False})
        assert post.status_code == 202
        jid = post.get_json()["job_id"]
        jobs.append(jid)
        worker = workers.get(timeout=10)
        worker.join(timeout=10)
        assert not worker.is_alive()
        poll = client.get(f"/query-status/{jid}")
        delivered = poll.get_data()
        body = poll.get_json()
        assert poll.status_code == 200 and body["status"] == "done"
        assert body["result"] == entry
        assert body["usage"]["cache_hit"] and body["usage"]["total_tokens"] == 0
        assert paths == [(job, "cache", key, True) for job in jobs]
        events = list_events(owner)
        assert len(events) == len(jobs) and {event["job_id"] for event in events} == set(jobs)
        for event in events:
            assert (event["attempt_id"], event["usage_source"], event["status"], event["total_tokens"]) == (
                "cache-hit:query-graph", "system", "cache_hit", 0)
        semantic.assert_not_called()
        judge.assert_not_called()
        retriever.retrieve.assert_not_called()
        generator.assert_not_called()
        if observe is not None:
            observe("A", "exact_l1", paths[-1][1])
        return delivered

    baseline = deliver()
    assert deliver(observer) == baseline
    observer.assert_called_once_with("A", "exact_l1", "cache")
    assert history == [(session, owner, [{"role": "user", "content": question},
                                         {"role": "assistant", "content": answer}])] * 2
