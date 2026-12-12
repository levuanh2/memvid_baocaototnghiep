"""Round 2 PR-1c — Memory Tree safety (INV-01, GEN-01, duplicate generation on timeout).

- An irrelevant question is not answered by Memory Tree: before PR-1c FAISS always
  returned a nearest node and the tree answered from it.
- Evidence must be in the selected scope and exist in the chunk index.
- Candidate search is separate from generation: a timeout in search triggers no LLM call,
  and a hit triggers exactly one.
- A threshold only applies to the embedding space it was calibrated on.
"""

from __future__ import annotations

import time

import faiss
import numpy as np
import pytest

import app.domains.memory.tree as tree
from tests._qg_build import StubChunk, base_env, build, init_state, run

IDENT = {"embedding_provider": "fpt", "embedding_model_name": "Vietnamese_Embedding",
         "embedding_strategy": "api_pooled"}
IDENT_LABEL = "fpt/Vietnamese_Embedding/api_pooled"


@pytest.fixture()
def corpus(monkeypatch):
    """Two documents. Node vectors are one-hot; the query vector is chosen per test."""
    for k in ("MEMORY_TREE_ROUTE_POLICY", "MEMORY_TREE_MIN_SIMILARITY", "MEMORY_TREE_THRESHOLD_IDENTITY"):
        monkeypatch.delenv(k, raising=False)
    nodes = [
        {"memory_id": "a-doc", "source_stem": "doc_alpha", "type": "document"},
        {"memory_id": "a-sec", "source_stem": "doc_alpha", "type": "section"},
        {"memory_id": "b-doc", "source_stem": "doc_beta", "type": "document"},
        {"memory_id": "b-sec", "source_stem": "doc_beta", "type": "section"},
    ]
    idx = faiss.IndexFlatL2(4)
    idx.add(np.eye(4, dtype="float32"))
    trees = [{"nodes": [
        {"memory_id": "a-doc", "type": "document", "title": "A", "summary": "alpha summary", "chunk_refs": [1, 2]},
        # stale chunk_refs: chunk 30 now belongs to doc_beta (reindex reused the id)
        {"memory_id": "a-sec", "type": "section", "title": "A1", "summary": "alpha section", "chunk_refs": [2, 30]},
        {"memory_id": "b-doc", "type": "document", "title": "B", "summary": "beta summary", "chunk_refs": [30]},
        {"memory_id": "b-sec", "type": "section", "title": "B1", "summary": "beta section", "chunk_refs": [31]},
    ]}]
    chunks = {
        "1": {"source_stem": "doc_alpha", "text": "alpha one"},
        "2": {"source_stem": "doc_alpha", "text": "alpha two"},
        "30": {"source_stem": "doc_beta", "text": "beta thirty"},
        "31": {"source_stem": "doc_beta", "text": "beta thirty-one"},
    }
    query_vec = {"v": np.array([[1, 0, 0, 0]], dtype="float32")}

    class _Model:
        def encode(self, *a, **k):
            return query_vec["v"]

    monkeypatch.setattr(tree, "_load_memory_index", lambda: (idx, {"nodes": nodes}))
    monkeypatch.setattr(tree, "_load_memory_trees", lambda: trees)
    monkeypatch.setattr(tree, "_load_index_meta", lambda: chunks)
    monkeypatch.setattr(tree, "_require_mem_model", lambda: _Model())
    from app.clients import llm_factory
    monkeypatch.setattr(llm_factory, "embedding_identity", lambda: dict(IDENT))
    from app.domains.vectorstore import chunk_text_store
    monkeypatch.setattr(chunk_text_store, "get_text", lambda cid: None)
    calls = {"llm": 0}

    def _gen(*a, **k):
        calls["llm"] += 1
        return "tree answer"

    monkeypatch.setattr(tree, "generate_notebooklm_style_answer", _gen)
    return query_vec, calls


# ---- INV-01: the gate --------------------------------------------------------

