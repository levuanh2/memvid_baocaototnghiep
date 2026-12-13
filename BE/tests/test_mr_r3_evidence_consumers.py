"""PR-R3-05: EvidenceSet shadow consumers and parity checks (RAG_EVIDENCE_PARITY=1).

Offline: stub retriever, stubbed rerank/NLI/grade, no model, no network. The legacy lists
stay the source of truth; every test that turns parity on also checks that the legacy
keys are what they are with parity off.
"""
from __future__ import annotations

import json
import logging
import pickle

import pytest

from app.domains.cache import llm_cache
from app.domains.retrieval import grading, nli, query_rewrite, rerank
from app.graphs import evidence_parity as ep
from app.graphs import query_graph as qg
from app.graphs.rag_adapters import HybridRetrieverAdapter
from app.graphs.sqlite_checkpointer import sqlite_saver_from_path
from shared.interfaces.rag import AuthorizedScope, EvidenceItem, EvidenceSet
from tests._qg_build import StubChunk, base_env, build, init_state, run, user_state

SECRET_Q = "secret question zebra"
STEMS = ("Doc A.pdf", "doc_b")
_SHADOW_KEYS = {"evidence_set", "evidence_parity", "context_evidence_ids"}
_LEGACY_KEYS = ("retrieved_chunks", "retrieved_chunk_ids", "retrieved_stems",
                "retrieved_sources", "rerank_scores", "rerank_status", "nli_status",
                "context", "answer", "payload", "status_code", "doc_grade")
_ALL_OK = {"construction": "ok", "rerank": "ok", "filter": "ok", "grade": "ok",
           "context": "ok", "serialization": "ok", "index_version": "ok"}


def _chunks():
    return [StubChunk("alpha text", "Doc A.pdf", 1), StubChunk("beta text", "doc_b", 2),
            StubChunk("gamma text", "doc_b", 3)]


def _stub_post_retrieval(monkeypatch, *, ranked=None, conflicts=None, keep=None,
                         grade="correct"):
    monkeypatch.setattr(rerank, "warmup", lambda: None)
    monkeypatch.setattr(rerank, "rerank_texts_with_status", lambda *a, **k: (
        ranked or [(2, 0.9), (0, 0.5), (1, 0.2)], "applied", rerank.SCORE_PROBABILITY))
    monkeypatch.setattr(nli, "warmup", lambda: None)
    monkeypatch.setattr(nli, "detect_conflicts",
                        lambda *a, **k: conflicts if conflicts is not None else [{"i": 0, "j": 1, "score": 0.99}])
    if keep is not None:
        monkeypatch.setattr(nli, "resolve_conflicts", lambda *a, **k: keep)
    if callable(grade):
        monkeypatch.setattr(grading, "grade_documents", grade)
    else:
        monkeypatch.setattr(grading, "grade_documents", lambda *a, **k: grade)
    monkeypatch.setattr(query_rewrite, "rewrite_query", lambda q, **k: q + " again")


def _full_env(monkeypatch, **flags):
    # RAG_EVIDENCE_GATE pinned off: these tests check parity on the ungated payload. With
    # the gate on, a stub chunk that retrieval_put cannot serialise marks Redis unavailable,
    # the live data version becomes unknown and the gate withholds evidence (PR-R3-06 P2-1),
    # which is covered in test_mr_r3_evidence_gate.py.
    env = dict(RAG_EVIDENCE_SET="1", RAG_EVIDENCE_PARITY="1", RERANK_ENABLED="1",
               NLI_ENABLED="1", CRAG_ENABLED="1", RERANK_TOP_N="3", RAG_EVIDENCE_GATE="0")
    env.update(flags)
    base_env(monkeypatch, **env)
    monkeypatch.setattr(llm_cache, "index_version", lambda: "v1")


def _run_full(monkeypatch, thread="t", chunks=None, **flags):
    _full_env(monkeypatch, **flags)
    g, _ = build(retriever_chunks=chunks or _chunks())
    return run(g, user_state(SECRET_Q, "user-1", *STEMS), thread_id=thread)


def _scope(*stems):
    return AuthorizedScope.from_authorized("user-1", list(stems or STEMS), all_sources=False,
                                           auth_protected=True)


