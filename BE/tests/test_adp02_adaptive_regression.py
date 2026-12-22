"""ADP-02: real compiled graph, invented scoped documents and offline stubs."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event

import pytest

import app.domains.retrieval.rerank as rerank
import app.graphs.query_graph as query_graph
import shared.config as config
from tests._qg_build import StubChunk, base_env, build, run, user_state

FAST = "Định nghĩa đạo hàm là gì?"
QUALITY = "So sánh BM25 và dense retrieval"
POOL = [StubChunk(f"passage-{i}", stem="paper", cid=i) for i in range(4)]


@pytest.fixture
def adaptive(request, monkeypatch):
    # Reload after pytest restores environment, not while test settings remain.
    request.addfinalizer(config.reload)
    with monkeypatch.context() as m:
        base_env(m, RERANK_ENABLED="1", RERANK_TOP_N="2",
                 RERANK_CANDIDATE_K="10", RAG_EVIDENCE_GATE="0",
                 ADAPTIVE_RETRIEVAL_ENABLED="1", ADAPTIVE_TRACE_PAYLOAD="1")
        m.setattr(rerank, "warmup", lambda: None)
        yield m


def _rank_ok(_query, _texts, **_kw):
    return [(3, 8.0), (2, 7.0)], "applied", "logit"


@pytest.mark.parametrize(
    "failure,status,reason",
    [("error", "failed", "reranker_exception"),
     ("deadline", "fallback", "reranker_error_or_timeout")],
)
def test_quality_failure_keeps_identity_order_and_trace(adaptive, failure, status, reason):
    release = Event()
    entered = Event()
    finished = Event()
    actual_timeout = query_graph.run_with_timeout
    seen = []

    def rank(q, texts, **_kw):
        seen.append((q, tuple(texts)))
        entered.set()
        if failure == "error":
            raise RuntimeError("fixture reranker error")
        try:
            # A late successful rerank would reverse the expected fallback order.
            if not release.wait(10):
                raise AssertionError("fixture failed to release rerank worker")
            return _rank_ok(q, texts)
        finally:
            finished.set()

    def timeout_only_rerank(fn, timeout, **kw):
        if fn.__name__ == "_do_rerank":
            timeout = 0.5
        return actual_timeout(fn, timeout, **kw)

    adaptive.setattr(rerank, "rerank_texts_with_status", rank)
    if failure == "deadline":
        adaptive.setattr(query_graph, "run_with_timeout", timeout_only_rerank)
    g, _ = build(retriever_chunks=POOL)
    try:
        out = run(g, user_state(QUALITY, "alice", "paper", job_id="fault"))
        assert entered.is_set()
        if failure == "deadline":
            assert not finished.is_set(), "graph must return without waiting for the worker"
    finally:
        release.set()
        if failure == "deadline" and entered.is_set():
            assert finished.wait(2)

    assert seen == [(QUALITY, tuple(c.text for c in POOL))]
    assert out["retrieved_chunk_ids"] == [0, 1]
    assert out["retrieved_chunks"] == ["passage-0", "passage-1"]
    assert out["rerank_scores"] == []
    assert out["payload"]["answer"] == "generated answer"
    trace = out["payload"]["retrieval_trace"]
    assert trace["selected_route"] == "QUALITY"
    assert trace["outcome"] == "retrieved" and trace["executed"] is True
    assert trace["rerank_requested"] is True and trace["rerank_applied"] is False
    assert (trace["rerank_status"], trace["fallback_reason"]) == (status, reason)


def test_quality_cache_miss_hit_and_other_principal(adaptive):
    calls = []

    def rank(q, texts, **kw):
        calls.append(q)
        return _rank_ok(q, texts, **kw)

    adaptive.setattr(rerank, "rerank_texts_with_status", rank)
    g, cache = build(retriever_chunks=POOL)
    requests = [("alice", "first"), ("alice", "repeat"), ("bob", "other")]
    traces = [
        run(g, user_state(QUALITY, uid, "paper", job_id=jid), thread_id=jid)
        ["payload"]["retrieval_trace"] for uid, jid in requests
    ]
    assert calls == [QUALITY, QUALITY]
    assert set(cache) == {f"ck::{uid}::{QUALITY}" for uid in ("alice", "bob")}
    assert all("retrieval_trace" not in value["payload"] for value in cache.values())
    assert [t["selected_route"] for t in traces] == ["QUALITY"] * 3
    assert [t["cache_hit"] for t in traces] == [False, True, False]
    assert [t["executed"] for t in traces] == [True, False, True]
    assert [t["rerank_applied"] for t in traces] == [True, False, True]
    assert [t["fallback_reason"] for t in traces] == [None, "answer_cache_hit", None]


def test_overlapping_requests_keep_profile_and_authorized_documents_local(adaptive):
    rendezvous = Barrier(2)
    ids = {"alpha": [10, 11, 12, 13], "beta": [20, 21, 22, 23]}
    seen = []
    ranked = []

    class ScopedRetriever:
        def retrieve(self, question, *, selected_sources, **_kw):
            seen.append((question, tuple(selected_sources)))
            rendezvous.wait(timeout=10)
            return [StubChunk(f"{stem}-{i}", stem=stem, cid=i)
                    for stem in selected_sources for i in ids[stem]]

    def rank(question, texts, **kw):
        ranked.append((question, tuple(texts)))
        return _rank_ok(question, texts, **kw)

    adaptive.setattr(rerank, "rerank_texts_with_status", rank)
    g, cache = build(retriever=ScopedRetriever())
    with ThreadPoolExecutor(2) as workers:
        fast = workers.submit(run, g, user_state(FAST, "alice", "alpha", job_id="fast"), "fast")
        quality = workers.submit(
            run, g, user_state(QUALITY, "bob", "beta", job_id="quality"), "quality",
        )
        f, q = fast.result(timeout=20), quality.result(timeout=20)
    assert sorted(seen) == sorted([(FAST, ("alpha",)), (QUALITY, ("beta",))])
    assert ranked == [(QUALITY, tuple(f"beta-{i}" for i in ids["beta"]))]
    assert f["retrieved_chunk_ids"] == [10, 11]
    assert q["retrieved_chunk_ids"] == [23, 22]
    assert f["retrieved_stems"] == ["alpha", "alpha"]
    assert q["retrieved_stems"] == ["beta", "beta"]
    assert "beta-" not in f["context"] and "alpha-" not in q["context"]
    assert "alpha-" in f["context"] and "beta-" in q["context"]
    assert f["retrieval_trace"]["selected_route"] == "FAST"
    assert f["retrieval_trace"]["rerank_applied"] is False
    assert q["retrieval_trace"]["selected_route"] == "QUALITY"
    assert q["retrieval_trace"]["rerank_applied"] is True
    assert set(cache) == {f"ck::bob::{QUALITY}"}


def test_rollback_rebuild_restores_previously_observed_legacy_behavior(adaptive):
    calls = []

    def rank(question, texts, **kw):
        calls.append(question)
        return _rank_ok(question, texts, **kw)

    adaptive.setattr(rerank, "rerank_texts_with_status", rank)

    def compiled(mode):
        adaptive.setenv("ADAPTIVE_RETRIEVAL_ENABLED", mode)
        config.reload()
        return build(retriever_chunks=POOL)

    def snapshot(mode, jid):
        graph, cache = compiled(mode)
        out = run(graph, user_state(FAST, "alice", "paper", job_id=jid), thread_id=jid)
        return out, cache

    before, before_cache = snapshot("0", "before")
    active, active_cache = snapshot("1", "active")
    after, after_cache = snapshot("0", "after")

    assert calls == [FAST, FAST]
    for out in (before, after):
        assert out["retrieved_chunk_ids"] == [3, 2]
        assert "retrieval_trace" not in out["payload"]
        assert "retrieval_profile" not in out
    assert before["payload"] == after["payload"]
    assert set(before_cache) == set(after_cache) == {f"ck::alice::{FAST}"}
    assert active["retrieved_chunk_ids"] == [0, 1] and not active_cache
    assert active["payload"]["retrieval_trace"]["selected_route"] == "FAST"
