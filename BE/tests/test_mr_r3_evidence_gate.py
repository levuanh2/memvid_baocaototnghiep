"""Round 3 PR-R3-06 — Evidence Safety Gate.

The gate is a pure provenance/structure check (no model, no network). These tests cover
each status, the precedence order, fail-closed behaviour, the Finalize record, the /query
payload with the flag on, and a byte-identical payload with the flag off.
"""
from __future__ import annotations

import copy
import itertools
import json
import time

import pytest

from app.graphs import evidence_gate as eg
from shared.interfaces.rag import AuthorizedScope, EvidenceItem, EvidenceSet
from tests import _qg_build as qb

SECRET_TEXT = "nội dung mật của tài liệu 42"
SECRET_Q = "câu hỏi riêng tư về lương"


def _scope(user="A", *stems, all_sources=False, protected=True):
    return AuthorizedScope.from_authorized(user if protected else None, list(stems or ("doc_a",)),
                                           all_sources=all_sources, auth_protected=protected)


def _item(cid="legacy:1", stem="doc_a", text=SECRET_TEXT, legacy=1, rank=1):
    return EvidenceItem(cid, stem, text, None, None, legacy, rank)


def _set(scope=None, *items):
    scope = scope or _scope()
    return EvidenceSet(scope, tuple(items or (_item(),)), "retrieval", None)


def _raw_set(scope, items):
    return {"scope": scope.to_dict(), "items": items, "stage": "retrieval", "rerank_status": None}


def _raw_item(cid="legacy:1", stem="doc_a", text=SECRET_TEXT, legacy=1, rank=1):
    return {"chunk_id": cid, "source_stem": stem, "text": text, "retrieval_score": None,
            "rerank_score": None, "legacy_embedding_id": legacy, "rank": rank}


SAME = {"at_retrieval": "v1", "live": "v1"}


# ---- each status -------------------------------------------------------------------------

def test_verified_provenance_when_every_citation_is_an_in_scope_item():
    sc = _scope("A", "doc_a", "Doc B.pdf")
    ev = _set(sc, _item("legacy:1", "doc_a", legacy=1), _item("legacy:2", "Doc B.pdf", legacy=2, rank=2))
    r = eg.evaluate(sc, ev, ["doc_a"], [("doc_a", 1), ("Doc B.pdf", "2"), "legacy:1"], "retrieval",
                    SAME, True)
    assert r.status == eg.VERIFIED_PROVENANCE
    assert set(r.allowed_citations) == {("doc_a", "legacy:1"), ("doc_b_pdf", "legacy:2")}
    assert r.allows("doc_a", 1) and r.allows("Doc B.pdf", "legacy:2") and r.allows(None, 2)
    assert not r.allows("doc_a", 2) and not r.allows("doc_c", 1)


@pytest.mark.parametrize("scope, auth, code", [
    (None, True, "scope_missing"),
    ({"user_id": "A"}, True, "scope_invalid"),
    ("not json", True, "scope_invalid"),
    (_scope("x", "doc_a", protected=False), True, "scope_public_with_auth"),
])
def test_invalid_scope_for_missing_invalid_or_public_scope(scope, auth, code):
    sc = _scope()
    r = eg.evaluate(scope, _set(sc), [], [], "retrieval", SAME, auth)
    assert r.status == eg.INVALID_SCOPE and code in r.reasons and r.allowed_citations == ()


def test_public_scope_is_fine_when_auth_is_off():
    sc = _scope(None, "doc_a", protected=False)
    r = eg.evaluate(sc, _set(sc), ["doc_a"], [("doc_a", 1)], "retrieval", SAME, False)
    assert r.status == eg.VERIFIED_PROVENANCE


def test_invalid_scope_for_evidence_item_outside_scope():
    sc = _scope("A", "doc_a")
    raw = _raw_set(sc, [_raw_item(), _raw_item("legacy:2", "doc_b", legacy=2, rank=2)])
    r = eg.evaluate(sc, raw, [], [], "retrieval", SAME, True)
    assert r.status == eg.INVALID_SCOPE and "evidence_outside_scope" in r.reasons
    assert r.allowed_citations == ()


