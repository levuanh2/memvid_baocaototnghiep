"""EVIDENCE-CONSUMER-01 closure: out-of-scope chunks never reach the generator.

The invariant must hold with the evidence flags in any state: RAG_EVIDENCE_SET only
projects (and reports) the violation, RAG_EVIDENCE_GATE (PR #311) is off by default.
The check lives in the legacy retrieval path, so it holds with both unset too.

Every guard below fails on the base commit (graph and query_scope reverted, see
XFAIL-CLOSURE.md). Positive controls prove the same fixture generates and caches an
answer when the retriever respects the scope, so a blanket refusal cannot pass.
Synthetic stems and text only; no provider, no network.
"""
from __future__ import annotations

import pytest

from app.graphs.hitl import pending_review
from shared.interfaces.rag import AuthorizedScope
from tests._qg_build import StubChunk, base_env, build, init_state, run

_PRIVATE = "synthetic private text"


def _scope(*stems, all_sources=True):
    return AuthorizedScope.from_authorized("synthetic-A", list(stems), all_sources=all_sources,
                                           auth_protected=True)


def _state(**over):
    base = dict(authorized_scope=_scope("a").to_dict(), cache_scope="synthetic-A",
                selected_sources=["a"])
    base.update(over)
    return init_state("synthetic question", **base)


def _flags(monkeypatch, evidence_set, gate, **extra):
    base_env(monkeypatch, RAG_EVIDENCE_SET=evidence_set, **extra)
    monkeypatch.setenv("RAG_EVIDENCE_GATE", gate)


def _recorder():
    seen = []
    return seen, (lambda *a, **k: seen.append(a) or "generated from evidence")


def _assert_rejected(out, seen, cache):
    assert not seen, "out-of-scope text reached the generator"
    assert cache == {}, "nothing may be cached"
    assert out["status_code"] == 403
    assert out["payload"]["scope_status"] == "INVALID_SCOPE"
    assert out["payload"]["answer"] is None
    assert out.get("cache_write_allowed") is False
    assert _PRIVATE not in repr(out.get("payload"))
    assert not out.get("retrieved_chunks") and not out.get("retrieved_stems")


# ------------------------------------------------------------------ guards
@pytest.mark.parametrize("evidence_set", ["0", "1"])
@pytest.mark.parametrize("gate", ["0", "1"])
def test_scope_ignoring_retriever_never_reaches_generator(monkeypatch, evidence_set, gate):
    _flags(monkeypatch, evidence_set, gate)
    seen, summarize = _recorder()
    graph, cache = build(retriever_chunks=[StubChunk(_PRIVATE, "private", 9)], summarize=summarize)
    _assert_rejected(run(graph, _state()), seen, cache)


@pytest.mark.parametrize("evidence_set", ["0", "1"])
def test_one_out_of_scope_chunk_rejects_the_whole_retrieval(monkeypatch, evidence_set):
    """Fail closed, not filter: a retriever that broke its scope contract once is not
    trusted for the rest of its ranking (same rule as the EvidenceSet projection)."""
    _flags(monkeypatch, evidence_set, "0")
    seen, summarize = _recorder()
    graph, cache = build(retriever_chunks=[StubChunk("synthetic fact", "a", 1),
                                           StubChunk(_PRIVATE, "private", 9)], summarize=summarize)
    _assert_rejected(run(graph, _state()), seen, cache)


def test_out_of_scope_retrieval_is_not_written_to_the_retrieval_cache(monkeypatch):
    _flags(monkeypatch, "0", "0")
    puts = []
    seen, summarize = _recorder()
    graph, cache = build(retriever_chunks=[StubChunk(_PRIVATE, "private", 9)], summarize=summarize,
                         retrieval_cache_get=lambda *a, **k: None,
                         retrieval_cache_put=lambda *a, **k: puts.append(a))
    _assert_rejected(run(graph, _state()), seen, cache)
    assert puts == []


def test_poisoned_retrieval_cache_entry_is_rejected(monkeypatch):
    """A retrieval-cache hit is checked like a live retrieval (entry written by an older
    build, or under a cache key bug)."""
    _flags(monkeypatch, "0", "0")
    seen, summarize = _recorder()
    graph, cache = build(retriever_chunks=[StubChunk("synthetic fact", "a", 1)], summarize=summarize,
                         retrieval_cache_get=lambda *a, **k: [StubChunk(_PRIVATE, "private", 9)],
                         retrieval_cache_put=lambda *a, **k: None)
    _assert_rejected(run(graph, _state()), seen, cache)


