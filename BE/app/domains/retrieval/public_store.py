"""S6a: isolated public-only projection storage (not a serving adapter).

The build source is trusted server code which reads chunks by stable document ID
and visibility revision, never a legacy stem or a shared index. This module
materializes an independent catalog, chunk collection and keyword postings.
It does not install a route, publish documents, attest durable artifacts, provide
dense retrieval, or authorize egress. S6b must provide coherent publication,
artifact identity/freshness and leases before any real anonymous serving.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from app.domains.documents.public_registry import PublicDocument, PublicSnapshot
from shared.interfaces.rag import PublicRegistryScope
from shared.interfaces.retriever import PublicRetrievedChunk


class PublicStoreMismatch(ValueError):
    """No read/build result: registry or input identity cannot be established."""


def _snapshot_scope(snapshot: PublicSnapshot) -> PublicRegistryScope:
    if type(snapshot) is not PublicSnapshot or snapshot.generation is None:
        raise PublicStoreMismatch("invalid public catalog")
    try:
        return PublicRegistryScope.checked(
            snapshot.generation,
            [(d.document_id, d.visibility_revision, d.legacy_stem)
             for d in snapshot.documents],
        )
    except (TypeError, ValueError, AttributeError):
        raise PublicStoreMismatch("invalid public catalog") from None


@dataclass(frozen=True, slots=True)
class PublicStoreIdentity:
    """Typed namespace; not a durable build manifest or freshness oracle."""

    namespace: str
    generation: int
    documents: tuple[tuple[str, int, str], ...]


def _terms(text: str) -> frozenset[str]:
    # Simple Unicode keyword postings for the isolation contract, not BM25.
    return frozenset(re.findall(r"\w+", text.casefold()))


@dataclass(frozen=True, slots=True)
class PublicStore:
    """Read-only generation-bound stores with no access to legacy/private indexes."""

    catalog_identity: PublicStoreIdentity
    chunk_identity: PublicStoreIdentity
    keyword_identity: PublicStoreIdentity
    _catalog: Mapping[str, PublicDocument]
    _chunks: Mapping[int, PublicRetrievedChunk]
    _postings: Mapping[str, frozenset[int]]

    @classmethod
    def build(
        cls,
        snapshot: PublicSnapshot,
        read_public_document_chunks: Callable[[PublicDocument, int], Iterable[PublicRetrievedChunk]],
    ) -> PublicStore:
        """Build from the complete, trusted S2 public snapshot.

        Only public documents are requested from the source. Returned chunks
        must already carry identity supplied by that trusted source; never
        assign identity to a legacy result here. Reject the entire build if
        any returned row has missing/mixed/malformed identity. Source failure
        propagates refusal. Empty document chunk collections remain empty.
        """
        scope = _snapshot_scope(snapshot)
        generation = scope.generation
        catalog: dict[str, PublicDocument] = {}
        chunks: dict[int, PublicRetrievedChunk] = {}
        postings: dict[str, set[int]] = {}
        for doc_id, revision, stem in scope.documents:
            doc = PublicDocument(doc_id, revision, stem)
            catalog[doc_id] = doc
            try:
                for item in read_public_document_chunks(doc, generation):
                    if (
                        type(item) is not PublicRetrievedChunk
                        or item.document_id != doc_id
                        or type(item.visibility_revision) is not int
                        or item.visibility_revision != revision
                        or type(item.public_generation) is not int
                        or item.public_generation != generation
                        or item.video_stem != stem
                        or type(item.chunk_id) is not int
                        or item.chunk_id < 0
                        or item.chunk_id in chunks
                        or not isinstance(item.text, str)
                        or not item.text.strip()
                    ):
                        raise PublicStoreMismatch("public chunk identity mismatch")
                    chunks[item.chunk_id] = item
                    for term in _terms(item.text):
                        postings.setdefault(term, set()).add(item.chunk_id)
            except Exception:
                raise PublicStoreMismatch("public chunk source unavailable or invalid") from None

        def identity(kind: str) -> PublicStoreIdentity:
            return PublicStoreIdentity("sec04.public." + kind, generation, scope.documents)

        return cls(
            identity("catalog"), identity("chunks"), identity("keywords"),
            MappingProxyType(catalog), MappingProxyType(chunks),
            MappingProxyType({term: frozenset(ids) for term, ids in postings.items()}),
        )

    def _allowed(self, scope: PublicRegistryScope) -> frozenset[str]:
        if type(scope) is not PublicRegistryScope or scope.denied:
            raise PublicStoreMismatch("public scope required")
        if (
            self.catalog_identity.namespace != "sec04.public.catalog"
            or self.chunk_identity.namespace != "sec04.public.chunks"
            or self.keyword_identity.namespace != "sec04.public.keywords"
            or any(
                ident.generation != self.catalog_identity.generation
                or ident.documents != self.catalog_identity.documents
                for ident in (self.chunk_identity, self.keyword_identity)
            )
            or scope.generation != self.catalog_identity.generation
            or not set(scope.documents).issubset(self.catalog_identity.documents)
        ):
            raise PublicStoreMismatch("public scope/store mismatch")
        return frozenset(doc_id for doc_id, _, _ in scope.documents)

    def catalog(self, scope: PublicRegistryScope) -> tuple[PublicDocument, ...]:
        allowed = self._allowed(scope)
        return tuple(d for i, d in self._catalog.items() if i in allowed)

    def chunks(self, scope: PublicRegistryScope, document_id: str) -> tuple[PublicRetrievedChunk, ...]:
        allowed = self._allowed(scope)
        if document_id not in allowed:
            return ()
        return tuple(r for r in self._chunks.values() if r.document_id == document_id)

    def keyword_search(
        self, scope: PublicRegistryScope, query: str, *, top_k: int = 6
    ) -> tuple[PublicRetrievedChunk, ...]:
        allowed = self._allowed(scope)
        if type(top_k) is not int or top_k < 0 or not isinstance(query, str):
            raise ValueError("invalid keyword search")
        scores: dict[int, int] = {}
        for term in _terms(query):
            for chunk_id in self._postings.get(term, ()):
                chunk = self._chunks[chunk_id]
                if chunk.document_id in allowed:
                    scores[chunk_id] = scores.get(chunk_id, 0) + 1
        ids = sorted(scores, key=lambda i: (-scores[i], i))
        return tuple(self._chunks[i] for i in ids[:top_k])
