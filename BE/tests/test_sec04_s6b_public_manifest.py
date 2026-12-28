"""S6b deterministic full-manifest contracts, synthetic only."""
from dataclasses import replace
from types import MappingProxyType

import pytest

from app.domains.documents.public_registry import DENIED, PublicSnapshot
from app.domains.retrieval.public_manifest import PublicManifest
from app.domains.retrieval.public_store import PublicStore, PublicStoreMismatch
from tests.test_sec04_s6a_public_store import registry, row, PUBLIC, PUBLIC2


def build(s=None):
    return PublicStore.build(registry() if s is None else s, lambda d, g: [row(d, g)])


def test_complete_canonical_manifest_and_provenance():
    s = registry()
    store = build()
    manifest = PublicManifest.from_projection(s, store)
    assert manifest == PublicManifest.from_projection(s, build())
    assert manifest.documents == ((PUBLIC, 2), (PUBLIC2, 3))
    assert len(manifest.chunks) == 2
    assert all(manifest.supports(r) for r in store._chunks.values())
    assert manifest.matches_projection(s, store)
    assert all(len(x) == 64 for x in (manifest.catalog_sha256, manifest.keyword_sha256,
                                      manifest.manifest_sha256))
    assert "shared" not in repr(manifest) and "first" not in repr(manifest)
    reordered = replace(store, _chunks=MappingProxyType(dict(reversed(list(store._chunks.items())))))
    assert manifest.matches_projection(s, reordered)


def test_content_change_at_same_generation_rejects_against_trusted_receipt():
    s = registry()
    manifest = PublicManifest.from_projection(s, build())
    changed = PublicStore.build(s, lambda d, g: [replace(row(d, g), text="new synthetic text")])
    assert not manifest.matches_projection(s, changed)
    assert not manifest.supports(next(iter(changed._chunks.values())))


@pytest.mark.parametrize("change", ["nonmax_removed", "max_removed", "last_removed",
                                     "revision", "same_members_new_generation"])
def test_generation_and_complete_membership_invalidates_old_manifest(change):
    s = registry()
    original = PublicManifest.from_projection(s, build(s))
    documents = {
        "nonmax_removed": s.documents[1:], "max_removed": s.documents[:1],
        "last_removed": (), "revision": (replace(s.documents[0], visibility_revision=3), s.documents[1]),
        "same_members_new_generation": s.documents,
    }[change]
    newer = PublicSnapshot(s.generation + 1, documents)
    new_store = build(newer)
    assert not original.matches_projection(newer, new_store)
    assert PublicManifest.from_projection(newer, new_store).manifest_sha256 != original.manifest_sha256


def test_valid_empty_initial_snapshot_distinct_from_unknown():
    s = PublicSnapshot(0)
    empty = build(s)
    receipt = PublicManifest.from_projection(s, empty)
    assert receipt.matches_projection(s, empty)
    assert not receipt.matches_projection(DENIED, empty)
    with pytest.raises(PublicStoreMismatch):
        PublicManifest.from_projection(DENIED, empty)


@pytest.mark.parametrize("field", ["catalog", "chunks", "postings", "namespace", "generation"])
def test_refuse_corrupt_projection(field):
    s = registry()
    store = build()
    bad = {
        "catalog": replace(store, _catalog=MappingProxyType({})),
        "chunks": replace(store, _chunks=MappingProxyType({})),
        "postings": replace(store, _postings=MappingProxyType({})),
        "namespace": replace(store, chunk_identity=replace(store.chunk_identity, namespace="private")),
        "generation": replace(store, keyword_identity=replace(store.keyword_identity, generation=7)),
    }[field]
    with pytest.raises(PublicStoreMismatch):
        PublicManifest.from_projection(s, bad)


def test_manifest_not_self_attesting_incomplete_but_consistent_projection():
    s = registry()
    original = PublicManifest.from_projection(s, build())
    missing = PublicStore.build(s, lambda d, g: [] if d.document_id == PUBLIC else [row(d, g)])
    assert not original.matches_projection(s, missing)
    # A coherent but truncated projection can have a receipt; only the independently
    # obtained complete authoritative manifest makes completeness meaningful.
    assert PublicManifest.from_projection(s, missing).manifest_sha256 != original.manifest_sha256


def test_provenance_cannot_be_relabelled_by_stem_or_chunk_id():
    s = registry()
    store = build()
    receipt = PublicManifest.from_projection(s, store)
    original = store._chunks[1]
    for patch in ({"chunk_id": 2}, {"visibility_revision": True}, {"public_generation": 7},
                  {"document_id": PUBLIC2}, {"video_stem": "wrong"}, {"text": "modified"}):
        assert not receipt.supports(replace(original, **patch))


def test_digest_receipt_is_not_accepted_if_tampered():
    s = registry()
    store = build()
    receipt = PublicManifest.from_projection(s, store)
    assert not replace(receipt, manifest_sha256="0"*64).matches_projection(s, store)
