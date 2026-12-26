"""S5 tests derived from the five #325 SEC-04 strict xfails.

Use only local synthetic scopes and stubbed adapters against the compiled graph.
The registry read and identity-bound retriever are injected here; this is not
evidence of hosted behavior or of route admission, delivery, or revocation.
Gate-off is only a positive controlled S5 identity/projection fixture. Gate-on
withholds even valid bound evidence until S6 supplies public-store freshness
and egress contracts; registry generation is not a shared index version token.
"""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.domains.auth import query_scope as qs
from app.domains.documents.public_registry import DENIED, PublicDocument, PublicSnapshot
from shared.interfaces.rag import AuthorizedScope
from tests import _qg_build as qb

PUBLIC_DOC = "public_handbook"
OTHER_DOC = "other_fixture"
DOC_ID = "aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa"
OTHER_ID = "bbbbbbbb-2222-4222-8222-bbbbbbbbbbbb"
REV = 3
GEN = 7
DOC = PublicDocument(DOC_ID, REV, PUBLIC_DOC)
SNAPSHOT = PublicSnapshot(GEN, (DOC,))


def _scope(snapshot=SNAPSHOT, *, picked=True):
    docs = snapshot.documents
    resolved = [d.legacy_stem for d in docs] or [qs.NO_OWNED_SOURCES_SENTINEL]
    return qs.build_query_scope(
        user_id=None,
        raw_sources=[d.legacy_stem for d in docs] if picked else [],
        resolved_sources=resolved,
        auth_protected=False,
        public_snapshot=snapshot,
        public_selection=docs,
    )


def _public_state(*, scope=None, **overrides):
    scope = _scope() if scope is None else scope
    values = {
        "authorized_scope": scope.to_dict(),
        "cache_scope": "public",
        "selected_sources": list(scope.source_stems),
    }
    values.update(overrides)
    return qb.init_state("synthetic fixture question", **values)


def test_anonymous_nothing_picked_allows_only_listed_public_stems():
    scope = _scope(picked=False)
    assert scope.allows(PUBLIC_DOC)
    assert not scope.allows(OTHER_DOC)
    assert not qs.scope_is_corpus(scope)


@pytest.mark.parametrize("snapshot", [PublicSnapshot(0, ()), DENIED], ids=["empty", "unreadable"])
def test_anonymous_scope_from_empty_registry_allows_nothing(snapshot):
    scope = _scope(snapshot, picked=False)
    assert not scope.allows(OTHER_DOC)
    assert qs.scope_is_empty(scope)


def test_missing_scope_fails_closed_without_auth():
    _, reason = qs.check_state_scope(
        {"cache_scope": "public"}, auth_required=False, public_scope_required=True,
    )
    assert reason == qs.SCOPE_MISSING


def test_anonymous_selected_source_outside_scope_is_rejected():
    _, reason = qs.check_state_scope(
        _public_state(selected_sources=[OTHER_DOC]), auth_required=False, public_scope_required=True,
    )
    assert reason == qs.SCOPE_SOURCE_OUTSIDE
    checked, reason = qs.check_state_scope(
        _public_state(), auth_required=False, public_scope_required=True,
    )
    assert reason is None and checked == _scope()


def test_anonymous_out_of_scope_evidence_is_counted():
    assert qs.evidence_scope_violations(
        _public_state(), [PUBLIC_DOC, OTHER_DOC], auth_required=False, public_scope_required=True,
    ) == 1
    assert qs.evidence_scope_violations(
        _public_state(), [PUBLIC_DOC], auth_required=False, public_scope_required=True,
    ) == 0


def test_guard_protected_all_sources_is_listed_owned_stems():
    scope = qs.build_query_scope(
        user_id="A", raw_sources=[], resolved_sources=["doc_a1"], auth_protected=True,
    )
    assert scope.allows("doc_a1") and not scope.allows("doc_b1")


def test_guard_protected_missing_scope_fails_closed():
    _, reason = qs.check_state_scope({"cache_scope": "A"}, auth_required=True)
    assert reason == qs.SCOPE_MISSING


def test_guard_public_scope_rejected_when_auth_required():
    _, reason = qs.check_state_scope(_public_state(), auth_required=True)
    assert reason == qs.SCOPE_NOT_PROTECTED


def test_guard_protected_out_of_scope_evidence_is_counted():
    assert qs.evidence_scope_violations(
        qb.user_state("synthetic question", "A", "doc_a1"),
        ["doc_a1", "doc_b1"], auth_required=True,
    ) == 1


def test_guard_user_id_public_cannot_share_the_anonymous_cache_scope():
    with pytest.raises(ValueError):
        AuthorizedScope.from_authorized("public", ["doc_a1"], all_sources=False, auth_protected=True)


