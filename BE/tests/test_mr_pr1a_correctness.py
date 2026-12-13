"""Round 2 PR-1a — correctness, cache and cost regressions.

Each test names the Round 1 finding it locks (docs/research/modular-rag/):
POST-01 evidence alignment after rerank, POST-07 rerank status/score scale, GEN-05 empty
retrieval cached, GEN-06/RET-04 stale cache, SEC-06 conversation history fail-open,
SEC-08 delete without invalidation, IDX-07 per-query embedding probe.
"""

from __future__ import annotations

import json
import time

import pytest

import app.domains.retrieval.rerank as rk
from tests._qg_build import StubChunk, base_env, build, init_state, run


# ---------------------------------------------------------------------------
# POST-01 — one permutation for every parallel list
# ---------------------------------------------------------------------------

def _two_doc_chunks():
    # Two documents, three chunks each; ids are unique and say which doc they belong to.
    return [
        StubChunk("A0 text about alpha", stem="doc_alpha", cid=100),
        StubChunk("A1 text about alpha", stem="doc_alpha", cid=101),
        StubChunk("A2 text about alpha", stem="doc_alpha", cid=102),
        StubChunk("B0 text about beta", stem="doc_beta", cid=200),
        StubChunk("B1 text about beta", stem="doc_beta", cid=201),
        StubChunk("B2 text about beta", stem="doc_beta", cid=202),
    ]


def _status(ranked, status="applied", kind="logit"):
    return lambda *a, **k: (ranked, status, kind)


class _FixedOrderReranker:
    """Engine giả trả một thứ hạng cố định — đi qua đúng đường production
    (`get_reranker()` → `rerank_texts*`), nên test này chạy được cả trên code cũ."""

    def __init__(self, ranked):
        self._ranked = ranked

    def rerank(self, query, texts, *, top_n=None):
        return list(self._ranked)


def _assert_aligned(out, chunks_by_text):
    for text, cid, stem in zip(out["retrieved_chunks"], out["retrieved_chunk_ids"], out["retrieved_stems"]):
        src = chunks_by_text[str(text)]
        assert cid == src.chunk_id, (text, cid)
        assert stem == src.video_stem, (text, stem)


@pytest.mark.parametrize("ranked", [
    # reverse + cut to top_n=3, crossing documents
    [(5, 9.0), (0, 8.0), (4, 7.0)],
    # fewer results than top_n
    [(3, 2.0)],
    # duplicates and out-of-range indices from a buggy provider
    [(4, 3.0), (4, 2.5), (99, 2.0), (1, 1.0)],
])
def test_post01_rerank_permutes_ids_stems_and_scores_together(monkeypatch, ranked):
    base_env(monkeypatch, RERANK_ENABLED="1", RERANK_TOP_N="3", INCLUDE_CHUNK_SOURCE_TAGS="0")
    chunks = _two_doc_chunks()
    monkeypatch.setattr(rk, "get_reranker", lambda: _FixedOrderReranker(ranked))
    monkeypatch.setattr(rk, "warmup", lambda *a, **k: None)
    g, _ = build(retriever_chunks=chunks)
    out = run(g, init_state("q"))

    by_text = {c.text: c for c in chunks}
    n = len(out["retrieved_chunks"])
    assert n == len(out["retrieved_chunk_ids"]) == len(out["retrieved_stems"]) == len(out["rerank_scores"])
    _assert_aligned(out, by_text)
    # sources = stems in order of first appearance
    seen = []
    for s in out["retrieved_stems"]:
        if s not in seen:
            seen.append(s)
    assert out["retrieved_sources"] == seen


def test_post01_final_evidence_payload_names_the_right_document(monkeypatch, client):
    """The FE reads payload.chunks[i].stem. With source tags off (production), the stem
    comes from retrieved_stems[i]; before the fix it was the pre-rerank stem."""
    import app.main as main

    base_env(monkeypatch, RERANK_ENABLED="1", RERANK_TOP_N="2", INCLUDE_CHUNK_SOURCE_TAGS="0")
    chunks = _two_doc_chunks()
    monkeypatch.setattr(rk, "get_reranker", lambda: _FixedOrderReranker([(4, 9.0), (1, 8.0)]))
    monkeypatch.setattr(rk, "warmup", lambda *a, **k: None)
    g, _ = build(retriever_chunks=chunks)
    out = run(g, init_state("q"))

    payload = {"answer": "x"}
    main._attach_evidence(payload, out)
    got = [(e["stem"], e["chunk_id"], e["snippet"][:2]) for e in payload["chunks"]]
    assert got == [("doc_beta", "201", "B1"), ("doc_alpha", "101", "A1")]


