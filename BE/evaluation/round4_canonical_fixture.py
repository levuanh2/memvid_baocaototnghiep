"""Offline bridge from trusted canonical scope to Round 4 fixture evidence.

This module does not authorize a query, create a scope, dispatch a plan, or run I/O.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from evaluation.round4_pipeline_fixture import FixtureEvidence, FixtureRequest
from shared.interfaces.rag import AuthorizedScope, EvidenceItem, EvidenceSet


@dataclass(frozen=True, slots=True)
class CanonicalFixtureAdapter:
    scope: AuthorizedScope
    index_version: str | None = None

    def __post_init__(self) -> None:
        if type(self.scope) is not AuthorizedScope:
            raise TypeError("fixture adapter requires an existing trusted AuthorizedScope")
        # A fixture has no authority or corpus catalog with which to resolve a wildcard.
        if self.scope.all_sources and not self.scope.auth_protected:
            raise ValueError("fixture adapter requires an explicitly listed scope")
        if self.index_version is not None and (
            not isinstance(self.index_version, str) or not self.index_version.strip()
        ):
            raise ValueError("fixture index version must be non-empty when supplied")

    def request(self, query: str) -> FixtureRequest:
        return FixtureRequest(query=query, source_ids=frozenset(self.scope.source_stems))

    def retrieval(self, evidence: tuple[FixtureEvidence, ...]) -> EvidenceSet:
        """Map fixture identities and order to the canonical contract; no scores are invented."""
        if not isinstance(evidence, tuple) or any(not isinstance(item, FixtureEvidence) for item in evidence):
            raise TypeError("fixture evidence must be a tuple of FixtureEvidence")
        allowed_sources = frozenset(self.scope.source_stems)
        if any(
            not isinstance(item.source_id, str) or item.source_id not in allowed_sources
            for item in evidence
        ):
            raise ValueError("fixture evidence lies outside explicit scope")
        items = tuple(
            EvidenceItem(
                chunk_id=item.evidence_id,
                source_stem=item.source_id,
                text=item.text,
                retrieval_score=None,
                rerank_score=None,
                legacy_embedding_id=None,
                rank=rank,
                index_version=self.index_version,
            )
            for rank, item in enumerate(evidence, 1)
        )
        return EvidenceSet(
            scope=self.scope, items=items, stage="fixture_retrieval",
            rerank_status=None, index_version=self.index_version,
        )

    def reranked(
        self, retrieved: tuple[FixtureEvidence, ...], ranked: tuple[FixtureEvidence, ...],
    ) -> EvidenceSet:
        """Only reorder/cut the checked canonical evidence, with no fabricated score."""
        before = self.retrieval(retrieved)
        if not isinstance(ranked, tuple) or any(not isinstance(item, FixtureEvidence) for item in ranked):
            raise TypeError("ranked evidence must be a tuple of FixtureEvidence")

        lookup = {item.evidence_id: (index, item) for index, item in enumerate(retrieved)}
        indices = []
        for item in ranked:
            match = lookup.get(item.evidence_id) if isinstance(item.evidence_id, str) else None
            # Fixture-only fields (heading/passage and section) must not mutate either.
            if match is None or match[1] != item:
                raise ValueError("rerank may only select unchanged retrieved fixture evidence")
            indices.append(match[0])
        return replace(before.reorder_by(indices), stage="fixture_rerank")