def _evidence(**fields):
    values = dict(
        document_id=DOC_ID, visibility_revision=REV, public_generation=GEN, chunk_id=11,
        text="synthetic evidence marker", video_stem=PUBLIC_DOC, vector_score=None, bm25_score=None,
    )
    values.update(fields)
    return SimpleNamespace(**values)


def _graph(monkeypatch, *, public_retriever, gate="0"):
    qb.base_env(monkeypatch, RAG_EVIDENCE_SET="0", RAG_EVIDENCE_GATE=gate)
    legacy = Mock(return_value=[])
    memory = Mock(return_value=None)
    answer_get = Mock(return_value=None)
    answer_put = Mock()
    retrieval_get = Mock(return_value=None)
    retrieval_put = Mock()
    generate = Mock(return_value="synthetic generated answer")
    graph, _ = qb.build(
        auth_required=False, public_scope_required=True, public_retriever=public_retriever,
        retriever=SimpleNamespace(retrieve=legacy), query_with_memory_tree=memory,
        get_cached=answer_get, set_cached=answer_put,
        retrieval_cache_get=retrieval_get, retrieval_cache_put=retrieval_put,
        summarize=generate,
    )
    return graph, generate, (legacy, memory, answer_get, answer_put, retrieval_get, retrieval_put)


def test_real_graph_accepts_current_bound_evidence_without_legacy_adapters(monkeypatch):
    dedicated = Mock(return_value=[_evidence()])
    graph, generate, legacy = _graph(monkeypatch, public_retriever=dedicated, gate="0")

    out = qb.run(graph, _public_state(use_memory_tree=True))

    assert out["status_code"] == 200
    assert out["payload"]["answer"] == "synthetic generated answer"
    generate.assert_called_once()
    dedicated.assert_called_once()
    assert dedicated.call_args.kwargs["scope"] == _scope().public_registry
    for callback in legacy:
        callback.assert_not_called()


def test_gate_on_withholds_valid_bound_evidence_until_s6_freshness(monkeypatch):
    from app.graphs import evidence_gate, query_graph

    dedicated = Mock(return_value=[_evidence()])
    # S5 cannot borrow the mixed-store data version to certify public evidence.
    legacy_version = Mock(return_value="invented-shared-version")
    monkeypatch.setattr(query_graph, "_gate_data_version", legacy_version)
    graph, generate, legacy = _graph(monkeypatch, public_retriever=dedicated, gate="1")

    out = qb.run(graph, _public_state(use_memory_tree=True))

    dedicated.assert_called_once()
    assert dedicated.call_args.kwargs["scope"] == _scope().public_registry
    assert qs.public_state_evidence_valid(_scope(), out)
    assert out["retrieved_chunk_ids"] == [11]
    assert out.get("index_version_at_retrieval") is None
    assert out["status_code"] == 422
    assert out["payload"] == {
        "error": "Không thể xác minh nguồn của câu trả lời.",
        "evidence_status": evidence_gate.UNVERIFIED,
    }
    assert out["evidence_gate"]["status"] == evidence_gate.UNVERIFIED
    assert "index_version_unknown" in out["evidence_gate"]["reasons"]
    assert not out.get("answer")
    assert out["cache_write_allowed"] is False
    generate.assert_not_called()
    legacy_version.assert_not_called()
    for callback in legacy:
        callback.assert_not_called()


@pytest.mark.parametrize("fields", [
    {"document_id": OTHER_ID},
    {"visibility_revision": REV + 1},
    {"public_generation": GEN + 1},
    {"document_id": None},
    {"video_stem": PUBLIC_DOC + "_20240101_120000"},
], ids=["document", "revision", "generation", "missing-identity", "stem-alias"])
def test_real_graph_rejects_unverified_evidence_without_fallback(monkeypatch, fields):
    dedicated = Mock(return_value=[_evidence(**fields)])
    graph, generate, legacy = _graph(monkeypatch, public_retriever=dedicated)

    out = qb.run(graph, _public_state())

    dedicated.assert_called_once()
    assert out["status_code"] == 403
    assert out["payload"]["scope_status"] == "INVALID_SCOPE"
    assert out["payload"].get("answer") is None
    assert "synthetic evidence marker" not in repr(out["payload"])
    generate.assert_not_called()
    for callback in legacy:
        callback.assert_not_called()


def test_real_graph_without_public_retriever_does_not_call_legacy(monkeypatch):
    graph, generate, legacy = _graph(monkeypatch, public_retriever=None)

    out = qb.run(graph, _public_state(use_memory_tree=True))

    assert out["status_code"] == 403
    assert out["payload"]["scope_status"] == "INVALID_SCOPE"
    assert out["payload"].get("answer") is None
    generate.assert_not_called()
    for callback in legacy:
        callback.assert_not_called()