def _set(texts=("alpha", "beta"), ids=(1, 2), stems=("doc_a", "doc_b"), version="v1"):
    items = tuple(EvidenceItem(f"legacy:{i}", s, t, None, None, i, r, version)
                  for r, (t, i, s) in enumerate(zip(texts, ids, stems), 1))
    return EvidenceSet(_scope("doc_a", "doc_b"), items, "retrieval", None, version)


def _legacy(texts, ids, stems, **extra):
    return {"retrieved_chunks": list(texts), "retrieved_chunk_ids": list(ids),
            "retrieved_stems": list(stems), "retrieved_sources": list(dict.fromkeys(stems)),
            "rerank_scores": [], **extra}


# --- every stage, parity ok -----------------------------------------------------------

def test_full_chain_every_stage_ok(monkeypatch):
    _stub_post_retrieval(monkeypatch)
    out = _run_full(monkeypatch)
    assert out["evidence_parity"] == _ALL_OK
    ev = out["evidence_set"]
    assert ev["stage"] == "filter" and ev["rerank_status"] == "applied"
    assert ev["index_version"] == "v1"
    assert all(item["index_version"] == "v1" for item in ev["items"])
    # The derived set projects back to exactly the legacy lists.
    legacy = EvidenceSet.from_dict(ev).to_legacy_lists()
    assert legacy["retrieved_chunks"] == out["retrieved_chunks"]
    assert legacy["retrieved_chunk_ids"] == out["retrieved_chunk_ids"] == [3, 2]
    assert legacy["rerank_scores"] == out["rerank_scores"]
    assert out["context_evidence_ids"] == ["legacy:3", "legacy:2"]


def test_retrieval_only_chain_ok(monkeypatch):
    base_env(monkeypatch, RAG_EVIDENCE_SET="1", RAG_EVIDENCE_PARITY="1")
    monkeypatch.setattr(llm_cache, "index_version", lambda: "v1")
    g, _ = build(retriever_chunks=_chunks())
    out = run(g, user_state("q", "user-1", *STEMS))
    assert out["evidence_parity"] == {"construction": "ok", "context": "ok",
                                      "serialization": "ok", "index_version": "ok"}
    assert out["evidence_set"]["stage"] == "retrieval"
    assert out["context_evidence_ids"] == ["legacy:1", "legacy:2", "legacy:3"]


def test_nli_only_and_rerank_only_chains_ok(monkeypatch):
    _stub_post_retrieval(monkeypatch)
    out = _run_full(monkeypatch, RERANK_ENABLED="0", CRAG_ENABLED="0", thread="nli")
    assert out["evidence_parity"] == {"construction": "ok", "filter": "ok", "context": "ok",
                                      "serialization": "ok", "index_version": "ok"}
    assert out["evidence_set"]["rerank_status"] is None
    out = _run_full(monkeypatch, NLI_ENABLED="0", CRAG_ENABLED="0", thread="rr")
    assert out["evidence_parity"] == {"construction": "ok", "rerank": "ok", "context": "ok",
                                      "serialization": "ok", "index_version": "ok"}