def test_irrelevant_fact_question_is_not_answered_by_memory_tree(corpus):
    _qv, calls = corpus
    assert tree.query_with_memory_tree("Thủ đô của Pháp là gì?", ["doc_alpha"]) is None
    assert calls["llm"] == 0, "the gate must decide before any LLM call"


def test_overview_question_still_uses_memory_tree(corpus):
    _qv, calls = corpus
    out = tree.query_with_memory_tree("Tài liệu này nói về gì?", ["doc_alpha"])
    assert out and out["answer"] == "tree answer"
    assert calls["llm"] == 1
    assert out["route_reason"] == "uncalibrated_summary_question"


def test_calibrated_threshold_applies_only_to_its_embedding_space(corpus, monkeypatch):
    qv, _calls = corpus
    qv["v"] = np.array([[0.6, 0.8, 0, 0]], dtype="float32")   # far from every node
    monkeypatch.setenv("MEMORY_TREE_MIN_SIMILARITY", "0.9")
    monkeypatch.setenv("MEMORY_TREE_THRESHOLD_IDENTITY", IDENT_LABEL)
    cand = tree.find_memory_candidates("Pytest fixture hoạt động thế nào?", ["doc_alpha"])
    assert cand["route"] == "hybrid" and cand["route_reason"] == "calibrated_below_threshold"

    monkeypatch.setenv("MEMORY_TREE_MIN_SIMILARITY", "0.1")
    cand = tree.find_memory_candidates("Pytest fixture hoạt động thế nào?", ["doc_alpha"])
    assert cand["route"] == "memory" and cand["route_reason"] == "calibrated_above_threshold"

    # Same number, measured on another model: ignored, conservative policy instead.
    monkeypatch.setenv("MEMORY_TREE_THRESHOLD_IDENTITY", "local/BAAI/bge-m3/encode")
    cand = tree.find_memory_candidates("Pytest fixture hoạt động thế nào?", ["doc_alpha"])
    assert cand["route"] == "hybrid" and cand["route_reason"] == "uncalibrated_conservative"


def test_legacy_policy_is_a_rollback_switch(corpus, monkeypatch):
    monkeypatch.setenv("MEMORY_TREE_ROUTE_POLICY", "legacy")
    assert tree.query_with_memory_tree("Thủ đô của Pháp là gì?", ["doc_alpha"])


# ---- evidence scope ------------------------------------------------------------

def test_stale_chunk_refs_into_another_document_are_dropped(corpus, monkeypatch):
    qv, _calls = corpus
    monkeypatch.setenv("MEMORY_TREE_ROUTE_POLICY", "legacy")
    qv["v"] = np.array([[0, 1, 0, 0]], dtype="float32")        # nearest: a-sec (refs 2, 30)
    cand = tree.find_memory_candidates("Chi tiết phần A1", ["doc_alpha"])
    assert "30" not in cand["evidence_chunk_ids"]
    assert all(c["source_stem"] == "doc_alpha" for c in cand["evidence_chunks"])


def test_memory_answer_returns_evidence_with_its_own_stems(corpus):
    out = tree.query_with_memory_tree("Tài liệu này nói về gì?", ["doc_alpha"])
    assert [(e["chunk_id"], e["stem"]) for e in out["evidence"]] == [("1", "doc_alpha"), ("2", "doc_alpha")]


# ---- graph: two phases ---------------------------------------------------------

def _cand(route="memory"):
    return {"route": route, "route_reason": "x", "query_type": "overview", "best_similarity": 0.9,
            "evidence_chunk_ids": ["1"], "top_nodes": [], "evidence_chunks": []}


def _answer(counter):
    def _a(q, cand, **k):
        counter["n"] += 1
        return {"answer": "tree answer", "evidence_chunk_ids": ["1"],
                "evidence": [{"chunk_id": "1", "stem": "doc_alpha", "text": "alpha one"}]}
    return _a