def test_protected_explicit_pick_scope_rejects_other_owned_stem(monkeypatch):
    """all_sources=False: the user owns b too, but picked only a."""
    _flags(monkeypatch, "0", "0")
    seen, summarize = _recorder()
    graph, cache = build(retriever_chunks=[StubChunk(_PRIVATE, "b", 9)], summarize=summarize)
    out = run(graph, _state(authorized_scope=_scope("a", all_sources=False).to_dict()))
    _assert_rejected(out, seen, cache)


def test_hitl_on_rejection_finalizes_without_review(monkeypatch):
    _flags(monkeypatch, "0", "0", HITL_ENABLED="1")
    seen, summarize = _recorder()
    graph, cache = build(retriever_chunks=[StubChunk(_PRIVATE, "private", 9)], summarize=summarize)
    out = run(graph, _state(), thread_id="xfail-closure-hitl")
    assert pending_review(graph, "xfail-closure-hitl") is None
    _assert_rejected(out, seen, cache)


def test_memory_tree_candidate_out_of_scope_falls_back_to_checked_hybrid(monkeypatch):
    """Production two-phase Memory Tree: an out-of-scope candidate is dropped before the
    memory generator (Memory Tree's own rule for out-of-scope evidence) and the scope-
    checked hybrid path answers from in-scope chunks only."""
    _flags(monkeypatch, "0", "0")
    mem_calls = []
    seen, summarize = _recorder()
    cand = {"route": "memory", "route_reason": "synthetic", "query_type": "overview",
            "best_similarity": 0.9,
            "top_nodes": [{"memory_id": "m1", "source_stem": "private", "summary": _PRIVATE}],
            "evidence_chunks": [{"chunk_id": "9", "source_stem": "private", "text": _PRIVATE}]}
    graph, cache = build(retriever_chunks=[StubChunk("synthetic fact", "a", 1)], summarize=summarize,
                         find_memory_candidates=lambda *a, **k: cand,
                         answer_from_memory=lambda *a, **k: mem_calls.append(a) or {"answer": "tree"})
    out = run(graph, _state(use_memory_tree=True))
    assert mem_calls == []
    assert len(seen) == 1 and _PRIVATE not in repr(seen)
    assert out.get("runtime_path") != "memory_tree"
    assert out["payload"]["answer"] == "generated from evidence"


def test_memory_tree_node_summary_out_of_scope_is_dropped(monkeypatch):
    """A node summary is prompt text too: an out-of-scope node with in-scope chunks."""
    _flags(monkeypatch, "0", "0")
    mem_calls = []
    cand = {"route": "memory", "top_nodes": [{"memory_id": "m1", "source_stem": "private"}],
            "evidence_chunks": [{"chunk_id": "1", "source_stem": "a", "text": "synthetic fact"}]}
    graph, _ = build(retriever_chunks=[StubChunk("synthetic fact", "a", 1)],
                     find_memory_candidates=lambda *a, **k: cand,
                     answer_from_memory=lambda *a, **k: mem_calls.append(a) or {"answer": "tree"})
    run(graph, _state(use_memory_tree=True))
    assert mem_calls == []


def test_legacy_one_shot_memory_answer_out_of_scope_is_not_published(monkeypatch):
    """One-shot adapter (no production caller): its generator runs before any check, so
    the guarantee here is weaker: the answer is neither published nor cached."""
    _flags(monkeypatch, "0", "0")
    graph, cache = build(
        retriever_chunks=[StubChunk("synthetic fact", "a", 1)],
        query_with_memory_tree=lambda *a, **k: {
            "answer": "tree draft " + _PRIVATE, "evidence_chunk_ids": [9],
            "evidence": [{"chunk_id": 9, "stem": "private", "text": _PRIVATE}]})
    out = run(graph, _state(use_memory_tree=True))
    assert out.get("runtime_path") != "memory_tree"
    assert _PRIVATE not in repr(out["payload"]) and _PRIVATE not in repr(cache)


# ------------------------------------------------------------ positive controls
@pytest.mark.parametrize("evidence_set", ["0", "1"])
def test_control_in_scope_retrieval_generates_and_caches(monkeypatch, evidence_set):
    _flags(monkeypatch, evidence_set, "0")
    seen, summarize = _recorder()
    graph, cache = build(retriever_chunks=[StubChunk("synthetic fact", "a", 1)], summarize=summarize)
    out = run(graph, _state())
    assert len(seen) == 1
    assert out["status_code"] == 200 and out["payload"]["answer"] == "generated from evidence"
    assert len(cache) == 1


