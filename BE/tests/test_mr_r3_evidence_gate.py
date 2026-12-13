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


@pytest.fixture(autouse=True)
def _known_data_version(monkeypatch):
    """A readable, stable data version (tests that need another one patch it again).

    With the gate, an unknown version is UNVERIFIED (stale cannot be ruled out), and the
    test env may have Redis configured but unreachable, which makes it unknown."""
    from app.domains.cache import llm_cache
    monkeypatch.setattr(llm_cache, "data_version", lambda scope="public": "idx#e1")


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


@pytest.mark.parametrize("versions", [None, {}, {"at_retrieval": None, "live": "v1"},
                                      {"at_retrieval": "v1", "live": None}])
def test_unknown_versions_are_unverified_never_stale(versions):
    """P2-1: an unknown version (a delete/reindex in progress, Redis down) cannot rule out
    stale evidence, so the evidence is withheld; it is not reported as STALE either."""
    sc = _scope()
    r = eg.evaluate(sc, _set(sc), ["doc_a"], [("doc_a", 1)], "retrieval", versions, True)
    assert r.status == eg.UNVERIFIED and "index_version_unknown" in r.reasons
    assert "index_version_mismatch" not in r.reasons and r.allowed_citations == ()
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
    assert eg._status_for(["memory_tree_answer"]) == eg.VERIFIED_PROVENANCE
    assert eg._status_for(["index_version_unknown", "memory_tree_answer"]) == eg.UNVERIFIED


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
    monkeypatch.setenv("RAG_EVIDENCE_GATE", "1")
    monkeypatch.setattr(eg, "apply_to_payload", lambda *a, **k: 1 / 0)
    out = {"payload": {"answer": "a"}, "status_code": 200, "cache_scope": "A",
           "authorized_scope": _scope().to_dict(), "retrieved_chunks": [SECRET_TEXT],
           "retrieved_chunk_ids": [1], "retrieved_stems": ["doc_a"], "retrieved_sources": ["doc_a"]}
    payload = _finalize(be, monkeypatch, out)
    assert payload == eg.blocked_publication(eg.INVALID_SCOPE)[0]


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
        build_kw.update(_memory_adapters(memory))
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
    # Strict publication doesn't reuse the legacy answer cache.
    gate_keys = ("evidence_gate", "index_version_at_retrieval", "cache_key")
    strip = lambda s: {k: v for k, v in s.items() if k not in gate_keys}  # noqa: E731
    assert strip(out) == strip(off)
    assert out.get("cache_key") is None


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