@pytest.mark.parametrize("sources, cited", [
    (["doc_b"], []),
    ([], [("doc_b", 1)]),
    ([], [("[Nguồn: doc_b", 1)]),
])
def test_invalid_scope_for_cited_source_outside_scope(sources, cited):
    sc = _scope("A", "doc_a")
    r = eg.evaluate(sc, _set(sc), sources, cited, "retrieval", SAME, True)
    assert r.status == eg.INVALID_SCOPE and "cited_source_outside_scope" in r.reasons


def test_invalid_scope_for_evidence_set_of_another_scope_or_user():
    sc, other = _scope("A", "doc_a"), _scope("B", "doc_a")
    r = eg.evaluate(sc, _set(other), [], [], "retrieval", SAME, True)
    assert r.status == eg.INVALID_SCOPE and "evidence_scope_mismatch" in r.reasons
    r = eg.evaluate(sc, _set(sc), [], [], "retrieval", SAME, True, expected_cache_scope="B")
    assert r.status == eg.INVALID_SCOPE and "scope_user_mismatch" in r.reasons


def test_invalid_scope_for_unreadable_item_stem():
    sc = _scope()
    r = eg.evaluate(sc, _raw_set(sc, [{"chunk_id": "x", "text": "t"}]), [], [], "retrieval", SAME, True)
    assert r.status == eg.INVALID_SCOPE and "evidence_unscoped" in r.reasons


@pytest.mark.parametrize("evidence", [None, "empty"])
def test_insufficient_evidence_for_no_or_empty_set(evidence):
    sc = _scope()
    ev = EvidenceSet(sc, (), "retrieval", None) if evidence == "empty" else None
    r = eg.evaluate(sc, ev, [], [], "retrieval", SAME, True)
    assert r.status == eg.INSUFFICIENT_EVIDENCE and "no_evidence" in r.reasons


def test_stale_evidence_on_version_mismatch():
    sc = _scope()
    r = eg.evaluate(sc, _set(sc), ["doc_a"], [("doc_a", 1)], "retrieval",
                    {"at_retrieval": "v1", "live": "v2"}, True)
    assert r.status == eg.STALE_EVIDENCE and "index_version_mismatch" in r.reasons


def test_unknown_versions_cannot_decide_stale():
    sc = _scope()
    r = eg.evaluate(sc, _set(sc), ["doc_a"], [("doc_a", 1)], "retrieval", None, True)
    assert r.status == eg.VERIFIED_PROVENANCE and "index_version_unknown" in r.reasons
    # ... but a cached answer's provenance depends on the index it came from
    r = eg.evaluate(sc, _set(sc), ["doc_a"], [("doc_a", 1)], "cache", {"live": "v2"}, True)
    assert r.status == eg.UNVERIFIED and "index_version_required" in r.reasons


@pytest.mark.parametrize("kwargs, code", [
    (dict(cited=[("doc_a", 99)]), "cited_id_unknown"),
    (dict(cited=[("doc_a", 1)], sources=["doc_c"], scope_stems=("doc_a", "doc_c")), "source_not_in_evidence"),
    (dict(cited=[("doc_c", 1)], scope_stems=("doc_a", "doc_c")), "citation_stem_mismatch"),
    (dict(kind="memory_tree", cited=[]), "memory_summary_without_chunks"),
    (dict(kind="weird_path"), "answer_kind_unknown"),
    (dict(kind="fallback"), "evidence_degraded"),
    (dict(degraded=["evidence_missing_ids"]), "evidence_missing_ids"),
    (dict(degraded=["something_new"]), "evidence_degraded"),
    (dict(text="   "), "evidence_incomplete"),
    (dict(text="[Nguồn: doc_a, đoạn 1]\n"), "evidence_incomplete"),
])
def test_unverified_cases(kwargs, code):
    sc = _scope("A", *kwargs.get("scope_stems", ("doc_a",)))
    ev = _raw_set(sc, [_raw_item(text=kwargs.get("text", SECRET_TEXT))])
    r = eg.evaluate(sc, ev, kwargs.get("sources", []), kwargs.get("cited", [("doc_a", 1)]),
                    kwargs.get("kind", "retrieval"), SAME, True, degraded=kwargs.get("degraded", ()))
    assert r.status == eg.UNVERIFIED and code in r.reasons and r.allowed_citations == ()