def test_control_timestamped_stem_alias_is_in_scope(monkeypatch):
    """The production retriever shows "<stem>_YYYYMMDD_HHMMSS" chunks for "<stem>"; the
    check must accept every chunk such a retriever returns (no behaviour change)."""
    _flags(monkeypatch, "0", "0")
    seen, summarize = _recorder()
    graph, _ = build(retriever_chunks=[StubChunk("synthetic fact", "a_20240101_120000", 1),
                                       StubChunk("synthetic fact two", "A.pdf", 2),
                                       # canonical strips one suffix; the retriever's base
                                       # alias strips the second one.
                                       StubChunk("synthetic fact three",
                                                 "a_20240101_120000_20240102_130000", 3)],
                     summarize=summarize)
    out = run(graph, _state(authorized_scope=_scope("a", "A.pdf").to_dict(),
                            selected_sources=["a", "A.pdf"]))
    assert len(seen) == 1 and out["status_code"] == 200


def test_control_in_scope_memory_candidate_uses_memory_generator(monkeypatch):
    _flags(monkeypatch, "0", "0")
    mem_calls = []
    cand = {"route": "memory", "top_nodes": [{"memory_id": "m1", "source_stem": "a"}],
            "evidence_chunks": [{"chunk_id": "1", "source_stem": "a", "text": "synthetic fact"}]}
    graph, _ = build(find_memory_candidates=lambda *a, **k: cand,
                     answer_from_memory=lambda *a, **k: mem_calls.append(a) or {
                         "answer": "tree", "evidence": [{"stem": "a", "text": "synthetic fact"}]})
    out = run(graph, _state(use_memory_tree=True))
    assert len(mem_calls) == 1 and out["runtime_path"] == "memory_tree"


def test_auth_off_public_corpus_is_not_enforced(monkeypatch):
    """Boundary of the contract: auth off and a public scope means a public corpus, so the
    check does not run there (pre-Round-3 behaviour kept, see XFAIL-CLOSURE.md)."""
    _flags(monkeypatch, "0", "0")
    monkeypatch.setenv("AUTH_PROTECT_APP_APIS", "0")
    seen, summarize = _recorder()
    public = AuthorizedScope.from_authorized(None, ["a"], all_sources=False, auth_protected=False)
    graph, _ = build(retriever_chunks=[StubChunk("public text", "b", 9)], summarize=summarize)
    out = run(graph, init_state("synthetic question", authorized_scope=public.to_dict(),
                                cache_scope="public", selected_sources=["a"]))
    assert len(seen) == 1 and out["status_code"] == 200


@pytest.mark.parametrize("picked", [["a"], ["A.pdf"], ["Doc Alpha.pdf"], ["a_20240101_120000"]])
def test_control_check_accepts_everything_the_production_retriever_shows(picked):
    """Same visibility rule as `hybrid._chunk_visible_for_sources` for selected ⊆ scope."""
    from app.domains.auth.query_scope import evidence_scope_violations
    from app.domains.retrieval import hybrid
    stems = ["a", "A.pdf", "a.pdf", "a_20240101_120000", "a_20240101_120000_20240102_130000",
             "Doc Alpha.pdf", "doc_alpha_pdf_20240101_120000", "b", "ab", "private", "a_b"]
    norms, bases = hybrid._selected_stem_aliases(picked)
    state = {"authorized_scope": _scope(*picked, all_sources=False).to_dict(),
             "cache_scope": "synthetic-A"}
    for stem in stems:
        visible = hybrid._chunk_visible_for_sources(hybrid._norm_stem(stem), norms, bases)
        flagged = evidence_scope_violations(state, [stem], auth_required=True) == 1
        if visible:
            assert not flagged, (picked, stem)
    assert evidence_scope_violations(state, ["b", "private", "", None], auth_required=True) == 4


def test_rejection_logs_reason_code_and_count_only(monkeypatch, caplog):
    from app.log_privacy import node_metadata
    _flags(monkeypatch, "0", "0")
    events = []
    graph, _ = build(retriever_chunks=[StubChunk(_PRIVATE, "private", 9)],
                     log_sink=lambda job, node, status, ms, md=None: events.append((node, status, md)))
    with caplog.at_level("WARNING"):
        run(graph, _state())
    md = [m for node, status, m in events if node == "RetrieveFAISS" and status == "error"]
    assert md and node_metadata(md[0]) == {"status": "invalid_scope",
                                           "reason": "scope_evidence_outside", "n": 1}
    assert "private" not in caplog.text and _PRIVATE not in caplog.text