def _memory_adapters(memory):
    # Separate retrieval candidates from actual generated-result evidence.
    # A model call can use fewer snippets than were candidates for its prompt.
    return {
        "find_memory_candidates": lambda *a, **k: {
            "route": "memory", "query_type": "overview", "top_nodes": copy.deepcopy(memory["memory_nodes"]),
            "evidence_chunks": [{"chunk_id": "7", "source_stem": "doc_a", "text": SECRET_TEXT}],
        },
        "answer_from_memory": lambda *a, **k: copy.deepcopy(memory),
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
    assert "answer" not in payload and "answer_label" not in payload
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
    assert "answer" not in payload and "answer_label" not in payload
    assert payload["evidence_status"] == eg.UNVERIFIED
    assert not any(k in payload for k in eg.EVIDENCE_PAYLOAD_KEYS)


def _finalize(be, monkeypatch, out, jid="jgate"):
    monkeypatch.setattr(be, "_jobs_update_job", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(be, "owned_stems", lambda user_id: {"doc_a"} if user_id else set())
    be.query_jobs[jid] = {"status": "running", "result": None, "error": None}
    try:
        be._finalize_query_job(jid, "", SECRET_Q, out, user_id=out.get("cache_scope"))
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
    assert payload == eg.blocked_publication(eg.INVALID_SCOPE)[0]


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
        assert "answer" not in payload
    else:
        assert [c["chunk_id"] for c in payload["chunks"]] == ["5"]
        assert payload["answer"] == "Theo thì ..."
        assert payload["answer_render_mode"] == "checked_plaintext_v2"
        assert payload["answer_citations"] == [{"stem": "doc_a", "chunk_id": "5"}]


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
    assert "answer" not in payload


@pytest.mark.parametrize("seq", [["idx#e1"] + [None] * 10,   # live unreadable at Finalize
                                 [None] * 11])               # unreadable before retrieval
def test_unreadable_data_version_is_unverified_not_stale(monkeypatch, seq):
    """P2-1: None means a data change is in progress or Redis is down: stale evidence
    cannot be ruled out, so evidence is withheld (UNVERIFIED, index_version_unknown)."""
    import app.main as be
    from app.domains.cache import llm_cache
    versions = iter(seq)
    monkeypatch.setattr(llm_cache, "data_version", lambda scope="public": next(versions))
    out = _run_graph(monkeypatch, "1")
    assert out["evidence_gate"]["status"] == eg.UNVERIFIED
    assert "index_version_unknown" in out["evidence_gate"]["reasons"]
    payload = _finalize(be, monkeypatch, out)
    assert payload["evidence_status"] == eg.UNVERIFIED
    assert not any(k in payload for k in eg.EVIDENCE_PAYLOAD_KEYS)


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
    assert "answer" not in results["1"] and "answer_label" not in results["1"]
    assert not any(k in results["1"] for k in eg.EVIDENCE_PAYLOAD_KEYS)


def test_module_has_no_network_or_model_imports():
    import ast
    import inspect
    tree = ast.parse(inspect.getsource(eg))
    names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {(n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert names <= {"__future__", "functools", "html", "logging", "os", "re", "unicodedata",
                     "dataclasses", "typing", "shared"}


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
    graph, _ = qb.build(**_memory_adapters(MEMORY_RESULT))
    monkeypatch.setattr(be, "QUERY_GRAPH", graph)
    monkeypatch.setattr(be, "_reserve_usage_context", lambda *a, **k: None)
    monkeypatch.setattr(be, "_load_source_registry",
                        lambda: {"a": {"source_stem": "doc_a", "user_id": "A"},
                                 "b": {"source_stem": "doc_b", "user_id": "B"}})
    monkeypatch.setattr(be, "_auth_protect_enabled", lambda: True)
    monkeypatch.setattr(be, "_current_user_id", lambda: "A")
    monkeypatch.setattr(be, "_stem_owner_map", lambda *a, **k: {"doc_a": {"A"}, "doc_b": {"B"}})
    r = client.post("/query", json={"q": "tóm tắt tài liệu này", "sources": ["doc_a"],
                                    "use_memory_tree": True})
    assert r.status_code == 202
    data = _wait_done(client, r.get_json()["job_id"])
    payload = data["result"]["payload"]
    assert payload["evidence_status"] == eg.VERIFIED_PROVENANCE
    assert payload["answer_label"] == eg.MEMORY_TREE_LABEL
    assert [c["chunk_id"] for c in payload["chunks"]] == ["7"]
    assert "memory_nodes" not in payload


# ---- review fixes (PR #311 review: P1-1, P1-2, P2-1..P2-5) --------------------------------
# Every probe from the review (rv311-probes/probe1-5.py) is a regression test below.

import unicodedata  # noqa: E402

_PROBE_SCOPE = AuthorizedScope.from_authorized("u1", ["doc_a"], all_sources=False,
                                               auth_protected=True).to_dict()


def _probe_state(**kw):
    s = {"authorized_scope": _PROBE_SCOPE, "cache_scope": "u1", "runtime_path": None,
         "retrieved_chunks": ["[Nguồn: doc_a, đoạn 5]\nhello world"],
         "retrieved_chunk_ids": [5], "retrieved_stems": ["doc_a"], "retrieved_sources": ["doc_a"],
         "index_version_at_retrieval": "v1"}
    s.update(kw)
    return s


def _probe(answer, **kw):
    p = {"answer": answer, "chunks": [{"stem": "doc_a", "chunk_id": "5", "snippet": "hello"}],
         "sources": ["doc_a"]}
    return eg.evaluate_query_state(_probe_state(**kw), p, auth_enabled=True,
                                   live_index_version="v1")


V, U, I = eg.VERIFIED_PROVENANCE, eg.UNVERIFIED, eg.INVALID_SCOPE
NFD = unicodedata.normalize("NFD", "(Nguồn: doc_b, đoạn 5).")

# probe1: (answer, status, reason code that must be present)
PROBE1 = {
    "plain": ("Câu trả lời (Nguồn: doc_a, đoạn 5).", V, None),
    "invented_id_paren": ("x (Nguồn: doc_a, đoạn 99).", U, "cited_id_unknown"),
    "outscope_paren": ("x (Nguồn: doc_b, đoạn 5).", I, "cited_source_outside_scope"),
    "no_bracket_outscope": ("x Nguồn: doc_b, đoạn 5.", U, "citation_unparsed"),
    "no_bracket_invented": ("x Nguồn: doc_a, đoạn 99.", U, "citation_unparsed"),
    "bullet_no_bracket": ("- ý chính\n- Nguồn: doc_b, đoạn 5\n", U, "citation_unparsed"),
    "NFD": ("x " + NFD, I, "cited_source_outside_scope"),
    "NFD_no_bracket": (unicodedata.normalize("NFD", "x Nguồn: doc_b, đoạn 5."), U,
                       "citation_unparsed"),
    "fullwidth_colon": ("x (Nguồn： doc_b, đoạn 5).", I, "cited_source_outside_scope"),
    "fullwidth_colon_no_bracket": ("x Nguồn： doc_b, đoạn 5.", U, "citation_unparsed"),
    "ratio_colon": ("x (Nguồn\u2236 doc_b, đoạn 5).", U, "citation_unparsed"),
    "fullwidth_parens": ("x （Nguồn: doc_b, đoạn 5）.", I, "cited_source_outside_scope"),
    "no_diacritics": ("x (Nguon: doc_b, doan 5).", U, "citation_unparsed"),
    "english": ("x [Source: doc_b, chunk 5].", U, "citation_unparsed"),
    "english_plural": ("x Sources: doc_b, chunk 5.", U, "citation_unparsed"),
    "curly_brace": ("x {Nguồn: doc_b, đoạn 5}.", U, "citation_unparsed"),
    "angle_bracket": ("x <Nguồn: doc_b, đoạn 5>.", U, "citation_unparsed"),
    "nbsp": ("x (Nguồn:\u00a0doc_b,\u00a0đoạn\u00a05).", I, "cited_source_outside_scope"),
    "zwsp_in_nguon": ("x (Ngu\u200bồn: doc_b, đoạn 5).", I, "cited_source_outside_scope"),
    "zwj_bom_soft_hyphen": ("x (N\u200dgu\ufeffồ\u00adn: doc_b, đoạn 5).", I,
                            "cited_source_outside_scope"),
    "zwsp_no_bracket": ("x Ngu\u200bồn: doc_b, đoạn 5.", U, "citation_unparsed"),
    "variation_selector": ("x Ngu\ufe0fồn: doc_b, đoạn 5.", U, "citation_unparsed"),
    "hangul_filler": ("x (Ngu\u3164ồn: doc_b, đoạn 5).", I, "cited_source_outside_scope"),
    "zwsp_before_digit": ("x (Nguồn: doc_a, đoạn \u200b99).", U, "cited_id_unknown"),
    "upper": ("x (NGUỒN: doc_b, ĐOẠN 5).", I, "cited_source_outside_scope"),
    "upper_no_diacritics": ("x NGUON: doc_b, DOAN 5.", U, "citation_unparsed"),
    "fullwidth_digits": ("x (Nguồn: doc_a, đoạn ９９).", U, "cited_id_unknown"),
    "arabic_indic": ("x (Nguồn: doc_a, đoạn ٩٩).", U, "citation_unparsed"),
    "chunk_label": ("x (Nguồn: doc_a, chunk 99).", U, "citation_unparsed"),
    "multi_in_one": ("x (Nguồn: doc_a, đoạn 5; doc_b, đoạn 6).", U, "citation_unparsed"),
    # canonical-stem policy: the basename is the identity (pinned on purpose)
    "path_traversal_stem": ("x (Nguồn: ../../u2/doc_a, đoạn 5).", V, None),
    "stem_alias_ext": ("x (Nguồn: doc_a.pdf, đoạn 5).", I, "cited_source_outside_scope"),
    "stem_alias_case": ("x (Nguồn: DOC A, đoạn 5).", V, None),
    "legacy_prefix": ("x (Nguồn: doc_a, đoạn legacy:5).", U, "citation_unparsed"),
    # Known limit (documented): a reference without "Nguồn:"/"Source:" is not detected.
    "markdown_link": ("x [doc_b đoạn 5](http://x).", V, None),
    "doan_nfd_only": ("x (Nguồn: doc_b, " + unicodedata.normalize("NFD", "đoạn") + " 5).", I,
                      "cited_source_outside_scope"),
    "nested_bracket_stem": ("x (Nguồn: doc_a (copy), đoạn 5).", U, "citation_unparsed"),
    "square_in_stem": ("x [Nguồn: doc_b [v2], đoạn 5].", U, "citation_unparsed"),
    "valid_then_unparsed": ("x (Nguồn: doc_a, đoạn 5) và Nguồn: doc_b.", U, "citation_unparsed"),
    "two_valid": ("x (Nguồn: doc_a, đoạn 5) [Nguồn: doc_a, đoạn 5]", V, None),
    "empty_colon": ("x (Nguồn:, đoạn 5).", U, "citation_unparsed"),
}


@pytest.mark.parametrize("name", list(PROBE1))
def test_review_probe1_answer_citation_variants(name):
    answer, status, code = PROBE1[name]
    r = _probe(answer)
    assert r.status == status, (name, r.reasons)
    if code:
        assert code in r.reasons
    if status != V:
        assert r.allowed_citations == ()


def test_no_unparsed_mention_is_ever_verified():
    """P1-1 invariant: any nguồn/source mention the strict parser did not consume is
    UNVERIFIED or worse, never VERIFIED_PROVENANCE."""
    for answer, *_ in PROBE1.values():
        parsed, unparsed, _ = eg.scan_answer(answer)
        if unparsed:
            assert _probe(answer).status != V, answer


def test_normalization_helpers():
    assert eg.strip_invisible("a\u200bb\u200c\u200d\ufeff\u00ad\u2060c") == "abc"
    assert eg.fold_for_detection("ĐOẠN Nguồn") == "doan nguon"
    assert eg.fold_for_detection(unicodedata.normalize("NFD", "Nguồn đoạn")) == "nguon doan"
    assert eg.normalize_answer("（Nguồn：") == "(Nguồn:"


def test_review_probe2_forged_duplicate_entry_is_dropped():
    """P2-3: an extra entry naming the same item by id with other text is not shown."""
    p = {"answer": "ok", "chunks": [{"stem": "doc_a", "chunk_id": "5", "snippet": "hello"},
                                    {"stem": "", "chunk_id": "legacy:5", "snippet": "FORGED TEXT"}],
         "sources": ["doc_a", "doc_a"]}
    r = eg.apply_to_payload(p, _probe_state(), auth_enabled=True, live_index_version="v1")
    assert r.status == V
    assert p["chunks"] == [{"stem": "doc_a", "chunk_id": "5", "snippet": "hello"}]
    assert p["sources"] == ["doc_a"]
    assert "FORGED" not in json.dumps(p)


def test_review_probe2_snippet_with_other_text_is_dropped():
    p = {"answer": "ok", "chunks": [{"stem": "doc_a", "chunk_id": "5",
                                     "snippet": "TEXT FROM ANOTHER USER"}]}
    r = eg.apply_to_payload(p, _probe_state(), auth_enabled=True, live_index_version="v1")
    assert r.status == V and "chunks" not in p


@pytest.mark.parametrize("snippet, shown", [
    ("hello world", True),        # equal to the item text without the chunk tag
    ("hello", True),              # prefix
    ("hello w…", True),           # the 600-character cut adds an ellipsis
    ("[Nguồn: doc_a, đoạn 5]\nhello world", True),   # raw item text
    ("hello world and more", False),
    ("world", False),
    (123, False),
])
def test_shown_snippet_must_be_the_item_text(snippet, shown):
    p = {"answer": "ok", "chunks": [{"stem": "doc_a", "chunk_id": "5", "snippet": snippet}]}
    eg.apply_to_payload(p, _probe_state(), auth_enabled=True, live_index_version="v1")
    assert ("chunks" in p) is shown


def test_duplicate_chunk_entries_and_ids_are_deduplicated():
    p = {"answer": "ok",
         "chunks": [{"stem": "doc_a", "chunk_id": "5", "snippet": "hello"},
                    {"stem": "doc_a", "chunk_id": "legacy:5", "snippet": "hello"}],
         "evidence_chunk_ids": ["5", "legacy:5", "5"]}
    eg.apply_to_payload(p, _probe_state(), auth_enabled=True, live_index_version="v1")
    assert [c["chunk_id"] for c in p["chunks"]] == ["5"]
    assert p["evidence_chunk_ids"] == ["5"]


def test_real_attach_evidence_snippets_pass_the_text_binding():
    """The snippets main._attach_evidence builds (tag stripped, 600-char cut) are kept."""
    import app.main as be
    long_text = "[Nguồn: doc_a, đoạn 5]\n" + ("chữ " * 400)
    state = _probe_state(retrieved_chunks=[long_text])
    payload = {"answer": "ok"}
    be._attach_evidence(payload, state)
    assert payload["chunks"][0]["snippet"].endswith("…")
    r = eg.apply_to_payload(payload, state, auth_enabled=True, live_index_version="v1")
    assert r.status == V and len(payload["chunks"]) == 1


def test_review_probe2_memory_tree_cases():
    mt = _probe_state(runtime_path="memory_tree", retrieved_chunks=["mem text"],
                      retrieved_chunk_ids=["7"], retrieved_stems=["doc_a"])
    p = {"answer": "ok", "evidence": [{"chunk_id": "7", "stem": "doc_a", "text": "mem text"}],
         "evidence_chunk_ids": ["7"],
         "memory_nodes": [{"memory_id": "m", "source_stem": "doc_a", "summary": "S"}]}
    r = eg.apply_to_payload(p, mt, auth_enabled=True, live_index_version="v1")
    assert r.status == V and "memory_tree_answer" in r.reasons
    assert sorted(p) == ["answer", "answer_label", "evidence", "evidence_chunk_ids",
                         "evidence_status"]
    p = {"answer": "ok", "evidence": [{"chunk_id": "7", "stem": "doc_a", "text": "mem text"}],
         "evidence_chunk_ids": ["7"], "memory_nodes": [{"memory_id": "m", "summary": "S"}]}
    r = eg.apply_to_payload(p, mt, auth_enabled=True, live_index_version="v1")
    assert r.status == I and "evidence_unscoped" in r.reasons


def test_review_probe2_scope_version_and_record_cases():
    pub = AuthorizedScope.from_authorized(None, [], all_sources=True, auth_protected=False).to_dict()
    st = _probe_state(authorized_scope=pub, cache_scope="public")
    r = eg.evaluate_query_state(st, {"answer": "x"}, auth_enabled=True, live_index_version="v1")
    assert r.status == I and "scope_public_with_auth" in r.reasons
    r = eg.evaluate_query_state(dict(st, retrieved_stems=["anything"]), {"answer": "x"},
                                auth_enabled=False, live_index_version="v1")
    assert r.status == U and "source_not_in_evidence" in r.reasons
    # P2-1: unknown version on either side -> UNVERIFIED, never VERIFIED or STALE
    for state, live in ((_probe_state(index_version_at_retrieval=None), "v2"),
                        (_probe_state(), None)):
        r = eg.evaluate_query_state(state, {"answer": "x"}, auth_enabled=True,
                                    live_index_version=live)
        assert r.status == U and r.reasons == ("index_version_unknown",)
    r = eg.evaluate_query_state(_probe_state(), {"answer": "x"}, auth_enabled=True,
                                live_index_version=lambda: 1 / 0)
    assert r.status == I and r.reasons == ("gate_error",)
    r = eg.apply_to_payload({"answer": "x", "chunks": [{"stem": "doc_a", "chunk_id": "5"}]},
                            _probe_state(evidence_gate={"status": V, "reasons": ["bogus"]}),
                            auth_enabled=True, live_index_version="v1")
    assert r.status == V  # unknown recorded reasons are dropped, never trusted
    r = eg.apply_to_payload({"answer": "x"}, _probe_state(evidence_gate="garbage"),
                            auth_enabled=True, live_index_version="v1")
    assert r.status == I
    assert eg.evaluate(_PROBE_SCOPE, None, auth_enabled="yes").status == I
    s = AuthorizedScope.from_authorized("u1", ["doc_a"], all_sources=False, auth_protected=True)
    object.__setattr__(s, "all_sources", True)
    object.__setattr__(s, "auth_protected", False)
    assert eg.evaluate(s, {"scope": None, "items": [{"chunk_id": "c", "source_stem": "zzz",
                                                      "text": "t"}]}, auth_enabled=True).status == I


@pytest.mark.parametrize("text", ["[Nguồn: doc_a, đoạn 5]\n   ", "[Nguồn: doc_a, đoạn 5]\n\u200b",
                                  "\u200b\u200c\ufeff"])
def test_review_probe2_text_only_tag_or_invisible_is_incomplete(text):
    r = eg.evaluate_query_state(_probe_state(retrieved_chunks=[text]), {"answer": "x"},
                                auth_enabled=True, live_index_version="v1")
    assert r.status == U and "evidence_incomplete" in r.reasons


def test_review_probe2_determinism_crag_and_cache_cases():
    runs = {(r.status, r.reasons, r.allowed_citations) for r in
            (eg.evaluate_query_state(_probe_state(), {"answer": "x (Nguồn: doc_a, đoạn 5)"},
                                     auth_enabled=True, live_index_version="v1")
             for _ in range(50))}
    assert len(runs) == 1
    r = eg.evaluate_query_state(_probe_state(crag_fallback=True), {"answer": "x"},
                                auth_enabled=True, live_index_version="v1")
    assert r.status == U and "evidence_degraded" in r.reasons
    r = eg.evaluate_query_state(_probe_state(runtime_path="cache", index_version_at_retrieval=None),
                                {"answer": "x"}, auth_enabled=True, live_index_version="v1")
    assert r.status == U and "index_version_required" in r.reasons
    r = eg.evaluate_query_state(_probe_state(runtime_path="cache"), {"answer": "x"},
                                auth_enabled=True, live_index_version="v1")
    assert r.status == V


@pytest.mark.parametrize("flag", ["0", "1"])
@pytest.mark.parametrize("answer", ["ok", 123, ["x"], True, {"a": 1}])
def test_review_probe3_follower_non_string_cached_answer(monkeypatch, flag, answer):
    """P2-2: flag off is byte-identical for any cached answer (the gate never reads it);
    flag on never raises and withholds evidence for a non-str answer."""
    import app.main as be
    monkeypatch.setenv("RAG_EVIDENCE_GATE", flag)
    monkeypatch.setattr(be, "_jobs_update_job", lambda *a, **k: None, raising=False)
    cached = {"payload": {"answer": answer, "chunks": [{"stem": "doc_a", "chunk_id": "5"}]},
              "status": 200}
    jid = f"jsf-{flag}"
    be.query_jobs[jid] = {"status": "running", "result": None, "error": None}
    try:
        be._finalize_from_cache(jid, "", SECRET_Q, copy.deepcopy(cached),
                                authorized_scope=_scope().to_dict(), cache_scope="A")
        job = be.query_jobs[jid]
    finally:
        be.query_jobs.pop(jid, None)
    assert job["status"] == "done"
    got = job["result"]["payload"]
    if flag == "0":
        assert json.dumps(got, sort_keys=True).encode() == \
            json.dumps(cached["payload"], sort_keys=True).encode()
    else:
        assert got["evidence_status"] == U and "chunks" not in got


def test_flag_off_follower_never_reads_the_cached_answer(monkeypatch):
    import app.main as be
    monkeypatch.delenv("RAG_EVIDENCE_GATE", raising=False)
    monkeypatch.setattr(be, "_publish_query_answer", lambda *a, **k: 1 / 0)
    monkeypatch.setattr(be, "_jobs_update_job", lambda *a, **k: None, raising=False)
    be.query_jobs["jsf-off"] = {"status": "running", "result": None, "error": None}
    try:
        be._finalize_from_cache("jsf-off", "", SECRET_Q, {"payload": {"answer": 5}, "status": 200})
        assert be.query_jobs["jsf-off"]["result"]["payload"] == {"answer": 5}
    finally:
        be.query_jobs.pop("jsf-off", None)


@pytest.mark.parametrize("make", [
    lambda n: "(Nguồn:" * n,
    lambda n: "(Nguồn: " + ", " * n + "x",
    lambda n: "(Nguồn: " + " ,đoạn 1" * n,
    lambda n: ("(Nguồn: a" + " " * 1000 + ",") * max(1, n // 1000),
    lambda n: ("(Nguồn:a," + " " * 250) * max(1, n // 250),
    lambda n: unicodedata.normalize("NFD", "(Nguồn: đoạn ") * max(1, n // 4),
    lambda n: "(Ngu\u200bồn:\u200b" * n,
])
def test_review_probe4_5_scan_is_linear(make):
    """P1-2: adversarial answers at and beyond the scan cap finish fast. Measured locally
    ~0.15 s at the 200 000-char cap; the bound is generous to avoid flakiness."""
    for n in (1_000, 25_000, 150_000):   # 150 000 x 7 chars ~ 1 MB: beyond the cap
        text = make(n)
        t = time.perf_counter()
        _, unparsed, too_long = eg.scan_answer(text)
        r = _probe(text)
        assert time.perf_counter() - t < 2.0, (n, len(text))
        assert r.status != V
        assert too_long == (len(text) > eg.ANSWER_SCAN_MAX_CHARS
                            or len(eg.normalize_answer(text)) > eg.ANSWER_SCAN_MAX_CHARS)


def test_one_megabyte_answer_is_too_long_for_the_gate():
    text = "(Nguồn:" * 150_000
    assert len(text.encode("utf-8")) > 1_000_000
    t = time.perf_counter()
    r = _probe(text)
    assert time.perf_counter() - t < 1.0
    assert r.status == U and "answer_too_long_for_gate" in r.reasons
    # a long answer with no citation at all is still not scanned (fail safe)
    r = _probe("a" * (eg.ANSWER_SCAN_MAX_CHARS + 1))
    assert r.status == U and r.reasons == ("answer_too_long_for_gate",)
    r = _probe("a" * eg.ANSWER_SCAN_MAX_CHARS)
    assert r.status == V


def test_answer_scan_does_not_cache_full_answer_text():
    answer = "Theo (Nguồn: doc_a, đoạn 5) thì …"
    assert eg.scan_answer(answer) == ((("doc_a", "5"),), False, False)
    assert not hasattr(eg._split_answer, "cache_info")


def test_gate_filters_evidence_when_payload_has_no_answer(monkeypatch):
    """P2-4: with the flag on, a payload without an answer still goes through the gate:
    evidence keys are withheld (answer_missing) and the error is kept."""
    import app.main as be
    monkeypatch.setenv("RAG_EVIDENCE_GATE", "1")
    out = {"payload": {"error": "Lỗi sinh câu trả lời",
                       "chunks": [{"stem": "doc_a", "chunk_id": "5", "snippet": SECRET_TEXT}],
                       "sources": ["doc_a"], "memory_nodes": [{"source_stem": "doc_a"}]},
           "status_code": 500, "cache_scope": "A", "authorized_scope": _scope().to_dict(),
           "retrieved_chunks": [SECRET_TEXT], "retrieved_chunk_ids": [5],
           "retrieved_stems": ["doc_a"], "retrieved_sources": ["doc_a"],
           "index_version_at_retrieval": "idx#e1"}
    payload = _finalize(be, monkeypatch, out)
    assert payload == eg.blocked_publication(eg.UNVERIFIED)[0]
    r = eg.apply_to_payload({"answer": "\u200b ", "chunks": []}, _probe_state(),
                            auth_enabled=True, live_index_version="v1")
    assert r.status == U and "answer_missing" in r.reasons
    # flag off: untouched
    monkeypatch.delenv("RAG_EVIDENCE_GATE")
    payload = _finalize(be, monkeypatch, copy.deepcopy(out))
    assert payload == out["payload"]


def test_evidence_set_index_version_from_pr310_does_not_make_every_answer_stale(monkeypatch):
    """Merge with PR-R3-05: its evidence_set.index_version is llm_cache.index_version (no
    epoch), a different token from data_version. The gate compares only its own token."""
    out = _run_graph(monkeypatch, "1")
    out_ev = {**out, "evidence_set": {"index_version": "123-456", "items": [], "scope": None,
                                      "stage": "retrieval", "rerank_status": None}}
    r = eg.evaluate_query_state(out_ev, out["payload"], auth_enabled=True,
                                live_index_version="idx#e1")
    assert r.status == V and "index_version_mismatch" not in r.reasons
    qb.base_env(monkeypatch, RAG_EVIDENCE_GATE="1", RAG_EVIDENCE_SET="1", RAG_EVIDENCE_PARITY="1")
    g, _ = qb.build(retriever_chunks=[qb.StubChunk(SECRET_TEXT, "doc_a", 5)])
    full = qb.run(g, qb.user_state(SECRET_Q, "A", "doc_a", use_memory_tree=False),
                  thread_id="t-310")
    assert isinstance(full.get("evidence_set"), dict) and full["evidence_set"].get("index_version")
    assert full["evidence_set"]["index_version"] != full["index_version_at_retrieval"]
    assert full["evidence_gate"]["status"] == V, full["evidence_gate"]


@pytest.mark.parametrize("status,expected", [(eg.INVALID_SCOPE, 403), (eg.STALE_EVIDENCE, 409),
                                            (eg.INSUFFICIENT_EVIDENCE, 200), (eg.UNVERIFIED, 422)])
def test_publication_replaces_unreleased_answers_and_skips_both_history_sinks(monkeypatch, status, expected):
    import app.main as be
    from app.domains.jobs import sessions_store

    out = _run_graph(monkeypatch, "1")
    answer = out["payload"]["answer"]
    out["evidence_gate"] = {"status": status, "reasons": []}
    writes = []
    monkeypatch.setattr(sessions_store, "append_messages", lambda *a, **k: writes.append(a))
    monkeypatch.setattr(be, "_save_conversation_turns", lambda *a, **k: writes.append(a))
    monkeypatch.setattr(be, "_jobs_update_job", lambda *a, **k: writes.append(k["result"]))
    monkeypatch.setattr(be, "owned_stems", lambda user_id: {"doc_a"})
    be._finalize_query_job("publication-matrix", "session", SECRET_Q, out, user_id="A")
    assert len(writes) == 1  # only the job result, not a conversation write
    result = writes[0]
    assert result["status"] == expected
    assert result["payload"] == eg.blocked_publication(status)[0]
    assert answer not in json.dumps(result)


def test_publication_fault_has_no_generated_payload(monkeypatch):
    import app.main as be

    out = _run_graph(monkeypatch, "1")
    monkeypatch.setattr(eg, "publishable_payload", lambda *a, **k: 1 / 0)
    assert _finalize(be, monkeypatch, out) == eg.blocked_publication(eg.INVALID_SCOPE)[0]


def test_verified_graph_uses_non_streaming_provider_and_skips_legacy_answer_cache(monkeypatch):
    from app.domains.summary import qa_chain

    qb.base_env(monkeypatch, RAG_EVIDENCE_GATE="1", USE_LC_QA_CHAIN="1", QUERY_STREAM_TOKENS="1")
    calls = []
    monkeypatch.setattr(qa_chain, "answer_with_document_context",
                        lambda *a, **k: calls.append("invoke") or "checked fixture answer")
    monkeypatch.setattr(qa_chain, "answer_with_document_context_stream",
                        lambda *a, **k: calls.append("stream") or iter(["fixture delta"]))
    g, _ = qb.build(
        retriever_chunks=[qb.StubChunk(SECRET_TEXT, "doc_a", 5)],
        get_cached=lambda *a, **k: calls.append("cache-read"),
        set_cached=lambda *a, **k: calls.append("cache-write"),
        token_sink=lambda *a, **k: calls.append("token"),
    )
    out = qb.run(g, qb.user_state(SECRET_Q, "A", "doc_a"), thread_id="publication-buffer")
    assert out["payload"]["answer"] == "checked fixture answer"
    assert out["evidence_gate"]["status"] == eg.VERIFIED_PROVENANCE
    assert calls == ["invoke"]


def test_single_flight_declines_cache_reuse_in_verification_mode(monkeypatch):
    import app.main as be

    monkeypatch.setenv("RAG_EVIDENCE_GATE", "1")
    # Short circuit, including if coalescing's backing service could not be inspected.
    monkeypatch.setattr(be, "_sf_enabled", lambda: pytest.fail("consulted legacy coalescer"))
    result = be._single_flight_try("publication-sf", "question", ["doc_a"], False, None, None, "session")
    assert result == {"served": False, "lock": None}


def test_poll_rechecks_approved_answer_freshness_and_scope(monkeypatch):
    import app.main as be

    out = _run_graph(monkeypatch, "1")
    current_stems = {"doc_a"}
    monkeypatch.setattr(be, "owned_stems", lambda user_id: current_stems)
    projected = be._publish_query_answer(out["payload"], out, user_id="A")
    first = be._query_delivery_result(projected, "A")
    assert first["payload"]["answer"]
    assert "_publication" not in first
    monkeypatch.setattr(be, "_gate_live_data_version", lambda _: "idx#e2")
    stale = be._query_delivery_result(projected, "A")
    assert stale["status"] == 409 and "answer" not in stale["payload"]
    current_stems.clear()
    revoked = be._query_delivery_result(projected, "A")
    assert revoked["status"] == 403 and "answer" not in revoked["payload"]


def test_status_only_sse_never_serializes_legacy_token_or_answer(client, monkeypatch):
    import app.main as be
    from app.domains.jobs import jobs_store

    monkeypatch.setenv("RAG_EVIDENCE_GATE", "1")
    monkeypatch.setattr(be, "_auth_protect_enabled", lambda: False)
    monkeypatch.setenv("USE_SQLITE_JOBS", "1")
    row = {"job_type": "query", "status": "done", "token_buffer": "fixture buffered delta",
           "result": {"payload": {"answer": "legacy fixture answer"}, "status": 200}}
    monkeypatch.setattr(jobs_store, "get_job", lambda _: row)
    monkeypatch.setattr(be, "_run_jobs_maintenance", lambda: None)
    response = client.get("/query-stream/publication-legacy")
    body = response.get_data(as_text=True)
    assert response.status_code == 200
    assert '"type": "status"' in body and eg.UNVERIFIED in body
    assert '"type": "token"' not in body and "fixture" not in body
    for url in ("/query-status/publication-legacy", "/api/jobs/publication-legacy"):
        poll = client.get(url).get_json()
        assert poll["result"]["payload"]["evidence_status"] == eg.UNVERIFIED
        assert "answer" not in poll["result"]["payload"]


def test_verified_hitl_preview_is_not_history_until_resume(client, monkeypatch):
    import app.main as be
    from app.domains.jobs import sessions_store

    qb.base_env(monkeypatch, RAG_EVIDENCE_GATE="1", HITL_ENABLED="1")
    graph, _ = qb.build(retriever_chunks=[qb.StubChunk(SECRET_TEXT, "doc_a", 5)])
    monkeypatch.setattr(be, "QUERY_GRAPH", graph)
    monkeypatch.setattr(be, "_reserve_usage_context", lambda *a, **k: None)
    history = []
    monkeypatch.setattr(sessions_store, "append_messages", lambda sid, msgs, **k: history.append(msgs))
    start = client.post("/query", json={"q": "nội dung chính?", "sources": ["doc_a"],
                                        "use_memory_tree": False})
    assert start.status_code == 202
    job_id = start.get_json()["job_id"]
    for _ in range(200):
        data = client.get(f"/query-status/{job_id}").get_json()
        if data.get("status") in ("interrupted", "done", "error"):
            break
        time.sleep(0.025)
    assert data["status"] == "interrupted", data
    assert data["result"]["payload"]["review"]["answer"] == "generated answer"
    assert data["result"]["payload"]["evidence_status"] == eg.VERIFIED_PROVENANCE
    assert not history
    resumed = client.post(f"/query-resume/{job_id}", json={"action": "approve"})
    assert resumed.status_code == 202, resumed.get_json()
    data = _wait_done(client, job_id)
    assert data["result"]["payload"]["answer"] == "generated answer"
    deadline = time.monotonic() + 2
    while not history and time.monotonic() < deadline:
        time.sleep(0.025)
    assert history and history[0][-1]["content"] == "generated answer"


def test_citation_publication_persists_canonical_plain_prose_and_metadata(monkeypatch):
    import app.main as be
    from app.domains.jobs import sessions_store

    out = _run_graph(monkeypatch, "1")
    out["payload"] = {"answer": "Nội dung đã đối chiếu [Nguồn: doc_a, đoạn 5]."}
    history, jobs = [], []
    monkeypatch.setattr(sessions_store, "append_messages", lambda sid, msgs, **kw: history.extend(msgs))
    monkeypatch.setattr(be, "_jobs_update_job", lambda *a, **kw: jobs.append(kw["result"]))
    monkeypatch.setattr(be, "owned_stems", lambda user_id: {"doc_a"})
    be._finalize_query_job("checked-citation", "session", SECRET_Q, out, user_id="A")
    result = be._query_delivery_result(jobs[0], "A")["payload"]
    assert result["answer"] == history[-1]["content"] == "Nội dung đã đối chiếu."
    assert result["answer_citations"] == [{"stem": "doc_a", "chunk_id": "5"}]
    assert result["answer_render_mode"] == "checked_plaintext_v2"


def test_inert_markdown_is_published_literally_without_chips(monkeypatch):
    import app.main as be

    out = _run_graph(monkeypatch, "1")
    out["payload"] = {"answer": "**Một dòng** định dạng: x = 2^3 | `mã` (Nguồn: doc_a, đoạn 5)."}
    result = _finalize(be, monkeypatch, out)
    assert result["answer"] == "**Một dòng** định dạng: x = 2^3 | `mã`."
    assert result["answer_citations"] == [{"stem": "doc_a", "chunk_id": "5"}]


@pytest.mark.parametrize("answer", [
    "Một [liên kết](https://x) ngoài hợp đồng",
    "Một ![ảnh](https://x) ngoài hợp đồng",
    "Một <b>thẻ</b> ngoài hợp đồng",
    "Một &#91;thực thể&#93; ngoài hợp đồng",
    "Một <https://x> ngoài hợp đồng",
    "Một {khối} ngoài hợp đồng",
    "Một \\[ký tự thoát\\] ngoài hợp đồng",
    "Một #cite:doc_a:5 ngoài hợp đồng",
])
def test_unsupported_format_withholds_checked_answer_without_chips(monkeypatch, answer):
    import app.main as be

    out = _run_graph(monkeypatch, "1")
    out["payload"] = {"answer": answer}
    result = _finalize(be, monkeypatch, out)
    assert result == eg.blocked_publication(eg.UNVERIFIED)[0]


def test_old_release_marker_cannot_publish_in_current_verification_mode(monkeypatch):
    import app.main as be

    monkeypatch.setenv("RAG_EVIDENCE_GATE", "1")
    old = {"payload": {"answer": "Historical fixture answer"}, "status": 200,
           "_publication": {"contract": "evidence-publication-v1"}}
    assert be._query_delivery_result(old, "A")["payload"] == eg.blocked_publication(eg.UNVERIFIED)[0]


def test_chunk_display_normalizes_only_bounded_supported_prefix():
    body = "Đoạn có dấu, không thay đổi."
    assert eg.strip_chunk_citation_prefix("[Nguồn: Doc, name, đoạn 5]\n" + body) == "\n" + body
    assert eg.strip_chunk_citation_prefix(body) == body
    spaced = " " * 100 + "[Nguồn: Doc, name, đoạn 5]\n" + body
    assert eg.strip_chunk_citation_prefix(spaced) == spaced


def test_checked_plain_prose_preserves_ordinary_math_notation(monkeypatch):
    import app.main as be

    out = _run_graph(monkeypatch, "1")
    out["payload"] = {"answer": "Diện tích là 10² m² [Nguồn: doc_a, đoạn 5]."}
    result = _finalize(be, monkeypatch, out)
    assert result["answer"] == "Diện tích là 10² m²."
    assert result["answer_citations"] == [{"stem": "doc_a", "chunk_id": "5"}]