def test_memory_tree_answer_with_chunk_provenance_is_verified():
    sc = _scope()
    ev = _set(sc, EvidenceItem("7", "doc_a", "đoạn đã vào prompt", None, None, None, 1))
    r = eg.evaluate(sc, ev, [], [("doc_a", "7")], "memory_tree", SAME, True,
                    basis_sources=["doc_a"])
    assert r.status == eg.VERIFIED_PROVENANCE and "memory_tree_answer" in r.reasons
    # a node summary from another source is a scope breach, not merely unverified
    r = eg.evaluate(sc, ev, [], [("doc_a", "7")], "memory_tree", SAME, True,
                    basis_sources=["doc_b"])
    assert r.status == eg.INVALID_SCOPE


# ---- precedence --------------------------------------------------------------------------

_TRIGGER = {  # status -> a reason code that forces it
    eg.INVALID_SCOPE: "evidence_outside_scope",
    eg.STALE_EVIDENCE: "index_version_mismatch",
    eg.INSUFFICIENT_EVIDENCE: "no_evidence",
    eg.UNVERIFIED: "cited_id_unknown",
}


@pytest.mark.parametrize("n", [1, 2, 3, 4])
def test_precedence_every_combination(n):
    order = list(eg.PRECEDENCE)
    for combo in itertools.combinations(_TRIGGER, n):
        expected = min(combo, key=order.index)
        assert eg._status_for([_TRIGGER[s] for s in combo]) == expected, combo
    assert eg._status_for(["index_version_unknown", "memory_tree_answer"]) == eg.VERIFIED_PROVENANCE


def test_precedence_end_to_end():
    sc = _scope("A", "doc_a")
    stale = {"at_retrieval": "v1", "live": "v2"}
    # out of scope + stale + unknown citation -> INVALID_SCOPE
    raw = _raw_set(sc, [_raw_item(stem="doc_b")])
    assert eg.evaluate(sc, raw, [], [9], "retrieval", stale, True).status == eg.INVALID_SCOPE
    # stale + empty -> STALE_EVIDENCE
    assert eg.evaluate(sc, None, [], [9], "retrieval", stale, True).status == eg.STALE_EVIDENCE
    # empty + unknown citation -> INSUFFICIENT_EVIDENCE
    assert eg.evaluate(sc, None, [], [9], "retrieval", SAME, True).status == eg.INSUFFICIENT_EVIDENCE


def test_unknown_reason_code_forces_invalid_scope():
    assert eg._status_for(["not_a_code"]) == eg.INVALID_SCOPE


def test_stricter_keeps_the_stronger_and_fails_closed_on_corrupt_record():
    ok = eg.GateResult(eg.VERIFIED_PROVENANCE, (), (("doc_a", "legacy:1"),))
    assert eg.stricter(ok, None) is ok
    worse = eg.stricter(ok, {"status": eg.UNVERIFIED, "reasons": ["cited_id_unknown", "x"]})
    assert worse.status == eg.UNVERIFIED and worse.reasons == ("cited_id_unknown",)
    assert worse.allowed_citations == ()
    assert eg.stricter(worse, {"status": eg.VERIFIED_PROVENANCE, "reasons": []}) is worse
    assert eg.stricter(ok, {"status": "OK"}).status == eg.INVALID_SCOPE
    assert eg.stricter(ok, "VERIFIED_PROVENANCE").status == eg.INVALID_SCOPE


# ---- fail closed, determinism, no widening -----------------------------------------------

