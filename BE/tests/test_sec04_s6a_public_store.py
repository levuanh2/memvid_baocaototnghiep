"""S6a isolated data-store contract; no app wiring, provider or external data."""
from dataclasses import replace

import pytest

from app.domains.documents.public_registry import DENIED, project_rows
from app.domains.retrieval.public_store import PublicStore, PublicStoreMismatch
from shared.interfaces.rag import PublicRegistryScope
from shared.interfaces.retriever import PublicRetrievedChunk


PUBLIC = "00000000-0000-0000-0000-000000000001"
PUBLIC2 = "00000000-0000-0000-0000-000000000002"
PRIVATE = "00000000-0000-0000-0000-000000000003"
GEN = 8


def registry():
    def row(identity, revision, stem, visibility):
        return dict(singleton=1, generation=GEN, document_id=identity,
                    visibility=visibility, visibility_revision=revision,
                    status="completed", title=stem, source_stem=stem)
    return project_rows([
        row(PUBLIC, 2, "first", "public"),
        row(PUBLIC2, 3, "second", "public"),
        row(PRIVATE, None, "private", "private"),
    ])


def scope(snapshot=None):
    s = registry() if snapshot is None else snapshot
    return PublicRegistryScope.checked(
        s.generation, [(d.document_id, d.visibility_revision, d.legacy_stem)
                       for d in s.documents])


def row(doc, generation):
    return PublicRetrievedChunk(1 if doc.document_id == PUBLIC else 2,
                                "shared học tập" if doc.document_id == PUBLIC else "shared giấy",
                                doc.legacy_stem, doc.document_id,
                                doc.visibility_revision, generation)


def test_projection_reads_only_public_stable_identity_and_separate_stores():
    snapshot = registry()
    source_rows = {
        d.document_id: [row(d, GEN)] for d in snapshot.documents
    }
    source_rows[PRIVATE] = [PublicRetrievedChunk(3, "private sentinel", "private", PRIVATE, 1, GEN)]
    calls = []
    def read(doc, generation):
        calls.append((doc.document_id, doc.visibility_revision, generation))
        return source_rows[doc.document_id]
    public = scope(snapshot)
    store = PublicStore.build(snapshot, read)
    assert calls == [(PUBLIC, 2, GEN), (PUBLIC2, 3, GEN)]
    assert len({store.catalog_identity, store.chunk_identity, store.keyword_identity}) == 3
    assert {store.catalog_identity.namespace, store.chunk_identity.namespace,
            store.keyword_identity.namespace} == {
                "sec04.public.catalog", "sec04.public.chunks", "sec04.public.keywords"}
    assert tuple(d.document_id for d in store.catalog(public)) == (PUBLIC, PUBLIC2)
    assert [r.chunk_id for r in store.chunks(public, PUBLIC)] == [1]
    assert store.chunks(public, PRIVATE) == ()
    assert store.keyword_search(public, "private sentinel") == ()
    assert set(store._catalog) == {PUBLIC, PUBLIC2}
    assert set(store._chunks) == {1, 2}
    assert "sentinel" not in store._postings
    assert set().union(*store._postings.values()) == {1, 2}
    with pytest.raises(TypeError):
        store._chunks[3] = source_rows[PRIVATE][0]
    assert [r.chunk_id for r in store.keyword_search(public, "HỌC")] == [1]
    assert [r.chunk_id for r in store.keyword_search(public, "shared")] == [1, 2]
    selected = PublicRegistryScope.checked(GEN, public.documents[:1])
    assert tuple(d.document_id for d in store.catalog(selected)) == (PUBLIC,)
    assert store.chunks(selected, PUBLIC2) == ()
    assert [r.chunk_id for r in store.keyword_search(selected, "shared")] == [1]


@pytest.mark.parametrize("scope_kind", ["denied", "older", "private", "revision", "stem", "legacy"])
def test_all_read_paths_refuse_unconfirmed_scope(scope_kind):
    public = scope()
    store = PublicStore.build(registry(), lambda doc, gen: [row(doc, gen)])
    invalid = {
        "denied": PublicRegistryScope.checked(None),
        "older": PublicRegistryScope.checked(GEN - 1, public.documents),
        "private": PublicRegistryScope.checked(GEN, [(PRIVATE, 1, "private")]),
        "revision": PublicRegistryScope.checked(GEN, [(PUBLIC, 3, "first")]),
        "stem": PublicRegistryScope.checked(GEN, [(PUBLIC, 2, "other")]),
        "legacy": None,
    }[scope_kind]
    for read in (
        lambda: store.catalog(invalid),
        lambda: store.chunks(invalid, PUBLIC),
        lambda: store.keyword_search(invalid, "shared"),
    ):
        with pytest.raises(PublicStoreMismatch):
            read()