def test_nli_drop_maps_text_positions_back_to_chunk_positions(monkeypatch):
    """VerifyContext skips empty chunks when building `texts`; dropping text k must drop
    the matching chunk, not chunk k."""
    import app.domains.retrieval.nli as nli_mod

    base_env(monkeypatch, NLI_ENABLED="1", INCLUDE_CHUNK_SOURCE_TAGS="0")
    chunks = [
        StubChunk("", stem="doc_alpha", cid=1),          # empty: not in `texts`
        StubChunk("keep me", stem="doc_alpha", cid=2),
        StubChunk("drop me", stem="doc_beta", cid=3),
    ]
    monkeypatch.setattr(nli_mod, "warmup", lambda *a, **k: None)
    monkeypatch.setattr(nli_mod, "detect_conflicts", lambda texts, **k: [(0, 1, 0.99)])
    monkeypatch.setattr(nli_mod, "resolve_conflicts", lambda n, conflicts: [0])  # keep text 0
    g, _ = build(retriever_chunks=chunks)
    out = run(g, init_state("q"))
    assert out["retrieved_chunk_ids"] == [2]
    assert out["retrieved_stems"] == ["doc_alpha"]


# ---------------------------------------------------------------------------
# POST-07 — rerank status vocabulary and score scale
# ---------------------------------------------------------------------------

class _BoomReranker:
    def rerank(self, query, texts, *, top_n=None):
        raise RuntimeError("provider down")


class _FakeFpt(rk.FptReranker):
    def __init__(self):
        pass

    def rerank(self, query, texts, *, top_n=None):
        return [(1, 0.9381), (0, 0.0)][: top_n or 2]


def test_rerank_provider_error_is_fallback_not_applied(monkeypatch):
    monkeypatch.setattr(rk, "get_reranker", lambda: _BoomReranker())
    ranked, status, _kind = rk.rerank_texts_with_status("q", ["a", "b", "c"], top_n=2)
    assert status == rk.RERANK_FALLBACK
    assert ranked == [(0, 0.0), (1, 0.0)]


def test_rerank_identity_is_skipped(monkeypatch):
    monkeypatch.setattr(rk, "get_reranker", lambda: rk._IDENTITY)
    _ranked, status, _kind = rk.rerank_texts_with_status("q", ["a", "b"], top_n=2)
    assert status == rk.RERANK_SKIPPED


def test_fpt_probability_scores_are_not_sigmoided(monkeypatch):
    monkeypatch.setattr(rk, "get_reranker", lambda: _FakeFpt())
    ranked, status, kind = rk.rerank_texts_with_status("q", ["a", "b"], top_n=2)
    assert status == rk.RERANK_APPLIED and kind == rk.SCORE_PROBABILITY
    assert rk.to_unit_interval(0.0, kind) == 0.0          # sigmoid would say 0.5 ("correct")
    assert rk.to_unit_interval(0.9381, kind) == pytest.approx(0.9381)
    assert rk.to_unit_interval(7, rk.SCORE_SCALE_0_10) == pytest.approx(0.7)
    assert rk.to_unit_interval(0.0, rk.SCORE_LOGIT) == pytest.approx(0.5)


def test_graph_fallback_puts_no_scores_into_state(monkeypatch):
    base_env(monkeypatch, RERANK_ENABLED="1", RERANK_TOP_N="2")
    monkeypatch.setattr(rk, "get_reranker", lambda: _BoomReranker())
    monkeypatch.setattr(rk, "warmup", lambda *a, **k: None)
    g, _ = build(retriever_chunks=_two_doc_chunks())
    out = run(g, init_state("q"))
    assert out["rerank_status"] == rk.RERANK_FALLBACK
    assert out["rerank_scores"] == []
    assert out["retrieved_chunk_ids"] == [100, 101]