def test_graph_memory_hit_generates_once_and_exposes_evidence(monkeypatch):
    base_env(monkeypatch)
    n = {"n": 0}
    hybrid = {"n": 0}

    def _summ(*a, **k):
        hybrid["n"] += 1
        return "hybrid answer"

    g, _ = build(find_memory_candidates=lambda q, **k: _cand(), answer_from_memory=_answer(n), summarize=_summ)
    out = run(g, init_state("q", use_memory_tree=True))
    assert out["payload"]["answer"] == "tree answer"
    assert n["n"] == 1 and hybrid["n"] == 0
    assert out["retrieved_stems"] == ["doc_alpha"] and out["retrieved_chunk_ids"] == ["1"]
    assert out["retrieved_chunks"] == ["alpha one"]


def test_graph_hybrid_route_skips_memory_generation(monkeypatch):
    base_env(monkeypatch)
    n = {"n": 0}
    g, _ = build(find_memory_candidates=lambda q, **k: _cand("hybrid"), answer_from_memory=_answer(n),
                 retriever_chunks=[StubChunk("evidence", stem="doc_alpha", cid=7)])
    out = run(g, init_state("q", use_memory_tree=True))
    assert n["n"] == 0
    assert out.get("runtime_path") != "memory_tree"
    assert out["payload"]["answer"] == "generated answer"


def test_graph_candidate_timeout_never_starts_a_generation(monkeypatch):
    base_env(monkeypatch, MEMORY_TREE_TIMEOUT_SEC="1")
    n = {"n": 0}

    def _slow(q, **k):
        time.sleep(1.5)
        return _cand()

    g, _ = build(find_memory_candidates=_slow, answer_from_memory=_answer(n))
    out = run(g, init_state("q", use_memory_tree=True))
    time.sleep(0.8)                      # let the abandoned search thread finish
    assert n["n"] == 0, "the abandoned search must not lead to a memory generation"
    assert out["payload"]["answer"] == "generated answer"


# ---- calibration ---------------------------------------------------------------

def test_choose_threshold_takes_lowest_precise_cut():
    from scripts.calibrate_memory_threshold import choose_threshold
    pairs = [(0.9, True), (0.8, True), (0.7, True), (0.6, True), (0.55, True),
             (0.5, False), (0.4, False), (0.3, True)]
    r = choose_threshold(pairs, target_precision=0.95, min_support=5)
    assert r["status"] == "CALIBRATED" and r["threshold"] == 0.55 and r["precision"] == 1.0


def test_choose_threshold_refuses_without_support():
    from scripts.calibrate_memory_threshold import choose_threshold
    r = choose_threshold([(0.9, True), (0.2, False)], min_support=5)
    assert r["status"] == "UNCALIBRATED" and "threshold" not in r


# ---- review Codex (338abee1) ---------------------------------------------------

def test_topic_summary_question_is_not_answered_from_an_unrelated_tree(corpus):
    """P1: "Tóm tắt thủ đô của Pháp" is overview-shaped but asks about a topic, not the
    selected document; uncalibrated, it must go to hybrid."""
    _qv, calls = corpus
    assert tree._classify_query_type("Tóm tắt thủ đô của Pháp") == "overview"
    cand = tree.find_memory_candidates("Tóm tắt thủ đô của Pháp", ["doc_alpha"])
    assert cand["route"] == "hybrid"
    assert tree.query_with_memory_tree("Tóm tắt thủ đô của Pháp", ["doc_alpha"]) is None
    assert calls["llm"] == 0


@pytest.mark.parametrize("q", ["Tóm tắt", "Các ý chính của tài liệu là gì?", "Nội dung chính là gì?",
                               "Tóm tắt bài giảng này", "Video này nói về gì?"])
def test_document_scoped_summaries_still_use_the_tree(corpus, q):
    cand = tree.find_memory_candidates(q, ["doc_alpha"])
    assert cand["route"] == "memory", q