@pytest.mark.parametrize("change", [
    {"document_id": PRIVATE}, {"visibility_revision": 99}, {"visibility_revision": True},
    {"public_generation": GEN - 1}, {"video_stem": "private"},
    {"chunk_id": -1}, {"chunk_id": True}, {"text": " "},
])
def test_malformed_or_mixed_source_refuses_entire_build(change):
    def read(doc, gen):
        result = row(doc, gen)
        return [result, replace(result, chunk_id=55, **change)] if "chunk_id" not in change else [
            result, replace(result, **change)]
    with pytest.raises(PublicStoreMismatch):
        PublicStore.build(registry(), read)


def test_duplicate_chunk_id_is_refused_across_documents():
    with pytest.raises(PublicStoreMismatch):
        PublicStore.build(registry(), lambda doc, gen: [replace(row(doc, gen), chunk_id=1)])


def test_empty_is_not_denied_and_neither_reads_source():
    def forbidden(*args):
        pytest.fail("no source read for empty or denied catalog")
    with pytest.raises(PublicStoreMismatch):
        PublicStore.build(DENIED, forbidden)
    empty = replace(registry(), generation=0, documents=())
    store = PublicStore.build(empty, forbidden)
    public = scope(empty)
    assert store.catalog(public) == store.chunks(public, PRIVATE) == store.keyword_search(public, "any") == ()


def test_inconsistent_store_identity_fails_closed():
    store = PublicStore.build(registry(), lambda doc, gen: [row(doc, gen)])
    mismatched = replace(store, keyword_identity=replace(store.keyword_identity, generation=GEN - 1))
    with pytest.raises(PublicStoreMismatch):
        mismatched.keyword_search(scope(), "shared")


def test_source_exception_refuses_build_without_propagating_detail():
    def unavailable(doc, gen):
        raise RuntimeError("sensitive source detail")
    with pytest.raises(PublicStoreMismatch, match="public chunk source unavailable or invalid"):
        PublicStore.build(registry(), unavailable)


def test_partial_source_failure_refuses_entire_projection():
    def incomplete(doc, gen):
        yield row(doc, gen)
        raise RuntimeError("interrupted source")
    with pytest.raises(PublicStoreMismatch):
        PublicStore.build(registry(), incomplete)


def test_valid_empty_selection_does_not_mean_entire_public_store():
    public = PublicRegistryScope.checked(GEN)
    store = PublicStore.build(registry(), lambda doc, gen: [row(doc, gen)])
    assert store.catalog(public) == ()
    assert store.chunks(public, PUBLIC) == ()
    assert store.keyword_search(public, "shared") == ()


@pytest.mark.parametrize("gate,expected", [("0", 200), ("1", 422)])
def test_public_projection_composes_with_actual_s5_graph_without_opening_egress(monkeypatch, gate, expected):
    from unittest.mock import Mock

    from tests import _qg_build as qb
    from tests.test_sec04_public_authz_contract import (
        DOC, SNAPSHOT, _graph, _public_state, _scope,
    )

    def read(doc, generation):
        return [PublicRetrievedChunk(11, "synthetic evidence marker",
                                     doc.legacy_stem, doc.document_id,
                                     doc.visibility_revision, generation)]

    projection = PublicStore.build(SNAPSHOT, read)

    def dedicated(query, *, scope, top_k, **_filters):
        return list(projection.keyword_search(scope, query, top_k=top_k))

    adapter = Mock(side_effect=dedicated)
    graph, generate, legacy = _graph(monkeypatch, public_retriever=adapter, gate=gate)
    out = qb.run(graph, _public_state(use_memory_tree=True))

    assert out["status_code"] == expected
    assert out["retrieved_chunk_ids"] == [11]
    assert out["use_memory_tree"] is False
    assert out["public_evidence_refs"][0]["document_id"] == DOC.document_id
    adapter.assert_called_once()
    assert adapter.call_args.kwargs["scope"] == _scope().public_registry
    for callback in legacy:
        callback.assert_not_called()
    if gate == "0":
        generate.assert_called_once()
    else:
        generate.assert_not_called()
        assert out.get("index_version_at_retrieval") is None
        assert out["cache_write_allowed"] is False