@pytest.mark.parametrize("status", ["fallback", "failed"])
def test_rerank_without_scores_ok(monkeypatch, status):
    _stub_post_retrieval(monkeypatch)
    if status == "fallback":
        monkeypatch.setattr(rerank, "rerank_texts_with_status",
                            lambda *a, **k: ([(1, 0.0), (0, 0.0)], "fallback", rerank.SCORE_LOGIT))
    else:
        monkeypatch.setattr(rerank, "rerank_texts_with_status",
                            lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    out = _run_full(monkeypatch, NLI_ENABLED="0", CRAG_ENABLED="0", thread=status)
    assert out["rerank_status"] == status
    assert out["evidence_parity"]["rerank"] == "ok"
    assert all(i["rerank_score"] is None for i in out["evidence_set"]["items"])


def test_context_truncation_parity(monkeypatch):
    _stub_post_retrieval(monkeypatch)
    many = [StubChunk(f"chunk {i} " + "x" * 30, "doc_b", i) for i in range(1, 9)]
    out = _run_full(monkeypatch, RERANK_ENABLED="0", NLI_ENABLED="0", CRAG_ENABLED="0",
                    CTX_MAX_CHUNKS="5", MAX_CONTEXT_CHARS="120", chunks=many, thread="trunc")
    assert out["evidence_parity"]["context"] == "ok"
    assert out["context"].count("\n\n---\n\n") == len(out["context_evidence_ids"]) - 1
    assert out["context_evidence_ids"] == ["legacy:1", "legacy:2", "legacy:3"]


def test_memory_hit_construction_and_serialization(monkeypatch):
    base_env(monkeypatch, RAG_EVIDENCE_SET="1", RAG_EVIDENCE_PARITY="1")
    monkeypatch.setattr(llm_cache, "index_version", lambda: "v1")
    monkeypatch.setattr(llm_cache, "data_version", lambda scope="public": "v1#fixture")
    answer = {"answer": "tree answer", "evidence_chunk_ids": ["7"],
              "evidence": [{"chunk_id": "7", "stem": "doc_b", "text": "memory text"}]}
    g, _ = build(
        find_memory_candidates=lambda *a, **k: {
            "route": "memory",
            "top_nodes": [{"source_stem": "doc_b"}],
            "evidence_chunks": [{"chunk_id": "7", "source_stem": "doc_b", "text": "memory text"}],
        },
        answer_from_memory=lambda *a, **k: answer,
    )
    out = run(g, user_state("q", "user-1", *STEMS, use_memory_tree=True))
    assert out["runtime_path"] == "memory_tree"
    assert out["evidence_parity"] == {"construction": "ok", "serialization": "ok",
                                      "index_version": "ok"}
    # A Memory Tree id is not a FAISS row: the item carries no index version.
    assert "index_version" not in out["evidence_set"]["items"][0]
    assert out["evidence_set"]["index_version"] == "v1"


# --- flags off: no state change ---------------------------------------------------------

def _strip(state):
    return {k: v for k, v in state.items() if k not in _SHADOW_KEYS}


def test_parity_off_and_on_leave_legacy_state_identical(monkeypatch):
    _stub_post_retrieval(monkeypatch)
    on = _run_full(monkeypatch, thread="on")
    off = _run_full(monkeypatch, RAG_EVIDENCE_PARITY="0", thread="off")
    assert "evidence_parity" not in off and "context_evidence_ids" not in off
    assert json.dumps(_strip(on), sort_keys=True, default=str) == \
        json.dumps(_strip(off), sort_keys=True, default=str)
    for key in _LEGACY_KEYS:
        assert on.get(key) == off.get(key), key


def test_parity_flag_alone_does_nothing(monkeypatch):
    _stub_post_retrieval(monkeypatch)
    alone = _run_full(monkeypatch, RAG_EVIDENCE_SET="0", thread="alone")
    none = _run_full(monkeypatch, RAG_EVIDENCE_SET="0", RAG_EVIDENCE_PARITY="0", thread="none")
    assert not _SHADOW_KEYS & set(alone)
    assert json.dumps(alone, sort_keys=True, default=str) == json.dumps(none, sort_keys=True, default=str)


def test_parity_without_scope_does_nothing(monkeypatch):
    _full_env(monkeypatch)
    _stub_post_retrieval(monkeypatch)
    g, _ = build(retriever_chunks=_chunks())
    out = run(g, init_state("q"))
    assert not _SHADOW_KEYS & set(out)


def test_evidence_set_only_output_unchanged_by_this_pr(monkeypatch):
    """RAG_EVIDENCE_SET=1 alone: the PR-3 projection dict has no index_version key."""
    _stub_post_retrieval(monkeypatch)
    out = _run_full(monkeypatch, RAG_EVIDENCE_PARITY="0", thread="pr3")
    assert "index_version" not in out["evidence_set"]
    assert all("index_version" not in i for i in out["evidence_set"]["items"])
    assert out["evidence_set"]["stage"] == "rerank"  # PR-3 label after VerifyContext


# --- violations -------------------------------------------------------------------------

def test_rerank_added_item_is_violation():
    prior = {"evidence_set": _set().to_dict()}
    merged = {**_legacy(["beta", "new"], [2, 9], ["doc_b", "doc_b"]), "rerank_status": "fallback"}
    patch = ep.rerank(prior, merged)
    assert patch["evidence_set"] is None
    assert patch["evidence_parity"] == {"rerank": "added_item"}


def test_rerank_edited_text_is_violation():
    prior = {"evidence_set": _set().to_dict()}
    merged = {**_legacy(["beta EDITED", "alpha"], [2, 1], ["doc_b", "doc_a"]),
              "rerank_status": "fallback"}
    patch = ep.rerank(prior, merged)
    assert patch == {"evidence_set": None, "evidence_parity": {"rerank": "edited_item"}}


def test_rerank_edited_stem_and_duplicate_are_violations():
    prior = {"evidence_set": _set().to_dict()}
    merged = {**_legacy(["beta"], [2], ["doc_a"]), "rerank_status": "fallback"}
    assert ep.rerank(prior, merged)["evidence_parity"] == {"rerank": "edited_item"}
    merged = {**_legacy(["beta", "beta"], [2, 2], ["doc_b", "doc_b"]), "rerank_status": "fallback"}
    assert ep.rerank(prior, merged)["evidence_parity"] == {"rerank": "added_item"}


def test_rerank_score_mismatch_is_violation():
    prior = {"evidence_set": _set().to_dict()}
    merged = {**_legacy(["beta", "alpha"], [2, 1], ["doc_b", "doc_a"]),
              "rerank_status": "applied", "rerank_scores": [0.9]}  # partial vector
    assert ep.rerank(prior, merged)["evidence_parity"] == {"rerank": "rerank_mismatch"}


def test_graph_edit_by_legacy_projection_is_caught(monkeypatch):
    """A legacy node that edits chunk text is caught at rerank; legacy output is kept."""
    _stub_post_retrieval(monkeypatch)
    real = qg._project_parallel

    def editing(state, idxs):
        out = real(state, idxs)
        out["retrieved_chunks"] = [c + "!" for c in out["retrieved_chunks"]]
        return out

    monkeypatch.setattr(qg, "_project_parallel", editing)
    out = _run_full(monkeypatch, NLI_ENABLED="0", CRAG_ENABLED="0", thread="edit")
    assert out["evidence_parity"]["rerank"] == "edited_item"
    assert out["evidence_set"] is None
    assert out["evidence_parity"]["context"] == "no_prior_set"
    assert out["evidence_parity"]["serialization"] == "no_prior_set"
    assert all(c.endswith("!") for c in out["retrieved_chunks"])  # legacy untouched


def test_filter_added_item_is_violation():
    prior = {"evidence_set": _set().to_dict()}
    merged = _legacy(["alpha", "intruder"], [1, 5], ["doc_a", "doc_b"])
    patch = ep.filtering(prior, merged, "filter")
    assert patch == {"evidence_set": None, "evidence_parity": {"filter": "filter_added_item"}}


def test_filter_edited_item_and_grade_change_are_violations():
    prior = {"evidence_set": _set().to_dict()}
    merged = _legacy(["alpha changed"], [1], ["doc_a"])
    assert ep.filtering(prior, merged, "filter")["evidence_parity"] == {"filter": "filter_edited_item"}
    merged = _legacy(["alpha", "beta", "gamma"], [1, 2, 3], ["doc_a", "doc_b", "doc_b"])
    assert ep.filtering(prior, merged, "grade")["evidence_parity"] == {"grade": "filter_added_item"}


def test_filter_drop_is_ok_and_subset():
    prior = {"evidence_set": _set().to_dict()}
    patch = ep.filtering(prior, _legacy(["beta"], [2], ["doc_b"]), "filter")
    assert patch["evidence_parity"] == {"filter": "ok"}
    kept = {i["chunk_id"] for i in patch["evidence_set"]["items"]}
    assert kept <= {i["chunk_id"] for i in prior["evidence_set"]["items"]}
    assert patch["evidence_set"]["stage"] == "filter"


def test_graph_filter_reorder_is_caught(monkeypatch):
    _stub_post_retrieval(monkeypatch, keep=[1, 0])
    out = _run_full(monkeypatch, RERANK_ENABLED="0", CRAG_ENABLED="0", thread="reorder")
    assert out["evidence_parity"]["filter"] == "filter_reordered"
    assert out["evidence_set"] is None
    assert out["retrieved_chunk_ids"] == [2, 1]  # legacy order kept as produced


def test_context_mismatch_is_violation():
    evidence = _set().to_dict()
    patch = ep.context({"evidence_set": evidence, "context": "alpha\n\n---\n\nbeta"})
    assert patch == {"context_evidence_ids": ["legacy:1", "legacy:2"],
                     "evidence_parity": {"context": "ok"}}
    patch = ep.context({"evidence_set": evidence, "context": "alpha\n\n---\n\nsomething else"})
    assert patch == {"context_evidence_ids": None, "evidence_parity": {"context": "context_mismatch"}}


def test_graph_context_mismatch_is_caught(monkeypatch):
    """Legacy truncation changed, evidence-side not: the mismatch shows up in the graph."""
    _stub_post_retrieval(monkeypatch)
    import os as real_os

    class _Os:  # only ContextBuilder's copy of the env changes; evidence_parity reads the real one
        def __getattr__(self, name):
            return getattr(real_os, name)

        @staticmethod
        def getenv(key, default=None):
            return "1" if key == "CTX_MAX_CHUNKS" else real_os.getenv(key, default)

    monkeypatch.setattr(qg, "os", _Os())
    out = _run_full(monkeypatch, RERANK_ENABLED="0", NLI_ENABLED="0", CRAG_ENABLED="0",
                    thread="ctx")
    assert out["evidence_parity"]["context"] == "context_mismatch"
    assert out["context"] == "alpha text"  # legacy context is what generation used


# --- citation (main.py) -------------------------------------------------------------------

def _finalize(monkeypatch, out):
    import app.main as be
    monkeypatch.setattr(be, "_jobs_update_job", lambda jid, **kw: None, raising=False)
    monkeypatch.setattr("app.domains.jobs.sessions_store.append_messages",
                        lambda *a, **k: None, raising=False)
    be.query_jobs["r305"] = {"status": "running", "result": None, "error": None}
    try:
        be._finalize_query_job("r305", "", "q", out)
        return be.query_jobs["r305"]["result"]["payload"]
    finally:
        be.query_jobs.pop("r305", None)


def test_citation_parity_ok_through_finalize_job(monkeypatch):
    _stub_post_retrieval(monkeypatch)
    out = _run_full(monkeypatch, thread="cite")
    payload = _finalize(monkeypatch, out)
    assert payload["sources"] and payload["chunks"]
    assert out["evidence_parity"]["citation"] == "ok"
    off = _run_full(monkeypatch, RAG_EVIDENCE_PARITY="0", thread="cite-off")
    assert _finalize(monkeypatch, off) == payload  # same payload with parity off
    assert "evidence_parity" not in off


def test_citation_with_source_tags_ok(monkeypatch):
    _stub_post_retrieval(monkeypatch)
    out = _run_full(monkeypatch, INCLUDE_CHUNK_SOURCE_TAGS="1", thread="tags")
    payload = _finalize(monkeypatch, out)
    assert all(c["chunk_id"] for c in payload["chunks"])
    assert out["evidence_parity"]["citation"] == "ok"


def test_citation_outside_set_is_violation(monkeypatch):
    _stub_post_retrieval(monkeypatch)
    out = _run_full(monkeypatch, thread="outside")
    payload = {"answer": "a", "sources": ["doc_b", "other_doc"]}
    parity = ep.citation(payload, out, had_sources=True, had_chunks=False)
    assert parity["citation"] == "citation_outside_set"
    payload = {"answer": "a", "chunks": [{"stem": "doc_b", "chunk_id": "99", "snippet": "x"}]}
    assert ep.citation(payload, out, had_sources=False, had_chunks=True)["citation"] == "citation_outside_set"


def test_citation_mismatch_is_violation(monkeypatch):
    import app.main as be
    _stub_post_retrieval(monkeypatch)
    out = _run_full(monkeypatch, thread="mismatch")
    payload = {"answer": "a"}
    be._attach_evidence(payload, out)
    payload["chunks"][0]["snippet"] = "not what the evidence says"
    assert ep.citation(payload, out, had_sources=False, had_chunks=False)["citation"] == "citation_mismatch"


def test_citation_failure_never_breaks_payload(monkeypatch):
    _stub_post_retrieval(monkeypatch)
    out = _run_full(monkeypatch, thread="boom")
    monkeypatch.setattr(ep, "citation", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    assert _finalize(monkeypatch, out)["answer"] == "generated answer"


# --- serialization / index version -----------------------------------------------------

def test_roundtrip_loss_is_violation():
    raw = _set().to_dict()
    raw["items"][0]["source_stem"] = "Doc A.pdf"  # from_dict canonicalizes: not equal
    raw["scope"]["source_stems"].append("doc_a_pdf")
    patch = ep.finalize({"evidence_set": raw})
    assert patch["evidence_parity"]["serialization"] == "roundtrip_loss"


def test_roundtrip_invalid_is_violation():
    raw = _set().to_dict()
    raw["items"][0]["extra"] = "x"
    assert ep.finalize({"evidence_set": raw})["evidence_parity"]["serialization"] == "roundtrip_invalid"


def test_payload_source_outside_set_at_finalize(monkeypatch):
    monkeypatch.setattr(llm_cache, "index_version", lambda: "v1")
    raw = _set().to_dict()
    patch = ep.finalize({"evidence_set": raw, "payload": {"answer": "a", "sources": ["zzz"]}})
    assert patch["evidence_parity"] == {"serialization": "payload_source_outside_set",
                                        "index_version": "ok"}


def test_stale_index_version_recorded(monkeypatch):
    version = {"v": "v1"}
    _stub_post_retrieval(monkeypatch)
    _full_env(monkeypatch)
    monkeypatch.setattr(llm_cache, "index_version", lambda: version["v"])

    def _generate(*a, **k):
        version["v"] = "v2"  # an ingest finished while the answer was generated
        return "generated answer"

    g, _ = build(retriever_chunks=_chunks(), summarize=_generate)
    out = run(g, user_state("q", "user-1", *STEMS), thread_id="stale")
    assert out["evidence_parity"]["index_version"] == "stale_index_version"
    assert out["evidence_set"]["index_version"] == "v1"
    assert out["evidence_parity"]["serialization"] == "ok"


def test_unknown_index_version(monkeypatch):
    monkeypatch.setattr(llm_cache, "index_version", lambda: "v1")
    raw = _set(version=None).to_dict()
    assert ep.finalize({"evidence_set": raw})["evidence_parity"]["index_version"] == "index_version_unknown"


# --- contract: index_version ----------------------------------------------------------

def test_index_version_roundtrip_and_old_dict_compat():
    ev = _set()
    data = ev.to_dict()
    assert data["index_version"] == "v1" and data["items"][0]["index_version"] == "v1"
    assert EvidenceSet.from_dict(json.loads(json.dumps(data))) == ev
    assert pickle.loads(pickle.dumps(ev)) == ev
    old = _set(version=None).to_dict()
    assert "index_version" not in old and "index_version" not in old["items"][0]
    loaded = EvidenceSet.from_dict(old)
    assert loaded.index_version is None and loaded.items[0].index_version is None
    assert loaded.to_dict() == old
    # Derived sets keep the version.
    assert ev.reorder_by([1]).index_version == "v1"
    assert ev.then_rerank([1, 0], [0.5, 0.4], "applied").index_version == "v1"


def test_index_version_contract_rejects_bad_values():
    with pytest.raises(ValueError, match="index_version"):
        _set(version=" ")
    item = EvidenceItem("legacy:1", "doc_a", "alpha", None, None, 1, 1, "v0")
    with pytest.raises(ValueError, match="different index version"):
        EvidenceSet(_scope("doc_a"), (item,), "retrieval", None, "v1")
    with pytest.raises(ValueError, match="unexpected fields"):
        EvidenceSet.from_dict({**_set().to_dict(), "extra": 1})


# --- no text in evidence_parity, sticky codes, checkpoint ------------------------------

def test_no_text_in_parity_state_or_logs(monkeypatch, caplog):
    _stub_post_retrieval(monkeypatch, keep=[1, 0])  # force a violation log line too
    secret = [StubChunk("SECRETDOC one", "Doc A.pdf", 1), StubChunk("SECRETDOC two", "doc_b", 2)]
    with caplog.at_level(logging.DEBUG):
        out = _run_full(monkeypatch, chunks=secret, thread="secret")
    blob = json.dumps({"p": out["evidence_parity"], "c": out.get("context_evidence_ids")})
    assert "SECRETDOC" not in blob and "zebra" not in blob
    assert set(out["evidence_parity"].values()) <= ep.CODES
    assert "evidence_parity_violation stage=filter code=filter_reordered" in caplog.text
    parity_lines = [r.getMessage() for r in caplog.records if "evidence_parity" in r.getMessage()]
    assert parity_lines and not any("SECRETDOC" in l or "zebra" in l for l in parity_lines)


def test_codes_are_closed_set_and_sticky():
    with pytest.raises(ValueError):
        ep._record({}, "rerank", "free text from a document")
    parity = ep._record({}, "rerank", "added_item")
    assert ep._record(parity, "rerank", "ok") == {"rerank": "added_item"}


def test_parity_keys_survive_sqlite_checkpoint(monkeypatch, tmp_path):
    """Without the QueryState declarations LangGraph drops the new keys between nodes."""
    _stub_post_retrieval(monkeypatch)
    _full_env(monkeypatch)
    saver = sqlite_saver_from_path(tmp_path / "r305.sqlite")
    monkeypatch.setattr(qg, "sqlite_saver_from_path", lambda path: saver)
    g, _ = build(retriever_chunks=_chunks())
    cfg = {"configurable": {"thread_id": "r305-ck"}}
    out = g.invoke(user_state("q", "user-1", *STEMS), config=cfg)
    saved = g.get_state(cfg).values
    assert saved["evidence_parity"] == out["evidence_parity"] == _ALL_OK
    assert saved["context_evidence_ids"] == out["context_evidence_ids"]


def test_hitl_resume_keeps_parity(monkeypatch):
    from langgraph.types import Command
    _stub_post_retrieval(monkeypatch)
    _full_env(monkeypatch, HITL_ENABLED="1")
    g, _ = build(retriever_chunks=_chunks())
    cfg = {"configurable": {"thread_id": "r305-hitl"}}
    g.invoke(user_state("q", "user-1", *STEMS), config=cfg)
    assert g.get_state(cfg).next
    out = g.invoke(Command(resume={"action": "approve"}), config=cfg)
    assert out["evidence_parity"] == _ALL_OK


# --- CRAG second pass ---------------------------------------------------------------------

def test_pr3_projection_still_rejects_stale_rerank_scores(monkeypatch):
    """PR-3 behaviour is not changed by this PR: a retrieval-stage projection with legacy
    rerank scores fails (evidence_set None). The graph never reaches that state because
    RewriteQuery clears rerank_scores before the second RetrieveFAISS (next test)."""
    monkeypatch.setenv("RAG_EVIDENCE_SET", "1")
    state = {"authorized_scope": _scope("doc_a").to_dict(), "retrieved_chunks": ["fresh", "more"],
             "retrieved_chunk_ids": [3, 4], "retrieved_stems": ["doc_a", "doc_a"],
             "retrieved_sources": ["doc_a"], "rerank_scores": [0.9, 0.8],
             "rerank_status": "applied"}
    assert HybridRetrieverAdapter.project(state) == {"evidence_set": None}


def test_crag_second_pass_chain_stays_ok(monkeypatch):
    seq = iter(["ambiguous", "correct"])
    _stub_post_retrieval(monkeypatch, conflicts=[], ranked=[(1, 0.9), (0, 0.5)],
                         grade=lambda *a, **k: next(seq))
    out = _run_full(monkeypatch, RERANK_TOP_N="2", thread="crag2")
    assert int(out["rewrite_count"]) == 1
    assert out["evidence_parity"] == _ALL_OK
    assert out["evidence_set"]["stage"] == "filter"


# --- a failing shadow consumer never fails the answer ---------------------------------------

def test_parity_error_keeps_legacy_output(monkeypatch):
    _stub_post_retrieval(monkeypatch)
    ok = _run_full(monkeypatch, thread="pe-ok")
    monkeypatch.setattr(ep, "rerank", lambda *a, **k: (_ for _ in ()).throw(KeyError("boom")))
    broken = _run_full(monkeypatch, thread="pe-broken")
    assert broken["evidence_parity"]["rerank"] == "parity_error"
    assert broken["evidence_parity"]["filter"] == "no_prior_set"
    for key in _LEGACY_KEYS:
        assert broken.get(key) == ok.get(key), key


def test_unknown_stage_is_parity_error():
    patch = ep.run_stage("nope", {}, {})
    assert patch == {"evidence_parity": {"nope": "parity_error"}}


# --- production config keeps both flags off --------------------------------------------------

def test_flags_not_enabled_in_deploy_config():
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    files = [root / name for name in ("render.yaml", "docker-compose.prod.yml", "docker-compose.yml",
                                      ".env.example", ".env.example.aws", "BE/.env.example")]
    checked = 0
    for path in files:
        if not path.exists():
            continue
        checked += 1
        text = path.read_text(encoding="utf-8", errors="replace")
        for flag in ("RAG_EVIDENCE_PARITY", "RAG_EVIDENCE_SET"):
            for line in text.splitlines():
                if flag in line and not line.lstrip().startswith("#"):
                    assert "1" not in line.split(flag, 1)[1], (path.name, flag)
    assert checked