@pytest.mark.parametrize("q,expected", [
    ("So sánh A nói về gì và B nói về gì", "compare"),
    ("Phân tích chi tiết phần A nói về gì", "detail"),
    ("Tại sao chương 2 nói về điều gì", "why"),
    ("Tài liệu này nói về gì?", "overview"),
])
def test_noi_ve_gi_does_not_override_task_intent(q, expected):
    """P2: the "nói về gì" overview rule must not win over compare/detail/why."""
    assert tree._classify_query_type(q) == expected


def test_evidence_shown_is_exactly_what_the_prompt_used(corpus, monkeypatch):
    """P2: a node with 7 chunk refs puts at most 5 snippets in the prompt; the evidence
    returned (and shown in the FE) must be those 5, not all 7."""
    many = {str(i): {"source_stem": "doc_alpha", "text": f"alpha {i}"} for i in range(100, 107)}
    trees = [{"nodes": [{"memory_id": "a-doc", "type": "document", "title": "A", "summary": "s",
                         "chunk_refs": list(range(100, 107))}]}]
    monkeypatch.setattr(tree, "_load_memory_trees", lambda: trees)
    monkeypatch.setattr(tree, "_load_index_meta", lambda: many)
    out = tree.query_with_memory_tree("Tài liệu này nói về gì?", ["doc_alpha"])
    assert [e["chunk_id"] for e in out["evidence"]] == ["100", "101", "102", "103", "104"]
    assert out["evidence_chunk_ids"] == ["100", "101", "102", "103", "104"]


# ---- review Codex delta (2d4a0be1) ----------------------------------------------

@pytest.mark.parametrize("q", ["Tóm tắt chương trình vũ trụ của NASA", "Tóm tắt video games",
                               "Tóm tắt thủ đô của Pháp", "Tóm tắt lịch sử Python"])
def test_topic_words_inside_summary_go_hybrid(corpus, q):
    """Delta P1: a doc noun ("chương", "video") inside a topic must not mark the
    question as document-scoped."""
    assert tree._is_document_scoped(q) is False, q
    assert tree.find_memory_candidates(q, ["doc_alpha"])["route"] == "hybrid", q


@pytest.mark.parametrize("q", ["Tóm tắt PDF này", "Tóm tắt nguồn đã chọn", "Tóm tắt nó",
                               "Nội dung chính của chương 2 này", "Tóm tắt", "Nội dung chính là gì?",
                               "Tóm tắt tài liệu này ngắn gọn", "Tóm tắt tài liệu này bằng ba ý"])
def test_selected_item_references_are_document_scoped(q):
    """Delta P2: common references to the selected source stay on the tree."""
    assert tree._is_document_scoped(q) is True, q


def test_evidence_text_is_the_prompt_snippet_not_the_whole_chunk(corpus, monkeypatch):
    """Delta P2: the prompt gets t[:400]; the evidence shown must be that, not 600 chars."""
    long_meta = {"500": {"source_stem": "doc_alpha", "text": "x" * 600}}
    trees = [{"nodes": [{"memory_id": "a-doc", "type": "document", "title": "A", "summary": "s",
                         "chunk_refs": [500]}]}]
    monkeypatch.setattr(tree, "_load_memory_trees", lambda: trees)
    monkeypatch.setattr(tree, "_load_index_meta", lambda: long_meta)
    out = tree.query_with_memory_tree("Tài liệu này nói về gì?", ["doc_alpha"])
    assert [len(e["text"]) for e in out["evidence"]] == [400]


# ---- review Codex delta 2 (7a6bf9c0) --------------------------------------------

@pytest.mark.parametrize("q", ["Tóm tắt video về giáo trình", "Tóm tắt tài liệu",
                               "Tóm tắt nội dung của video về giáo trình"])
def test_document_noun_without_deictic_is_not_trusted(q):
    """A document noun with no "này/đó/đã chọn/nó" may be the topic itself."""
    assert tree._is_document_scoped(q) is False, q
