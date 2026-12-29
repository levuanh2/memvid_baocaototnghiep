"""Positive legacy cache-follower poll parity with a post-delivery test observer."""
from queue import Queue
from threading import current_thread
from types import SimpleNamespace
from unittest.mock import Mock

from tests import _qg_build as qb


def test_authorized_cache_follower_poll_parity(client, monkeypatch, tmp_path):
    import app.main as api
    from app.domains.jobs import sessions_store
    from app.domains.usage import list_events
    from app.graphs import local_trace

    owner, stem, session = "fern-reader", "fern-notes", "fern-session"
    question, answer = "What color is the fern?", "The fern is green."
    cached = {"status": 200, "payload": {"answer": answer, "chunks": [{"chunk_id": "fern-1"}]}}
    qb.base_env(monkeypatch, AUTH_PROTECT_APP_APIS="1", RAG_EVIDENCE_GATE="0",
                SINGLE_FLIGHT_ENABLED="1", SINGLE_FLIGHT_POLL_INTERVAL_SECONDS="0.05")
    monkeypatch.setenv("USAGE_DB_PATH", str(tmp_path / "usage.sqlite"))
    monkeypatch.setattr(api, "_current_user_id", lambda: owner)
    monkeypatch.setattr(api, "_load_source_registry", lambda: {stem: {"owner_id": owner}})
    monkeypatch.setattr(api, "owned_stems", lambda uid: {stem} if uid == owner else set())
    monkeypatch.setattr(sessions_store, "get_history", lambda *args, **kwargs: [])
    history = []
    monkeypatch.setattr(sessions_store, "append_messages",
                        lambda sid, msgs, *, user_id: history.append((sid, user_id, msgs)))
    monkeypatch.setattr(api, "_save_conversation_turns", lambda *args, **kwargs: None)

    # Model a leader holding the lock and publishing after the follower's first miss.
    lock = Mock()
    lock.set.return_value = False
    monkeypatch.setattr(api, "_redis_client", SimpleNamespace(get_redis=lambda: lock))
    key = api._make_query_cache_key(question, [stem], False, cache_scope=owner)
    reads = Mock(side_effect=[None, cached, None, cached])
    monkeypatch.setattr(api, "_get_cached_query", reads)

    retriever, generator = Mock(), Mock()
    graph, _ = qb.build(data_dir=tmp_path, retriever=retriever, summarize=generator)
    monkeypatch.setattr(api, "QUERY_GRAPH", graph)
    invoke = Mock(wraps=api._langgraph_invoke)
    monkeypatch.setattr(api, "_langgraph_invoke", invoke)
    trace = Mock(wraps=local_trace.record_pre_graph)
    monkeypatch.setattr(local_trace, "record_pre_graph", trace)
    finalizer = api._finalize_from_cache
    workers = Queue()

    def finalize(*args, **kwargs):
        workers.put((current_thread(), kwargs["authorized_scope"]))
        return finalizer(*args, **kwargs)

    monkeypatch.setattr(api, "_finalize_from_cache", finalize)
    observe = Mock()

    def deliver(observer=None):
        post = client.post("/query", json={"q": question, "sources": [stem], "session_id": session,
                                           "use_memory_tree": False})
        assert post.status_code == 202
        jid = post.get_json()["job_id"]
        worker, scope = workers.get(timeout=10)
        worker.join(timeout=10)
        assert not worker.is_alive()
        poll = client.get(f"/query-status/{jid}")
        body = poll.get_json()
        assert poll.status_code == 200 and body["status"] == "done"
        assert body["result"] == cached
        assert scope["user_id"] == owner and scope["auth_protected"] is True
        assert tuple(scope["source_stems"]) == (stem,)
        trace.assert_called_with(jid, "single_flight_cache")
        assert body["usage"]["cache_hit"] and body["usage"]["total_tokens"] == 0
        delivered = poll.get_data()
        if observer is not None:
            observer("A", trace.call_args.args[1], len(scope["source_stems"]))
        return delivered, jid

    baseline, first = deliver()
    candidate, second = deliver(observe)
    assert baseline == candidate
    observe.assert_called_once_with("A", "single_flight_cache", 1)
    assert first != second and trace.call_count == lock.set.call_count == 2
    assert [call.args for call in reads.call_args_list] == [(key,)] * 4
    assert history == [(session, owner, [{"role": "user", "content": question},
                                         {"role": "assistant", "content": answer}])] * 2
    events = list_events(owner)
    assert len(events) == 2 and {event["job_id"] for event in events} == {first, second}
    for event in events:
        assert (event["attempt_id"], event["status"], event["usage_source"], event["total_tokens"]) == (
            "cache-hit:single-flight", "cache_hit", "system", 0)
    invoke.assert_not_called()
    retriever.retrieve.assert_not_called()
    generator.assert_not_called()
