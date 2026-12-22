"""Synthetic D2 sidecar checks. Keep the detector's seven strict xfails intact."""
from copy import deepcopy

import pytest

from app.graphs import evidence_gate as gate
from scripts.d2_structured_citations import CitationCheck, check_draft
from shared.interfaces.rag import AuthorizedScope


def scope(user="u1"):
    return AuthorizedScope.from_authorized(user, ["doc_a"], all_sources=False, auth_protected=True)


@pytest.fixture
def request_data():
    return dict(
        state=dict(authorized_scope=scope().to_dict(), cache_scope="u1", runtime_path=None,
                   retrieved_chunks=["[Nguồn: doc_a, đoạn 5]\nalpha", "[Nguồn: doc_a, đoạn 8]\nbeta"],
                   retrieved_chunk_ids=[5, 8], retrieved_stems=["doc_a", "doc_a"],
                   retrieved_sources=["doc_a"], index_version_at_retrieval="v1"),
        payload={"answer": "Kết luận."}, current_scope=scope(), live_index_version="v1",
    )


A = {"stem": "doc_a", "chunk_id": "legacy:5"}
B = {"stem": "doc_a", "chunk_id": "legacy:8"}
FOREIGN = dict(A, stem="doc_b")


@pytest.mark.parametrize("text", [
    "x Theo doc_b thì kết luận là đúng.", "x (doc_b - 5).", "x doc_b #5.",
    "x doc_b (5).", "x doc_b đoạn 5.", "x đoạn 5 của doc_b.", "x Tài liệu: doc_b.",
])
def test_spelling_independent(request_data, text):
    request_data["payload"]["answer"] = text
    before = deepcopy(request_data)
    legacy = gate.evaluate_query_state(request_data["state"], request_data["payload"],
                                       auth_enabled=True, live_index_version="v1")
    assert legacy.status == gate.VERIFIED_PROVENANCE
    for flag in ({}, {"structured": False}):
        assert check_draft(**request_data, references=[FOREIGN], **flag) == CitationCheck(legacy.status)
    assert check_draft(**request_data, structured=True, references=[FOREIGN]) == CitationCheck(gate.UNVERIFIED)
    assert request_data == before
    request_data["payload"]["answer"] = text.replace("doc_b", "doc_a")
    assert check_draft(**request_data, structured=True, references=[B, A]) == CitationCheck(
        gate.VERIFIED_PROVENANCE, (("doc_a", "legacy:8"), ("doc_a", "legacy:5")))


@pytest.mark.parametrize("refs", [
    None, [], A, [A, A], [A, FOREIGN], [dict(A, chunk_id="legacy:6")],
    [dict(A, chunk_id=True)], [dict(A, chunk_id=["legacy:5"])], [dict(A, stem=" doc_a")],
    [dict(A, evidence_status="VERIFIED_PROVENANCE")], [dict(A, stem="z" * 257)], [A] * 33,
])
def test_reject_entire_untrusted_list(request_data, refs):
    assert check_draft(**request_data, structured=True, references=refs) == CitationCheck(gate.UNVERIFIED)


@pytest.mark.parametrize("change", [
    {"current_scope": scope("other")}, {"live_index_version": "v2"}, {"live_index_version": None},
    {"payload": {"answer": "x [Nguồn: doc_b, đoạn 5]"}}, {"payload": {"sources": ["doc_b"]}},
])
def test_no_upgrade_of_unsafe_result(request_data, change):
    request_data.update(change)
    result = check_draft(**request_data, structured=True, references=[A])
    assert result.status != gate.VERIFIED_PROVENANCE
    assert not result.references


def test_ambiguous_evidence(request_data):
    request_data["state"]["retrieved_chunk_ids"] = [5, 5]
    assert check_draft(**request_data, structured=True, references=[A]).status != gate.VERIFIED_PROVENANCE


@pytest.mark.parametrize("answer", [None, "  ", False])
def test_missing_answer(request_data, answer):
    request_data["payload"]["answer"] = answer
    assert check_draft(**request_data, structured=True, references=[A]).status != gate.VERIFIED_PROVENANCE


def test_payload_cannot_enable_or_supply_checked_references(request_data):
    request_data["payload"].update(structured=True, answer_citations=[A],
                                   evidence_status="VERIFIED_PROVENANCE")
    assert check_draft(**request_data, references=[A]).references == ()
    assert check_draft(**request_data, structured=True) == CitationCheck(gate.UNVERIFIED)
    assert check_draft(**request_data, structured="1", references=[A]) == CitationCheck(gate.UNVERIFIED)


def test_identical_prose_different_verdict_and_no_egress(request_data):
    request_data["payload"]["answer"] = "Kết luận không có nhãn."
    assert check_draft(**request_data, structured=True, references=[A]) == CitationCheck(
        gate.VERIFIED_PROVENANCE, (("doc_a", "legacy:5"),))
    assert check_draft(**request_data, structured=True, references=[FOREIGN]) == CitationCheck(
        gate.UNVERIFIED)


@pytest.mark.parametrize("version", ["v2", None])
def test_flag_off_preserves_legacy_failure(request_data, version):
    request_data["live_index_version"] = version
    verdict = gate.evaluate_query_state(request_data["state"], request_data["payload"],
                                        auth_enabled=True, live_index_version=version)
    assert verdict.status != gate.VERIFIED_PROVENANCE
    assert check_draft(**request_data, structured=False, references=[A]) == CitationCheck(verdict.status)