def test_default_off_keeps_legacy_graph_for_existing_callers(monkeypatch):
    qb.base_env(monkeypatch, RAG_EVIDENCE_SET="0", RAG_EVIDENCE_GATE="0")
    public = Mock()
    generate = Mock(return_value="synthetic legacy answer")
    graph, _ = qb.build(
        auth_required=False, public_retriever=public, summarize=generate,
        retriever_chunks=[qb.StubChunk("synthetic legacy evidence", PUBLIC_DOC)],
    )

    out = qb.run(graph, qb.init_state("synthetic legacy question", cache_scope="public"))

    assert out["status_code"] == 200
    assert out["payload"]["answer"] == "synthetic legacy answer"
    public.assert_not_called()
    generate.assert_called_once()


@pytest.mark.parametrize("gate", ["0", "1"])
def test_real_graph_mixed_evidence_rejects_whole_set(monkeypatch, gate):
    dedicated = Mock(return_value=[_evidence(), _evidence(chunk_id=12, document_id=OTHER_ID)])
    graph, generate, legacy = _graph(monkeypatch, public_retriever=dedicated, gate=gate)
    out = qb.run(graph, _public_state())
    assert out["status_code"] == 403
    assert out["payload"]["scope_status"] == "INVALID_SCOPE"
    assert not out.get("retrieved_chunks") and not out.get("public_evidence_refs")
    generate.assert_not_called()
    dedicated.assert_called_once()
    for cb in legacy:
        cb.assert_not_called()


@pytest.mark.parametrize("state", [
    {"authorized_scope": None},
    {"selected_sources": []},
    {"selected_sources": [PUBLIC_DOC, OTHER_DOC]},
    {"selected_sources": [PUBLIC_DOC, PUBLIC_DOC]},
    {"authorized_scope": {"public_registry": {"state": "denied"}}},
])
def test_bad_graph_scope_rejected_before_any_adapter(monkeypatch, state):
    dedicated = Mock(return_value=[_evidence()])
    graph, generate, legacy = _graph(monkeypatch, public_retriever=dedicated)
    out = qb.run(graph, _public_state(**state))
    assert out["status_code"] == 403 and out["payload"]["scope_status"] == "INVALID_SCOPE"
    dedicated.assert_not_called()
    generate.assert_not_called()
    for cb in legacy:
        cb.assert_not_called()


def test_real_graph_empty_registry_never_calls_a_retriever(monkeypatch):
    dedicated = Mock(return_value=[_evidence()])
    graph, generate, legacy = _graph(monkeypatch, public_retriever=dedicated)
    out = qb.run(graph, _public_state(scope=_scope(PublicSnapshot(0, ())),
                                     selected_sources=[qs.NO_OWNED_SOURCES_SENTINEL]))
    assert out["status_code"] == 200 and out["runtime_path"] == "empty_scope"
    dedicated.assert_not_called()
    generate.assert_not_called()
    for cb in legacy:
        cb.assert_not_called()


@pytest.mark.parametrize("items", [[], [_evidence(), _evidence()]])
def test_empty_or_duplicate_chunk_identity(monkeypatch, items):
    dedicated = Mock(return_value=items)
    graph, generate, legacy = _graph(monkeypatch, public_retriever=dedicated)
    out = qb.run(graph, _public_state())
    assert out["status_code"] == (200 if not items else 403)
    assert out["runtime_path"] == ("retrieval_empty" if not items else "invalid_scope")
    generate.assert_not_called()
    for cb in legacy:
        cb.assert_not_called()


def test_consumer_rejects_swapped_or_missing_metadata():
    import hashlib
    from app.graphs.query_graph import _project_parallel
    scope = _scope()
    items = [_evidence(text="first"), _evidence(chunk_id=12, text="second")]
    refs = qs.public_evidence_refs(scope, items)
    for ref, item in zip(refs, items):
        ref["content_sha256"] = hashlib.sha256(item.text.encode()).hexdigest()
    original = {"retrieved_chunks": ["first", "second"], "retrieved_chunk_ids": [11, 12],
                "retrieved_stems": [PUBLIC_DOC, PUBLIC_DOC], "retrieved_sources": [PUBLIC_DOC],
                "public_evidence_refs": refs}
    assert qs.public_state_evidence_valid(scope, original)
    projected = {**original, **_project_parallel(original, [1, 0])}
    assert qs.public_state_evidence_valid(scope, projected)
    assert not qs.public_state_evidence_valid(scope, {**original, "public_evidence_refs": []})
    assert not qs.public_state_evidence_valid(scope, {**original, "retrieved_chunks": ["second", "first"]})
    assert not qs.public_state_evidence_valid(scope, {**original, "retrieved_sources": [OTHER_DOC]})