def test_exception_inside_gate_fails_closed_to_invalid_scope(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError(SECRET_TEXT)
    monkeypatch.setattr(eg, "_evaluate", boom)
    sc = _scope()
    r = eg.evaluate(sc, _set(sc), ["doc_a"], [("doc_a", 1)], "retrieval", SAME, True)
    assert r.status == eg.INVALID_SCOPE and r.reasons == ("gate_error",) and r.allowed_citations == ()
    assert SECRET_TEXT not in json.dumps(r.to_state(), ensure_ascii=False)


def test_bad_argument_types_fail_closed():
    sc = _scope()
    assert eg.evaluate(sc, _set(sc), [], [], "retrieval", SAME, "yes").status == eg.INVALID_SCOPE
    assert eg.evaluate(sc, 42, [], [], "retrieval", SAME, True).status == eg.INSUFFICIENT_EVIDENCE
    assert "evidence_malformed" in eg.evaluate(sc, 42, [], [], "retrieval", SAME, True).reasons


def test_apply_to_payload_withholds_evidence_when_the_gate_raises(monkeypatch):
    monkeypatch.setattr(eg, "evaluate_query_state", lambda *a, **k: 1 / 0)
    payload = {"answer": "a", "chunks": [{"stem": "doc_a", "chunk_id": "1", "snippet": "s"}],
               "sources": ["doc_a"], "evidence": [{"chunk_id": "1"}], "memory_nodes": [{}]}
    r = eg.apply_to_payload(payload, {"runtime_path": "memory_tree"}, auth_enabled=True)
    assert r.status == eg.INVALID_SCOPE
    assert payload == {"answer": "a", "evidence_status": eg.INVALID_SCOPE,
                       "answer_label": eg.MEMORY_TREE_LABEL}


def test_main_wiring_fails_closed_and_still_finishes_the_job(monkeypatch):
    import app.main as be
    assert be._GATE_EVIDENCE_KEYS == eg.EVIDENCE_PAYLOAD_KEYS
    monkeypatch.setenv("RAG_EVIDENCE_GATE", "1")
    monkeypatch.setattr(eg, "apply_to_payload", lambda *a, **k: 1 / 0)
    out = {"payload": {"answer": "a"}, "status_code": 200, "cache_scope": "A",
           "authorized_scope": _scope().to_dict(), "retrieved_chunks": [SECRET_TEXT],
           "retrieved_chunk_ids": [1], "retrieved_stems": ["doc_a"], "retrieved_sources": ["doc_a"]}
    payload = _finalize(be, monkeypatch, out)
    assert payload == {"answer": "a", "evidence_status": eg.INVALID_SCOPE}


def test_deterministic_same_input_same_output():
    sc = _scope("A", "doc_a", "doc_b")
    raw = _raw_set(sc, [_raw_item(), _raw_item("legacy:2", "doc_b", legacy=2, rank=2)])
    args = (sc, raw, ["doc_b", "doc_a"], [("doc_b", 2), 99, ("doc_a", 1)], "retrieval", None, True)
    first = eg.evaluate(*copy.deepcopy(args))
    for _ in range(5):
        assert eg.evaluate(*copy.deepcopy(args)) == first
    assert first.reasons == eg._ordered(first.reasons)  # fixed order, not input order


def test_gate_never_adds_citations_or_widens_scope():
    sc = _scope("A", "doc_a")
    before = sc.to_dict()
    ev = _set(sc, _item())
    for cited in ([("doc_a", 1)], [("doc_a", 1), ("doc_a", 2)], [], [("doc_b", 1)]):
        r = eg.evaluate(sc, ev, [], cited, "retrieval", SAME, True)
        assert set(r.allowed_citations) <= {("doc_a", "legacy:1")}
        assert all(sc.allows(s) for s, _ in r.allowed_citations)
    assert sc.to_dict() == before


def test_apply_to_payload_drops_citations_not_in_evidence():
    state = {"authorized_scope": _scope("A", "doc_a").to_dict(), "cache_scope": "A",
             "retrieved_chunks": [SECRET_TEXT], "retrieved_chunk_ids": [1],
             "retrieved_stems": ["doc_a"], "retrieved_sources": ["doc_a"]}
    payload = {"answer": "a", "sources": ["doc_a"],
               "chunks": [{"stem": "doc_a", "chunk_id": "1", "snippet": "s"},
                          {"stem": "doc_a", "chunk_id": "77", "snippet": "invented"}]}
    r = eg.apply_to_payload(payload, state, auth_enabled=True)
    assert r.status == eg.UNVERIFIED and "cited_id_unknown" in r.reasons
    assert "chunks" not in payload and "sources" not in payload


def test_recorded_state_holds_codes_only():
    sc = _scope("A", "doc_secret")
    raw = _raw_set(sc, [_raw_item(stem="doc_other")])
    r = eg.evaluate(sc, raw, ["doc_other"], [("doc_other", 1)], "retrieval", SAME, True)
    rec = r.to_state()
    assert set(rec) == {"status", "reasons"} and rec["status"] in eg.STATUSES
    assert all(code in eg.REASON_CODES for code in rec["reasons"])
    dumped = json.dumps(rec, ensure_ascii=False)
    for leak in (SECRET_TEXT, "doc_secret", "doc_other", "legacy:1"):
        assert leak not in dumped


# ---- graph wiring ------------------------------------------------------------------------

def _run_graph(monkeypatch, flag, *, memory=None, chunks=None, state_over=None):
    qb.base_env(monkeypatch, RAG_EVIDENCE_GATE=flag)
    build_kw = {}
    if memory is not None:
        build_kw["query_with_memory_tree"] = lambda *a, **k: copy.deepcopy(memory)
    if chunks is None:
        chunks = [qb.StubChunk(SECRET_TEXT, "doc_a", 5)]
    g, _ = qb.build(retriever_chunks=chunks, **build_kw)
    st = qb.user_state(SECRET_Q, "A", "doc_a", use_memory_tree=memory is not None,
                       **(state_over or {}))
    return qb.run(g, st, thread_id=f"t-{flag}-{memory is not None}")


def test_finalize_records_gate_only_when_flag_on(monkeypatch):
    out = _run_graph(monkeypatch, "1")
    assert out["evidence_gate"]["status"] == eg.VERIFIED_PROVENANCE
    dumped = json.dumps(out["evidence_gate"], ensure_ascii=False)
    assert SECRET_TEXT not in dumped and SECRET_Q not in dumped and "doc_a" not in dumped
    off = _run_graph(monkeypatch, "0")
    assert "evidence_gate" not in off
    assert "index_version_at_retrieval" not in off
    # the flag changes nothing else in the state
    gate_keys = ("evidence_gate", "index_version_at_retrieval")
    strip = lambda s: {k: v for k, v in s.items() if k not in gate_keys}  # noqa: E731
    assert strip(out) == strip(off)


def test_finalize_records_insufficient_for_empty_retrieval(monkeypatch):
    out = _run_graph(monkeypatch, "1", chunks=[])
    assert out["runtime_path"] == "retrieval_empty"
    assert out["evidence_gate"]["status"] == eg.INSUFFICIENT_EVIDENCE


MEMORY_RESULT = {
    "answer": "Tài liệu nói về X.",
    "memory_nodes": [{"memory_id": "m1", "summary": "tóm tắt", "source_stem": "doc_a"}],
    "evidence": [{"chunk_id": "7", "stem": "doc_a", "text": SECRET_TEXT}],
    "evidence_chunk_ids": ["7"],
}


def test_memory_tree_answer_is_labelled_and_evidence_shown_with_provenance(monkeypatch):
    import app.main as be
    out = _run_graph(monkeypatch, "1", memory=MEMORY_RESULT)
    assert out["runtime_path"] == "memory_tree"
    assert out["evidence_gate"]["status"] == eg.VERIFIED_PROVENANCE
    payload = _finalize(be, monkeypatch, out)
    assert payload["answer_label"] == "Trả lời dựa trên bản tóm tắt tài liệu"
    assert payload["evidence_status"] == eg.VERIFIED_PROVENANCE
    assert [c["chunk_id"] for c in payload["chunks"]] == ["7"]
    assert payload["evidence_chunk_ids"] == ["7"] and "memory_nodes" not in payload


def test_memory_tree_summary_without_chunks_withholds_evidence(monkeypatch):
    import app.main as be
    mem = {**MEMORY_RESULT, "evidence": [], "evidence_chunk_ids": []}
    out = _run_graph(monkeypatch, "1", memory=mem)
    assert out["evidence_gate"]["status"] == eg.UNVERIFIED
    assert "memory_summary_without_chunks" in out["evidence_gate"]["reasons"]
    payload = _finalize(be, monkeypatch, out)
    assert payload["answer_label"] == eg.MEMORY_TREE_LABEL
    assert payload["evidence_status"] == eg.UNVERIFIED
    for key in eg.EVIDENCE_PAYLOAD_KEYS:
        assert key not in payload


def test_cached_memory_tree_answer_keeps_label_and_withholds_evidence(monkeypatch):
    import app.main as be
    monkeypatch.setenv("RAG_EVIDENCE_GATE", "1")
    state = {"runtime_path": "cache", "authorized_scope": _scope().to_dict(), "cache_scope": "A",
             "evaluation_provenance": {"path": "memory_tree", "chunk_ids": ["7"]},
             "payload": copy.deepcopy(MEMORY_RESULT), "status_code": 200,
             "retrieved_chunks": [], "retrieved_sources": []}
    payload = _finalize(be, monkeypatch, state)
    assert payload["answer_label"] == eg.MEMORY_TREE_LABEL
    assert payload["evidence_status"] == eg.UNVERIFIED
    assert payload["answer"] == MEMORY_RESULT["answer"]
    assert not any(k in payload for k in eg.EVIDENCE_PAYLOAD_KEYS)


def _finalize(be, monkeypatch, out, jid="jgate"):
    monkeypatch.setattr(be, "_jobs_update_job", lambda *a, **k: None, raising=False)
    be.query_jobs[jid] = {"status": "running", "result": None, "error": None}
    try:
        be._finalize_query_job(jid, "", SECRET_Q, out)
        return be.query_jobs[jid]["result"]["payload"]
    finally:
        be.query_jobs.pop(jid, None)


def test_flag_off_payload_is_byte_identical_to_legacy(monkeypatch):
    import app.main as be
    monkeypatch.delenv("RAG_EVIDENCE_GATE", raising=False)
    for out in (_run_graph(monkeypatch, "0"), _run_graph(monkeypatch, "0", memory=MEMORY_RESULT)):
        assert "evidence_gate" not in out
        expected = dict(out["payload"])
        be._attach_evidence(expected, out)  # the pre-PR payload construction
        monkeypatch.delenv("RAG_EVIDENCE_GATE", raising=False)
        got = _finalize(be, monkeypatch, out)
        assert json.dumps(got, ensure_ascii=False).encode() == \
            json.dumps(expected, ensure_ascii=False).encode()
        assert "evidence_status" not in got and "answer_label" not in got


def test_flag_on_invalid_scope_withholds_evidence_in_payload(monkeypatch):
    import app.main as be
    monkeypatch.setenv("RAG_EVIDENCE_GATE", "1")
    out = {"payload": {"answer": "a"}, "status_code": 200, "cache_scope": "A",
           "authorized_scope": _scope("A", "doc_a").to_dict(),
           "retrieved_chunks": [SECRET_TEXT], "retrieved_chunk_ids": [3],
           "retrieved_stems": ["doc_b"], "retrieved_sources": ["doc_b"]}
    payload = _finalize(be, monkeypatch, out)
    assert payload == {"answer": "a", "evidence_status": eg.INVALID_SCOPE}


def test_flag_on_recorded_verdict_wins_when_stricter(monkeypatch):
    import app.main as be
    monkeypatch.setenv("RAG_EVIDENCE_GATE", "1")
    out = _run_graph(monkeypatch, "1")
    out = {**out, "evidence_gate": {"status": eg.STALE_EVIDENCE, "reasons": ["index_version_mismatch"]}}
    payload = _finalize(be, monkeypatch, out)
    assert payload["evidence_status"] == eg.STALE_EVIDENCE and "chunks" not in payload


def test_answer_text_citation_outside_scope_is_invalid(monkeypatch):
    import app.main as be
    out = _run_graph(monkeypatch, "1")
    out["payload"] = {"answer": "Theo [Nguồn: doc_z, đoạn 5] thì ..."}
    payload = _finalize(be, monkeypatch, out)
    assert payload["evidence_status"] == eg.INVALID_SCOPE and "chunks" not in payload


@pytest.mark.parametrize("answer, status, code", [
    ("Theo (Nguồn: doc_a, đoạn 5) thì ...", eg.VERIFIED_PROVENANCE, None),     # prompt's shape
    ("Theo [Nguồn: doc_a, đoạn 5] thì ...", eg.VERIFIED_PROVENANCE, None),     # chunk tag shape
    ("Theo (Nguồn: doc_a, đoạn 6) thì ...", eg.UNVERIFIED, "cited_id_unknown"),  # invented id
    ("Theo (Nguồn: doc_a, đoạn 5-7) thì ...", eg.UNVERIFIED, "citation_unparsed"),
    ("Theo (Nguồn: doc_a) thì ...", eg.UNVERIFIED, "citation_unparsed"),
])
def test_answer_text_citations_are_checked(monkeypatch, answer, status, code):
    import app.main as be
    out = _run_graph(monkeypatch, "1")
    out["payload"] = {"answer": answer}
    out.pop("evidence_gate")
    payload = _finalize(be, monkeypatch, out)
    assert payload["evidence_status"] == status
    if code:
        assert "chunks" not in payload and "sources" not in payload
        r = eg.evaluate_query_state(out, {"answer": answer}, auth_enabled=True)
        assert code in r.reasons
    else:
        assert [c["chunk_id"] for c in payload["chunks"]] == ["5"]
    assert payload["answer"] == answer  # the gate never rewrites the answer text


def test_answer_text_citation_stem_with_comma_is_read():
    sc = _scope("A", "Report, 2024.pdf")
    ev = _set(sc, _item("legacy:3", "Report, 2024.pdf", legacy=3))
    sources, cited, _ = eg.citations_from_payload({}, {"answer": "x (Nguồn: Report, 2024.pdf, đoạn 3)"})
    assert cited == [("Report, 2024.pdf", "3")]
    assert eg.evaluate(sc, ev, sources, cited, "retrieval", SAME, True).status == eg.VERIFIED_PROVENANCE


def test_stale_evidence_when_data_version_moves_during_the_query(monkeypatch):
    """A soft delete while the query runs bumps the cache epoch (PR-R3-07): the version
    read before retrieval no longer matches the live one, so evidence is withheld."""
    import app.main as be
    from app.domains.cache import llm_cache
    versions = iter(["idx#e1"] + ["idx#e2"] * 10)
    monkeypatch.setattr(llm_cache, "data_version", lambda scope="public": next(versions))
    out = _run_graph(monkeypatch, "1")
    assert out["index_version_at_retrieval"] == "idx#e1"
    assert out["evidence_gate"] == {"status": eg.STALE_EVIDENCE,
                                    "reasons": ["index_version_mismatch"]}
    payload = _finalize(be, monkeypatch, out)
    assert payload["evidence_status"] == eg.STALE_EVIDENCE
    assert not any(k in payload for k in eg.EVIDENCE_PAYLOAD_KEYS)
    assert payload["answer"] == "generated answer"


def test_unreadable_live_version_is_not_stale(monkeypatch):
    from app.domains.cache import llm_cache
    versions = iter(["idx#e1"] + [None] * 10)   # None: a data change is in progress
    monkeypatch.setattr(llm_cache, "data_version", lambda scope="public": next(versions))
    out = _run_graph(monkeypatch, "1")
    assert out["evidence_gate"]["status"] == eg.VERIFIED_PROVENANCE
    assert "index_version_unknown" in out["evidence_gate"]["reasons"]


def test_crag_fallback_answer_is_unverified():
    state = {"authorized_scope": _scope("A", "doc_a").to_dict(), "cache_scope": "A",
             "crag_fallback": True, "retrieved_chunks": [SECRET_TEXT],
             "retrieved_chunk_ids": [1], "retrieved_stems": ["doc_a"],
             "retrieved_sources": ["doc_a"]}
    r = eg.evaluate_query_state(state, {"answer": "Xin lỗi"}, auth_enabled=True)
    assert r.status == eg.UNVERIFIED and "evidence_degraded" in r.reasons


def test_follower_served_from_cache_is_gated_only_with_flag(monkeypatch):
    import app.main as be
    cached = {"payload": copy.deepcopy(MEMORY_RESULT), "status": 200,
              "evaluation_provenance": {"path": "memory_tree", "chunk_ids": ["7"]}}
    results = {}
    for flag in ("0", "1"):
        monkeypatch.setenv("RAG_EVIDENCE_GATE", flag)
        monkeypatch.setattr(be, "_jobs_update_job", lambda *a, **k: None, raising=False)
        jid = f"jf{flag}"
        be.query_jobs[jid] = {"status": "running", "result": None, "error": None}
        try:
            be._finalize_from_cache(jid, "", SECRET_Q, copy.deepcopy(cached),
                                    authorized_scope=_scope().to_dict(), cache_scope="A")
            results[flag] = be.query_jobs[jid]["result"]["payload"]
        finally:
            be.query_jobs.pop(jid, None)
    assert json.dumps(results["0"], ensure_ascii=False) == \
        json.dumps(cached["payload"], ensure_ascii=False)
    assert results["1"]["evidence_status"] == eg.UNVERIFIED
    assert results["1"]["answer_label"] == eg.MEMORY_TREE_LABEL
    assert not any(k in results["1"] for k in eg.EVIDENCE_PAYLOAD_KEYS)


def test_module_has_no_network_or_model_imports():
    import ast
    import inspect
    tree = ast.parse(inspect.getsource(eg))
    names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {(n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert names <= {"__future__", "logging", "os", "re", "dataclasses", "typing", "shared"}


def test_flag_default_off(monkeypatch):
    monkeypatch.delenv("RAG_EVIDENCE_GATE", raising=False)
    assert eg.enabled() is False
    for v in ("0", "", "true", "yes", " 1x"):
        monkeypatch.setenv("RAG_EVIDENCE_GATE", v)
        assert eg.enabled() is False
    monkeypatch.setenv("RAG_EVIDENCE_GATE", "1")
    assert eg.enabled() is True


def test_production_config_does_not_enable_the_gate():
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    for name in ("render.yaml", "docker-compose.prod.yml", "BE/.env.example"):
        f = root / name
        if f.exists():
            assert "RAG_EVIDENCE_GATE" not in f.read_text(encoding="utf-8"), name


# ---- Flask route --------------------------------------------------------------------------

def _wait_done(client, job_id):
    for _ in range(200):
        data = client.get(f"/query-status/{job_id}").get_json()
        if data.get("status") in ("done", "error"):
            return data
        time.sleep(0.05)
    raise AssertionError("query job did not finish")


@pytest.mark.parametrize("flag", ["1", "0"])
def test_route_query_payload(client, monkeypatch, flag):
    import app.main as be
    qb.base_env(monkeypatch, RAG_EVIDENCE_GATE=flag)
    graph, _ = qb.build(retriever_chunks=[qb.StubChunk(SECRET_TEXT, "doc_a", 5)])
    monkeypatch.setattr(be, "QUERY_GRAPH", graph)
    monkeypatch.setattr(be, "_reserve_usage_context", lambda *a, **k: None)
    r = client.post("/query", json={"q": "nội dung chính?", "sources": ["doc_a"],
                                    "use_memory_tree": False})
    assert r.status_code == 202
    data = _wait_done(client, r.get_json()["job_id"])
    assert data["status"] == "done", data
    payload = data["result"]["payload"]
    assert payload["answer"] == "generated answer"
    assert payload["chunks"] == [{"stem": "doc_a", "chunk_id": "5", "snippet": SECRET_TEXT}]
    assert payload["sources"] == ["doc_a"]
    if flag == "1":
        assert payload["evidence_status"] == eg.VERIFIED_PROVENANCE
        assert "answer_label" not in payload
    else:
        assert set(payload) == {"answer", "chunks", "sources"}


def test_route_query_payload_flag_on_auth_on_memory_tree(client, monkeypatch):
    import app.main as be
    qb.base_env(monkeypatch, RAG_EVIDENCE_GATE="1", AUTH_PROTECT_APP_APIS="true")
    graph, _ = qb.build(query_with_memory_tree=lambda *a, **k: copy.deepcopy(MEMORY_RESULT))
    monkeypatch.setattr(be, "QUERY_GRAPH", graph)
    monkeypatch.setattr(be, "_reserve_usage_context", lambda *a, **k: None)
    monkeypatch.setattr(be, "_load_source_registry",
                        lambda: {"a": {"source_stem": "doc_a", "user_id": "A"},
                                 "b": {"source_stem": "doc_b", "user_id": "B"}})
    monkeypatch.setattr(be, "_auth_protect_enabled", lambda: True)
    monkeypatch.setattr(be, "_current_user_id", lambda: "A")
    r = client.post("/query", json={"q": "tóm tắt tài liệu này", "sources": ["doc_a"],
                                    "use_memory_tree": True})
    assert r.status_code == 202
    data = _wait_done(client, r.get_json()["job_id"])
    payload = data["result"]["payload"]
    assert payload["evidence_status"] == eg.VERIFIED_PROVENANCE
    assert payload["answer_label"] == eg.MEMORY_TREE_LABEL
    assert [c["chunk_id"] for c in payload["chunks"]] == ["7"]
    assert "memory_nodes" not in payload