def test_graph_node_exception_is_failed(monkeypatch):
    base_env(monkeypatch, RERANK_ENABLED="1", RERANK_TOP_N="2")

    def _boom(*a, **k):
        raise RuntimeError("unexpected")

    monkeypatch.setattr(rk, "rerank_texts_with_status", _boom)
    g, _ = build(retriever_chunks=_two_doc_chunks())
    out = run(g, init_state("q"))
    assert out["rerank_status"] == rk.RERANK_FAILED
    assert out["rerank_scores"] == []
    assert out["retrieved_stems"] == ["doc_alpha", "doc_alpha"]


# ---------------------------------------------------------------------------
# GEN-05 — no cache for answers without evidence
# ---------------------------------------------------------------------------

def test_empty_retrieval_answer_is_not_cached(monkeypatch):
    base_env(monkeypatch)
    g, cache = build(retriever_chunks=[])
    out = run(g, init_state("q"))
    assert "Không tìm thấy" in out["payload"]["answer"]
    assert cache == {}


def test_answer_with_evidence_is_still_cached(monkeypatch):
    base_env(monkeypatch)
    g, cache = build(retriever_chunks=_two_doc_chunks())
    run(g, init_state("q"))
    assert len(cache) == 1
    (entry,) = cache.values()
    assert entry["evaluation_provenance"]["chunk_ids"]


def test_memory_answer_without_evidence_is_not_cached(monkeypatch):
    base_env(monkeypatch)
    g, cache = build(query_with_memory_tree=lambda *a, **k: {"answer": "tree says", "evidence_chunk_ids": []})
    run(g, init_state("q", use_memory_tree=True))
    assert cache == {}


# ---------------------------------------------------------------------------
# GEN-06 / RET-04 / SEC-08 — cache versioning and invalidation (L1 in app.main)
# ---------------------------------------------------------------------------

@pytest.fixture()
def be(client, tmp_path, monkeypatch):
    import app.main as main
    from app.domains.cache import llm_cache

    idx = tmp_path / "index"
    mem = tmp_path / "memory"
    idx.mkdir()
    mem.mkdir()
    (idx / "index.json").write_text("{}", encoding="utf-8")
    (mem / "memory_index.json").write_text("{}", encoding="utf-8")
    monkeypatch.setenv("INDEX_DIR", str(idx))
    monkeypatch.setenv("MEMORY_DIR", str(mem))
    monkeypatch.setattr(llm_cache, "semantic_lookup", lambda *a, **k: None)
    monkeypatch.setattr(llm_cache, "semantic_store", lambda *a, **k: None)
    # L1-only tests: pin Redis off. With REDIS_URL set, an earlier test's Redis error
    # leaves the unavailable window open, and the epoch is then None (no caching at all).
    from app.clients import redis_client
    monkeypatch.setenv("REDIS_URL", "")
    redis_client.reset_for_tests(None)
    main._query_cache.clear()
    yield main, idx, mem
    main._query_cache.clear()
    redis_client.reset_for_tests(None)


def _val(ans="cached answer"):
    return {"payload": {"answer": ans}, "status": 200, "evaluation_provenance": {"chunk_ids": [1]}}


def _bump(path):
    st = path.stat()
    path.write_text(path.read_text(encoding="utf-8") + " ", encoding="utf-8")
    import os
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 10_000_000))


def test_cache_key_carries_both_index_versions(be):
    main, idx, mem = be
    k1 = json.loads(main._make_query_cache_key("q", ["s"], True))
    assert "index_version" in k1 and "gen" in k1
    _bump(mem / "memory_index.json")
    k2 = json.loads(main._make_query_cache_key("q", ["s"], True))
    assert k1["index_version"] != k2["index_version"], "Memory Tree rebuild must change the key"


def test_reindex_mid_query_blocks_the_late_write(be):
    main, idx, _mem = be
    key = main._make_query_cache_key("q", ["s"], True)      # query starts
    _bump(idx / "index.json")                                 # reindex while it runs
    main._set_cached_query(key, _val())                       # query finishes
    assert key not in main._query_cache
    assert main._get_cached_query(main._make_query_cache_key("q", ["s"], True)) is None


def test_invalidate_drops_entries_and_blocks_in_flight_writes(be):
    main, _idx, _mem = be
    done = main._make_query_cache_key("done", ["s"], True)
    main._set_cached_query(done, _val())
    assert main._get_cached_query(done)
    in_flight = main._make_query_cache_key("running", ["s"], True)

    main.invalidate_query_caches("test")

    assert main._get_cached_query(done) is None
    main._set_cached_query(in_flight, _val())                 # finishes after the delete
    assert in_flight not in main._query_cache
    fresh = main._make_query_cache_key("running", ["s"], True)
    assert fresh != in_flight


