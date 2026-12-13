"""Injectable, in-memory pipeline plans for Round 4 experimentation only."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Literal, Protocol

from evaluation.round4_verification_fixture import (
    ClaimAssessment,
    ClaimFixture,
    assess_claim_fixtures,
)


@dataclass(frozen=True)
class FixtureRequest:
    query: str
    source_ids: frozenset[str]


@dataclass(frozen=True)
class FixtureEvidence:
    evidence_id: str
    source_id: str
    section_id: str
    kind: Literal["passage", "heading"]
    text: str


class Retriever(Protocol):
    def __call__(self, request: FixtureRequest) -> tuple[FixtureEvidence, ...]: ...


class Reranker(Protocol):
    def __call__(
        self, request: FixtureRequest, evidence: tuple[FixtureEvidence, ...]
    ) -> tuple[FixtureEvidence, ...]: ...


class ContextBuilder(Protocol):
    def __call__(self, evidence: tuple[FixtureEvidence, ...]) -> str: ...


@dataclass(frozen=True)
class FixtureDraft:
    text: str
    claims: tuple[ClaimFixture, ...]


class Generator(Protocol):
    def __call__(
        self, request: FixtureRequest, context: str, evidence: tuple[FixtureEvidence, ...]
    ) -> FixtureDraft: ...


@dataclass(frozen=True)
class ClaimVerdict:
    complete_citations: bool
    semantic_assessment: ClaimAssessment


class Verifier(Protocol):
    def __call__(self, draft: FixtureDraft, evidence_ids: frozenset[str]) -> ClaimVerdict: ...


class Provenance(StrEnum):
    NOT_CHECKED = "not_checked"
    VERIFIED_FIXTURE = "verified_fixture"
    INVALID = "invalid"


@dataclass(frozen=True)
class PipelineOutcome:
    pipeline_id: Literal["A", "B", "D", "G"]
    reason: str
    answer: str | None = None
    provenance: Provenance = Provenance.NOT_CHECKED
    enough_evidence: bool | None = None
    complete_citations: bool | None = None
    semantic_assessment: ClaimAssessment = ClaimAssessment.UNASSESSED


@dataclass(frozen=True)
class LegacyPlan:
    callback: Callable[[FixtureRequest], str]

    def run(self, request: FixtureRequest) -> PipelineOutcome:
        return PipelineOutcome("A", "legacy_fixture", self.callback(request))


@dataclass(frozen=True)
class AbstentionPlan:
    def run(self, request: FixtureRequest) -> PipelineOutcome:
        return PipelineOutcome("G", "fixture_abstained")


@dataclass(frozen=True)
class RetrievalPlan:
    pipeline_id: Literal["B", "D"]
    retriever: Retriever
    reranker: Reranker
    context_builder: ContextBuilder
    generator: Generator
    verifier: Verifier
    trusted_catalog: Mapping[str, FixtureEvidence]
    enough: Callable[[tuple[FixtureEvidence, ...]], bool]
    on_insufficient: RetrievalPlan | None = None

    def run(self, request: FixtureRequest) -> PipelineOutcome:
        retrieved = self.retriever(request)
        evidence_ids = {item.evidence_id for item in retrieved}
        if len(evidence_ids) != len(retrieved) or any(
            item.source_id not in request.source_ids or self.trusted_catalog.get(item.evidence_id) != item
            for item in retrieved
        ):
            return PipelineOutcome("G", "invalid_fixture_provenance", provenance=Provenance.INVALID)
        ranked = self.reranker(request, retrieved)
        if len(set(ranked)) != len(ranked) or not set(ranked).issubset(retrieved):
            return PipelineOutcome("G", "invalid_reranker_output", provenance=Provenance.INVALID)
        if not self.enough(ranked):
            if self.on_insufficient is not None:
                return self.on_insufficient.run(request)
            return PipelineOutcome("G", "insufficient_fixture_evidence", enough_evidence=False)
        draft = self.generator(request, self.context_builder(ranked), ranked)
        verdict = self.verifier(draft, frozenset(item.evidence_id for item in ranked))
        approved = verdict.complete_citations and verdict.semantic_assessment is ClaimAssessment.SUPPORTED
        return PipelineOutcome(
            self.pipeline_id if approved else "G",
            "verified_fixture_answer" if approved else "unverified_fixture_answer",
            answer=draft.text if approved else None,
            provenance=Provenance.VERIFIED_FIXTURE,
            enough_evidence=True,
            complete_citations=verdict.complete_citations,
            semantic_assessment=verdict.semantic_assessment,
        )


PipelinePlan = LegacyPlan | RetrievalPlan | AbstentionPlan


def fixture_verifier(draft: FixtureDraft, evidence_ids: frozenset[str]) -> ClaimVerdict:
    result = assess_claim_fixtures(draft.claims, evidence_ids=evidence_ids)
    return ClaimVerdict(
        result.citations_complete and result.citations_within_fixture,
        result.semantic_assessment,
    )


_FIXTURES = (
    FixtureEvidence("guide-heading", "guide", "planning", "heading", "Kế hoạch"),
    FixtureEvidence("guide-p1", "guide", "planning", "passage", "Kế hoạch gồm hai giai đoạn."),
    FixtureEvidence("guide-p2", "guide", "planning", "passage", "Nhóm họp vào thứ Hai."),
    FixtureEvidence("appendix-p1", "appendix", "schedule", "passage", "Nhóm họp vào thứ Ba."),
)


_FIXTURE_DENSE_RANK = {"guide-p2": 0, "guide-p1": 1, "appendix-p1": 2}


def _fast_retriever(request: FixtureRequest) -> tuple[FixtureEvidence, ...]:
    # Synthetic replaceable dense channel; no model, embeddings, index or external data.
    candidates = tuple(
        item for item in _FIXTURES if item.kind == "passage" and item.source_id in request.source_ids
    )
    words = set(request.query.casefold().split())
    lexical = sorted(
        (item for item in candidates if words & set(item.text.casefold().split())),
        key=lambda item: -len(words & set(item.text.casefold().split())),
    )
    dense = sorted(candidates, key=lambda item: _FIXTURE_DENSE_RANK[item.evidence_id])
    scores: dict[FixtureEvidence, float] = {}
    for channel in (lexical, dense):
        for rank, item in enumerate(channel, 1):
            scores[item] = scores.get(item, 0) + 1 / (60 + rank)
    return tuple(sorted(scores, key=lambda item: -scores[item]))


def _hierarchical_retriever(request: FixtureRequest) -> tuple[FixtureEvidence, ...]:
    selected = tuple(item for item in _FIXTURES if item.source_id in request.source_ids)
    labeled_sections = {(item.source_id, item.section_id) for item in selected if item.kind == "heading"}
    return tuple(item for item in selected if (item.source_id, item.section_id) in labeled_sections)


def _lexical_fixture_reranker(
    request: FixtureRequest, evidence: tuple[FixtureEvidence, ...]
) -> tuple[FixtureEvidence, ...]:
    words = set(request.query.casefold().split())
    return tuple(sorted(evidence, key=lambda item: -len(words & set(item.text.casefold().split()))))


def _passage_excerpts(
    request: FixtureRequest, context: str, evidence: tuple[FixtureEvidence, ...]
) -> FixtureDraft:
    del request
    # Copy fixture text and author labels; do not infer support from an arbitrary answer.
    return FixtureDraft(
        context, tuple(ClaimFixture(ClaimAssessment.SUPPORTED, (item.evidence_id,)) for item in evidence)
    )


def _contains_linked_hierarchy(evidence: tuple[FixtureEvidence, ...]) -> bool:
    headings = {(item.source_id, item.section_id) for item in evidence if item.kind == "heading"}
    return any(item.kind == "passage" and (item.source_id, item.section_id) in headings for item in evidence)


def fixture_plans(legacy: Callable[[FixtureRequest], str]) -> dict[str, PipelinePlan]:
    catalog = {item.evidence_id: item for item in _FIXTURES}
    fast = RetrievalPlan(
        pipeline_id="B",
        retriever=_fast_retriever,
        reranker=_lexical_fixture_reranker,
        context_builder=_fixture_context,
        generator=_passage_excerpts,
        verifier=fixture_verifier,
        trusted_catalog=catalog,
        enough=bool,
    )
    hierarchical = replace(
        fast, pipeline_id="D", retriever=_hierarchical_retriever,
        enough=_contains_linked_hierarchy, on_insufficient=fast,
    )
    return {"A": LegacyPlan(legacy), "B": fast, "D": hierarchical, "G": AbstentionPlan()}


def _fixture_context(evidence: tuple[FixtureEvidence, ...]) -> str:
    return "\n".join(item.text for item in evidence)
