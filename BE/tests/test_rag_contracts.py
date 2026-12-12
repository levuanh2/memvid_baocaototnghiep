"""Contract tests for the three Round 2 RAG value types."""
from __future__ import annotations

import json
from dataclasses import FrozenInstanceError, replace

import pytest

from shared.interfaces.rag import AuthorizedScope, EvidenceItem, EvidenceSet


def scope(stems=("First.pdf", "Second.pdf"), *, all_sources=False, auth=False, user_id=None):
    return AuthorizedScope.from_authorized(
        user_id, stems, all_sources=all_sources, auth_protected=auth)


def item(number: int, stem: str = "First.pdf", **overrides) -> EvidenceItem:
    fields = {"chunk_id": f"chunk-{number}", "source_stem": stem, "text": f"text {number}",
              "retrieval_score": 0.2, "rerank_score": None,
              "legacy_embedding_id": number, "rank": number}
    fields.update(overrides)
    return EvidenceItem(**fields)


def test_scope_factory_and_direct_constructor_guard():
    with pytest.raises((TypeError, ValueError)):
        AuthorizedScope(None, ("first_pdf",), False, False, "public")
    authorized = scope()
    assert authorized.source_stems == ("first_pdf", "second_pdf")
    assert authorized.allows("folder/First.pdf")
    with pytest.raises(FrozenInstanceError):
        authorized.cache_scope = "changed"
    with pytest.raises(ValueError):
        replace(authorized, source_stems=("other_pdf",))


def test_scope_empty_and_all_sources_are_explicit():
    assert not scope((), all_sources=False).allows("anything")
    assert scope((), all_sources=True).allows("anything")
    owned = scope(("First.pdf",), all_sources=True, auth=True, user_id="u1")
    assert owned.allows("First.pdf")
    assert not owned.allows("Second.pdf")  # auth all_sources means listed owned stems


def test_auth_protected_requires_user_and_nonpublic_cache():
    with pytest.raises(ValueError):
        scope(auth=True)
    with pytest.raises(ValueError):
        AuthorizedScope.from_authorized("u1", ("First.pdf",), all_sources=False,
                                        auth_protected=True, cache_scope="public")
    assert scope(auth=True, user_id="u1").cache_scope != "public"


def test_scope_json_roundtrip_revalidates():
    original = scope(auth=True, user_id="u1")
    assert AuthorizedScope.from_json(original.to_json()) == original
    assert json.dumps(original.to_dict())
    bad = original.to_dict() | {"cache_scope": "public"}
    with pytest.raises(ValueError):
        AuthorizedScope.from_json(json.dumps(bad))
    with pytest.raises(ValueError):
        AuthorizedScope.from_json(json.dumps(bad | {"auth_protected": False}))


def test_evidence_item_validation_and_json():
    assert item(1).source_stem == "first_pdf"
    assert json.dumps(item(1).to_dict())
    for changes in ({"chunk_id": ""}, {"source_stem": ""},
                    {"retrieval_score": float("nan")}, {"retrieval_score": float("inf")},
                    {"rerank_score": -0.01}, {"rerank_score": 1.01},
                    {"rerank_score": float("nan")}):
        with pytest.raises((TypeError, ValueError)):
            item(1, **changes)


def test_evidence_set_rejects_out_of_scope_and_duplicate_ids():
    with pytest.raises(ValueError):
        EvidenceSet(scope(), (item(1, "Other.pdf"),), "retrieval", None)
    with pytest.raises(ValueError):
        EvidenceSet(scope(), (item(1), item(1)), "retrieval", None)


def test_rerank_reorders_cuts_and_cannot_add_or_change_items():
    original = EvidenceSet(scope(), (item(1), item(2), item(3)), "retrieval", None)
    ranked = original.then_rerank([2, 0], [0.9, 0.3], "applied")
    assert [x.chunk_id for x in ranked.items] == ["chunk-3", "chunk-1"]
    assert [x.rank for x in ranked.items] == [1, 2]
    assert [x.rerank_score for x in ranked.items] == [0.9, 0.3]
    assert original.items[0].rerank_score is None
    for indices in ([0, 0], [3], [-1], [0, item(4)], [replace(item(1), text="changed")]):
        with pytest.raises((TypeError, ValueError)):
            original.then_rerank(indices, None, "fallback")
    with pytest.raises(ValueError):
        original.then_rerank([0], [0.2], "fallback")
    with pytest.raises(ValueError):
        original.then_rerank([0], [0.2, 0.3], "applied")
    reordered = original.reorder_by([1, 0])
    assert reordered.items[0].chunk_id == original.items[1].chunk_id
    assert reordered.items[0].text == original.items[1].text
    assert reordered.items[0].rank == 1


def test_legacy_projection_roundtrip_two_documents_six_chunks():
    items = tuple(item(i, "First.pdf" if i <= 3 else "Second.pdf") for i in range(1, 7))
    original = EvidenceSet(scope(), items, "retrieval", None)
    legacy = original.to_legacy_lists()
    assert len(legacy["retrieved_chunks"]) == len(legacy["retrieved_chunk_ids"]) == 6
    assert len(legacy["retrieved_stems"]) == 6
    assert legacy["rerank_scores"] == []
    assert legacy["retrieved_sources"] == ["first_pdf", "second_pdf"]
    rebuilt = EvidenceSet.from_legacy_lists(scope(), legacy)
    assert rebuilt.to_legacy_lists() == legacy
    assert json.dumps(original.to_dict())
    with pytest.raises(ValueError):
        EvidenceSet.from_legacy_lists(scope(), legacy | {"retrieved_stems": ["first_pdf"]})
    with pytest.raises(ValueError):
        EvidenceSet.from_legacy_lists(scope(), legacy | {"retrieved_sources": ["second_pdf", "first_pdf"]})


def test_legacy_applied_scores_and_fallback_semantics():
    original = EvidenceSet(scope(), (item(1), item(2)), "retrieval", None)
    ranked = original.then_rerank([1, 0], [0.8, 0.2], "applied")
    legacy = ranked.to_legacy_lists()
    assert legacy["rerank_scores"] == [0.8, 0.2]
    assert EvidenceSet.from_legacy_lists(scope(), legacy | {"rerank_status": "applied"}).to_legacy_lists() == legacy
    with pytest.raises(ValueError):
        EvidenceSet.from_legacy_lists(scope(), legacy | {"rerank_status": "fallback"})