def test_delete_routes_call_invalidation():
    """Every route that removes source data must forget cached answers (SEC-08)."""
    import inspect

    import app.main as main
    for fn, reason in [
        (main.delete_source_v2, "delete_source_v2"),
        (main.delete_source, "delete_source"),
        (main.api_documents_delete, "document_soft_delete"),
        (main.api_documents_bulk, "document_bulk_soft_delete"),
        (main.delete_source_v2, "delete_source_v2_failed"),
        (main.delete_source_v2, "delete_source_v2_rollback_done"),
    ]:
        assert f'invalidate_query_caches("{reason}")' in inspect.getsource(fn), fn.__name__


# ---------------------------------------------------------------------------
# SEC-06 — conversation context builder failure must not reuse unscoped history
# ---------------------------------------------------------------------------

class _RecordingGraph:
    def __init__(self):
        self.states = []

    def invoke(self, state, config=None, **_kwargs):
        self.states.append(state)
        return {"payload": {"answer": "ok"}, "status_code": 200}


def _wait_done(client, job_id):
    for _ in range(100):
        data = client.get(f"/query-status/{job_id}").get_json()
        if data.get("status") in ("done", "error"):
            return data
        time.sleep(0.05)
    raise AssertionError("query job did not finish")


def test_builder_failure_fails_closed(client, monkeypatch, tmp_path):
    import shared.config as config

    import app.main as main
    from app.domains.conversation import context_builder
    from app.domains.jobs import sessions_store

    monkeypatch.setenv("CONVERSATIONS_DB_PATH", str(tmp_path / "conv.sqlite"))
    monkeypatch.setenv("CONVERSATION_CONTEXT_ENABLED", "1")
    config.reload()
    try:
        # Legacy session history from ANOTHER document in the same session.
        sessions_store.append_messages("S-fail", [
            {"role": "user", "content": "Tài liệu B nói gì về lương?"},
            {"role": "assistant", "content": "B: 42 triệu."},
        ])

        def _boom(*a, **k):
            raise RuntimeError("builder down")

        monkeypatch.setattr(context_builder, "build_recent_conversation_context", _boom)
        rec = _RecordingGraph()
        monkeypatch.setattr(main, "QUERY_GRAPH", rec)

        r = client.post("/query", json={"q": "nó là gì", "sources": [], "use_memory_tree": False,
                                        "session_id": "S-fail"})
        assert r.status_code == 202
        _wait_done(client, r.get_json()["job_id"])
        assert rec.states, "graph was not invoked"
        assert rec.states[-1].get("conversation_history") == []
    finally:
        monkeypatch.setenv("CONVERSATION_CONTEXT_ENABLED", "0")
        config.reload()


# ---------------------------------------------------------------------------
# IDX-07 — no embedding call per Memory Tree query; identity, not dimension
# ---------------------------------------------------------------------------

@pytest.fixture()
def mem_index(tmp_path, monkeypatch):
    import faiss
    import numpy as np

    import app.domains.memory.tree as tree

    monkeypatch.delenv("SKIP_MODEL_LOAD", raising=False)
    monkeypatch.setattr(tree, "MEMORY_INDEX_PATH", tmp_path / "memory_index.faiss")
    monkeypatch.setattr(tree, "MEMORY_INDEX_META_PATH", tmp_path / "memory_index.json")
    tree._MEM_INDEX_CACHE.update({"sig": None, "value": (None, None)})
    calls = {"encode": 0}

    class _Model:
        def encode(self, *a, **k):
            calls["encode"] += 1
            return np.zeros((1, 8), dtype="float32")

    monkeypatch.setattr(tree, "_require_mem_model", lambda: _Model())
    index = faiss.IndexFlatL2(8)
    index.add(np.zeros((2, 8), dtype="float32"))
    faiss.write_index(index, str(tree.MEMORY_INDEX_PATH))

    def write_meta(**extra):
        meta = {"dim": 8, "nodes": [], "embedding_model_name": tree._get_current_model_name()}
        meta.update(extra)
        tree.MEMORY_INDEX_META_PATH.write_text(json.dumps(meta), encoding="utf-8")
        tree._MEM_INDEX_CACHE.update({"sig": None, "value": (None, None)})

    return tree, calls, write_meta


