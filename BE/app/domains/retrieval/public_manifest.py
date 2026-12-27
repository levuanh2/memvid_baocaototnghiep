"""S6b manifest/freshness precursor. No serving or publication hooks.

The manifest is a deterministic receipt over the *complete* isolated public
projection. It is not a signature, transport lease, or a substitute for the
trusted catalog transaction. Callers must obtain the expected manifest from
the trusted publisher, not construct it from a supplied result or checkpoint.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from app.domains.documents.public_registry import PublicSnapshot
from app.domains.retrieval.public_store import PublicStore, PublicStoreMismatch, _snapshot_scope, _terms
from shared.interfaces.retriever import PublicRetrievedChunk

_MAX_BIGINT = 2**63 - 1


def _digest(value: object) -> str:
    # Explicit format, not repr or Python's randomized hash.
    return hashlib.sha256(json.dumps(value, ensure_ascii=True, separators=(",", ":"),
                                    allow_nan=False).encode("ascii")).hexdigest()


def _content_digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class PublicChunkProvenance:
    chunk_id: int
    document_id: str
    visibility_revision: int
    content_sha256: str
    stem_sha256: str


@dataclass(frozen=True, slots=True)
class PublicManifest:
    format_version: int
    generation: int
    documents: tuple[tuple[str, int], ...]
    catalog_sha256: str
    chunks: tuple[PublicChunkProvenance, ...]
    keyword_sha256: str
    manifest_sha256: str

    @classmethod
    def from_projection(cls, snapshot: PublicSnapshot, store: PublicStore) -> PublicManifest:
        """Trusted publisher-side receipt, never used alone to authorize output."""
        try:
            if type(store) is not PublicStore:
                raise PublicStoreMismatch("invalid projection")
            scope = _snapshot_scope(snapshot)
            if scope.generation > _MAX_BIGINT or any(r > _MAX_BIGINT for _, r, _ in scope.documents):
                raise PublicStoreMismatch("invalid catalog bounds")
            # Unlike a reader subset, publication must describe ALL documents.
            identities = (store.catalog_identity, store.chunk_identity, store.keyword_identity)
            namespaces = ("sec04.public.catalog", "sec04.public.chunks", "sec04.public.keywords")
            if any(i.namespace != ns or type(i.generation) is not int
                   or i.generation != scope.generation or i.documents != scope.documents
                   for i, ns in zip(identities, namespaces)):
                raise PublicStoreMismatch("projection identity mismatch")
            docs = tuple((d, r) for d, r, _ in scope.documents)
            catalog = dict((d, (r, s)) for d, r, s in scope.documents)
            if set(store._catalog) != set(catalog):
                raise PublicStoreMismatch("incomplete catalog")
            for doc_id, doc in store._catalog.items():
                if (doc.document_id != doc_id or type(doc.visibility_revision) is not int
                        or (doc.visibility_revision, doc.legacy_stem) != catalog[doc_id]):
                    raise PublicStoreMismatch("catalog record mismatch")
            chunks: list[PublicChunkProvenance] = []
            expected_postings: dict[str, set[int]] = {}
            for cid, row in sorted(store._chunks.items()):
                if (type(cid) is not int or cid < 0 or type(row) is not PublicRetrievedChunk
                        or type(row.chunk_id) is not int or row.chunk_id != cid
                        or type(row.visibility_revision) is not int
                        or type(row.public_generation) is not int
                        or row.public_generation != scope.generation
                        or catalog.get(row.document_id) != (row.visibility_revision, row.video_stem)
                        or not isinstance(row.text, str) or not row.text.strip()):
                    raise PublicStoreMismatch("chunk provenance mismatch")
                chunks.append(PublicChunkProvenance(cid, row.document_id, row.visibility_revision,
                                                    _content_digest(row.text), _content_digest(row.video_stem)))
                for term in _terms(row.text):
                    expected_postings.setdefault(term, set()).add(cid)
            # Check postings against the actual text, not simply sign a corrupt index.
            if (any(not isinstance(term, str) or type(ids) is not frozenset
                    or any(type(cid) is not int for cid in ids)
                    for term, ids in store._postings.items())
                    or dict(store._postings) != expected_postings):
                raise PublicStoreMismatch("keyword projection mismatch")
            # Stems and terms are hashed, never embedded as raw filename or text.
            catalog_hash = _digest(scope.documents)
            keyword_hash = _digest([(term, sorted(ids)) for term, ids in sorted(expected_postings.items())])
            chunk_rows = [(c.chunk_id, c.document_id, c.visibility_revision, c.content_sha256, c.stem_sha256)
                          for c in chunks]
            manifest_hash = _digest([1, scope.generation, docs, catalog_hash, chunk_rows, keyword_hash])
            return cls(1, scope.generation, docs, catalog_hash, tuple(chunks), keyword_hash, manifest_hash)
        except (AttributeError, TypeError, ValueError, UnicodeError, KeyError, OverflowError):
            raise PublicStoreMismatch("public manifest build refused") from None

    def matches_projection(self, snapshot: PublicSnapshot, store: PublicStore) -> bool:
        """Compare with the independently supplied authoritative build receipt."""
        try:
            return (type(self) is PublicManifest and type(self.format_version) is int
                    and type(self.generation) is int and self == PublicManifest.from_projection(snapshot, store)
                    and all(type(r) is int for _, r in self.documents)
                    and all(type(c) is PublicChunkProvenance and type(c.chunk_id) is int
                            and type(c.visibility_revision) is int for c in self.chunks))
        except PublicStoreMismatch:
            return False

    def supports(self, row: PublicRetrievedChunk) -> bool:
        """Identity and content membership only, NOT semantic answer correctness."""
        try:
            return (type(row) is PublicRetrievedChunk and type(row.chunk_id) is int
                    and type(row.visibility_revision) is int and type(row.public_generation) is int
                    and type(row.document_id) is str and type(row.video_stem) is str and type(row.text) is str
                    and row.public_generation == self.generation
                    and PublicChunkProvenance(row.chunk_id, row.document_id, row.visibility_revision,
                                              _content_digest(row.text), _content_digest(row.video_stem)) in self.chunks)
        except (AttributeError, TypeError, UnicodeError):
            return False