def test_loading_memory_index_never_calls_the_embedding_model(mem_index):
    tree, calls, write_meta = mem_index
    write_meta()
    for _ in range(5):
        idx, _meta = tree._load_memory_index()
        assert idx is not None
    assert calls["encode"] == 0


def test_same_dimension_different_model_is_rejected(mem_index, monkeypatch):
    """bge-m3 and FPT Vietnamese_Embedding are both 1024-d: dimension alone must not pass."""
    tree, _calls, write_meta = mem_index
    monkeypatch.setattr(tree, "_current_embedding_identity", lambda: {
        "embedding_provider": "local", "embedding_model_name": "BAAI/bge-m3",
        "embedding_strategy": "encode"})
    write_meta(embedding_identity={
        "embedding_provider": "fpt", "embedding_model_name": "Vietnamese_Embedding",
        "embedding_strategy": "api_pooled"})
    assert tree._load_memory_index() == (None, None)
    assert tree.MEMORY_INDEX_IDENTITY_STATUS == "mismatch"


def test_matching_identity_is_verified(mem_index, monkeypatch):
    tree, _calls, write_meta = mem_index
    ident = {"embedding_provider": "fpt", "embedding_model_name": "Vietnamese_Embedding",
             "embedding_strategy": "api_pooled"}
    monkeypatch.setattr(tree, "_current_embedding_identity", lambda: dict(ident))
    write_meta(embedding_identity=ident)
    idx, _ = tree._load_memory_index()
    assert idx is not None
    assert tree.MEMORY_INDEX_IDENTITY_STATUS == "verified"


def test_legacy_label_only_meta_keeps_working_as_unknown(mem_index, monkeypatch):
    """Production's memory index has only the (wrong) MiniLM label. It must keep loading
    exactly as before — no relabel, no rebuild, Memory Tree not silently disabled."""
    tree, calls, write_meta = mem_index
    monkeypatch.setattr(tree, "_current_embedding_identity", lambda: {
        "embedding_provider": "fpt", "embedding_model_name": "Vietnamese_Embedding",
        "embedding_strategy": "api_pooled"})
    write_meta()  # no embedding_identity, label == current label
    idx, _ = tree._load_memory_index()
    assert idx is not None
    assert tree.MEMORY_INDEX_IDENTITY_STATUS == "unknown"
    assert calls["encode"] == 0


def test_dimension_is_measured_once_per_identity(mem_index, monkeypatch):
    tree, calls, _write_meta = mem_index
    tree._DIM_BY_IDENTITY.clear()
    monkeypatch.setattr(tree, "_current_embedding_identity", lambda: {
        "embedding_provider": "local", "embedding_model_name": "m", "embedding_strategy": "encode"})
    assert tree._get_current_embedding_dim() == 8
    assert tree._get_current_embedding_dim() == 8
    assert calls["encode"] == 1


def test_projection_that_empties_stems_also_resets_sources():
    """Review agy P2-3: a projection that leaves no stems must not keep the stale,
    unfiltered `retrieved_sources` of the incoming state."""
    from app.graphs.query_graph import _project_parallel

    state = {"retrieved_chunks": ["a", "b"], "retrieved_chunk_ids": [1, 2],
             "retrieved_stems": ["doc_alpha", "doc_beta"], "retrieved_sources": ["doc_alpha", "doc_beta"]}
    assert _project_parallel(state, [])["retrieved_sources"] == []
    misaligned = {**state, "retrieved_stems": ["doc_alpha"]}          # wrong length -> unknown
    assert _project_parallel(misaligned, [1])["retrieved_sources"] == []


def test_cross_encoder_function_activation_is_probability():
    """Review agy Nit-1: `activation_fn=torch.sigmoid` is a function, not a module."""
    import math

    ce = rk.CrossEncoderReranker.__new__(rk.CrossEncoderReranker)

    class _M:
        activation_fn = staticmethod(lambda x: 1 / (1 + math.exp(-x)))

    _M.activation_fn.__name__ = "sigmoid"
    ce._model = _M()
    assert rk.score_kind_of(ce) == rk.SCORE_PROBABILITY
