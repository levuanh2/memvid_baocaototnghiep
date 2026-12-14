"""Injectable, in-memory pipeline plans for Round 4 experimentation only."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum
from types import MappingProxyType
from typing import Literal, Protocol

from evaluation.round4_canonical_fixture import CanonicalFixtureAdapter
from evaluation.round4_verification_fixture import (
    AbstentionVerdict,
    CitationVerdict,
    ClaimAssessment,
    ClaimFixture,
    ContradictionVerdict,
    EvidenceVerification,
    ProvenanceVerdict,
    ScopeVerdict,
    SupportVerdict,
    VerificationVerdict,
    assess_claim_fixtures,
    verify_claims,
    verify_evidence,
)


@dataclass(frozen=True)
class FixtureRequest:
    query: str
    source_ids: frozenset[str]
    canonical: CanonicalFixtureAdapter | None = field(default=None, repr=False)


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


@dataclass(frozen=True, slots=True)
class FixtureContext:
    """Text and ordered evidence IDs emitted together by a trusted fixture builder."""

    text: str
    included_ids: tuple[str, ...]


class ContextBuilder(Protocol):
    def __call__(self, evidence: tuple[FixtureEvidence, ...]) -> FixtureContext: ...


def _context_evidence(
    context: FixtureContext, ranked: tuple[FixtureEvidence, ...],
) -> tuple[FixtureEvidence, ...] | None:
    if (
        type(context) is not FixtureContext or type(context.text) is not str or not context.text.strip()
        or type(context.included_ids) is not tuple or not context.included_ids
        or any(type(key) is not str for key in context.included_ids)
    ):
        return None
    by_id = {item.evidence_id: item for item in ranked}
    keys = context.included_ids
    if len(set(keys)) != len(keys) or any(key not in by_id for key in keys):
        return None
    return ranked if keys == tuple(by_id) else tuple(by_id[key] for key in keys)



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


class SharedVerifier(Protocol):
    def __call__(
        self, claims: tuple[ClaimFixture, ...] | None, *, evidence: EvidenceVerification,
    ) -> VerificationVerdict: ...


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
    verification: VerificationVerdict | None = None


class FixtureTerminalStatus(StrEnum):
    INVALID_SCOPE = "invalid_scope"
    INVALID_PROVENANCE = "invalid_fixture_provenance"
    INVALID_RERANK = "invalid_reranker_output"
    INVALID_CONTEXT = "invalid_fixture_context"
    VERIFICATION_WITHHELD = "verification_withheld"
    RETRIEVAL_ERROR = "fixture_retrieval_error"
    TIMEOUT = "fixture_timeout"
    CANCELLED = "fixture_cancelled"
    EXECUTION_STOPPED = "fixture_execution_stopped"


@dataclass(frozen=True)
class FixtureTerminalError:
    """Failed evaluation record, not a route, abstention, or publishable answer."""

    status: FixtureTerminalStatus

    def __post_init__(self) -> None:
        if not isinstance(self.status, FixtureTerminalStatus):
            raise TypeError("terminal error requires a typed fixture status")

    @property
    def reason(self) -> str:
        return self.status.value

    @property
    def status_code(self) -> int | None:
        # Offline mapping to the existing INVALID_SCOPE contract; no HTTP wiring.
        return 403 if self.status is FixtureTerminalStatus.INVALID_SCOPE else None

    @property
    def pipeline_id(self) -> None:
        return None

    @property
    def answer(self) -> None:
        return None


@dataclass(frozen=True)
class FixtureVerificationWithheld(FixtureTerminalError):
    """A completed draft failed claim/citation policy; safe diagnostics, no draft."""

    status: FixtureTerminalStatus = field(init=False, default=FixtureTerminalStatus.VERIFICATION_WITHHELD)
    semantic_assessment: ClaimAssessment
    complete_citations: bool
    verification: VerificationVerdict | None = None

    @property
    def enough_evidence(self) -> bool:
        return True

    @property
    def provenance(self) -> Provenance:
        return Provenance.VERIFIED_FIXTURE


FixtureResult = PipelineOutcome | FixtureTerminalError


class FixtureControlSignal(Exception):
    """Cooperative orchestrator interruption, not a failed retrieval callback."""


@dataclass(frozen=True)
class LegacyPlan:
    callback: Callable[[FixtureRequest], str]

    def run(self, request: FixtureRequest) -> PipelineOutcome:
        return PipelineOutcome("A", "legacy_fixture", self.callback(request))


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
    shared_verifier: SharedVerifier | None = None

    def run(self, request: FixtureRequest) -> FixtureResult:
        if type(request.source_ids) is not frozenset or not request.source_ids or any(
            not isinstance(source, str) or not source or source != source.strip()
            for source in request.source_ids
        ):
            return FixtureTerminalError(FixtureTerminalStatus.INVALID_SCOPE)
        adapter = request.canonical
        if adapter is not None and (
            type(adapter) is not CanonicalFixtureAdapter
            or request.source_ids != frozenset(adapter.scope.source_stems)
        ):
            return FixtureTerminalError(FixtureTerminalStatus.INVALID_SCOPE)
        try:
            retrieved = self.retriever(request)
        except FixtureControlSignal:
            raise
        except TimeoutError:
            return FixtureTerminalError(FixtureTerminalStatus.TIMEOUT)
        except Exception:
            return FixtureTerminalError(FixtureTerminalStatus.RETRIEVAL_ERROR)
        if type(retrieved) is not tuple or any(not isinstance(item, FixtureEvidence) for item in retrieved):
            return FixtureTerminalError(FixtureTerminalStatus.RETRIEVAL_ERROR)
        evidence_options = dict(allowed_source_ids=request.source_ids, trusted_catalog=self.trusted_catalog)
        initial = verify_evidence(retrieved, **evidence_options)
        if initial.scope is not ScopeVerdict.VALID:
            return FixtureTerminalError(FixtureTerminalStatus.INVALID_SCOPE)
        if initial.provenance is ProvenanceVerdict.INVALID or (
            retrieved and initial.provenance is not ProvenanceVerdict.VERIFIED_FIXTURE
        ):
            return FixtureTerminalError(FixtureTerminalStatus.INVALID_PROVENANCE)
        batch = None
        if adapter is not None:
            try:
                batch = adapter.batch(retrieved)
            except (TypeError, ValueError):
                return FixtureTerminalError(FixtureTerminalStatus.INVALID_PROVENANCE)
            retrieved = batch.fixture_rows()
        ranked = self.reranker(request, retrieved)
        if type(ranked) is not tuple or any(
            type(item) is not FixtureEvidence or any(
                type(value) is not str for value in (
                    item.evidence_id, item.source_id, item.section_id, item.kind, item.text,
                )
            ) or item.kind not in ("passage", "heading")
            for item in ranked
        ):
            return FixtureTerminalError(FixtureTerminalStatus.INVALID_RERANK)
        if batch is not None:
            try:
                batch = batch.select(ranked)
            except (TypeError, ValueError):
                return FixtureTerminalError(FixtureTerminalStatus.INVALID_RERANK)
            ranked = batch.fixture_rows()
        else:
            ranked_set = set(ranked)
            if len(ranked_set) != len(ranked) or not ranked_set.issubset(retrieved):
                return FixtureTerminalError(FixtureTerminalStatus.INVALID_RERANK)
        # An empty result can only be observed after the callback completed and
        # the explicit scope was checked. A permissive policy cannot make it enough.
        enough = self.enough(ranked) and bool(ranked)
        insufficient_reason = "empty_fixture_retrieval" if not retrieved else "insufficient_fixture_evidence"
        if not enough and self.on_insufficient is not None:
            return self.on_insufficient.run(request)
        evidence = None
        if self.shared_verifier is not None:
            evidence = verify_evidence(ranked, **evidence_options, structurally_sufficient=enough)
            if evidence.scope is not ScopeVerdict.VALID:
                return FixtureTerminalError(FixtureTerminalStatus.INVALID_SCOPE)
            if evidence.provenance is ProvenanceVerdict.INVALID:
                return FixtureTerminalError(FixtureTerminalStatus.INVALID_PROVENANCE)
            if not enough:
                proof = self.shared_verifier(None, evidence=evidence)
                if proof.scope is not ScopeVerdict.VALID:
                    return FixtureTerminalError(FixtureTerminalStatus.INVALID_SCOPE)
                return PipelineOutcome("G", insufficient_reason, enough_evidence=False, verification=proof)
            if not evidence.can_generate:
                return FixtureTerminalError(FixtureTerminalStatus.INVALID_PROVENANCE)
        if not enough:
            return PipelineOutcome("G", insufficient_reason, enough_evidence=False)
        context = self.context_builder(ranked)
        included = _context_evidence(context, ranked)
        if included is None:
            return FixtureTerminalError(FixtureTerminalStatus.INVALID_CONTEXT)
        included_ids = frozenset(context.included_ids)
        draft = self.generator(request, context.text, included)
        if self.shared_verifier is not None and evidence is not None:
            proof = self.shared_verifier(draft.claims, evidence=replace(evidence, evidence_ids=included_ids))
            if proof.scope is not ScopeVerdict.VALID:
                return FixtureTerminalError(FixtureTerminalStatus.INVALID_SCOPE)
            if proof.contradiction is ContradictionVerdict.PRESENT:
                semantic = ClaimAssessment.CONTRADICTED
            else:
                semantic = {
                    SupportVerdict.SUPPORTED: ClaimAssessment.SUPPORTED,
                    SupportVerdict.UNSUPPORTED: ClaimAssessment.UNSUPPORTED,
                    SupportVerdict.UNKNOWN: ClaimAssessment.UNASSESSED,
                }[proof.semantic_support]
            complete = proof.citations is CitationVerdict.COMPLETE
            if proof.abstention is not AbstentionVerdict.NOT_REQUIRED:
                return FixtureVerificationWithheld(semantic, complete, proof)
            return PipelineOutcome(
                self.pipeline_id, "verified_fixture_answer", answer=draft.text,
                provenance=Provenance.VERIFIED_FIXTURE, enough_evidence=True,
                complete_citations=complete, semantic_assessment=semantic, verification=proof,
            )
        verdict = self.verifier(draft, included_ids)
        if not verdict.complete_citations or verdict.semantic_assessment is not ClaimAssessment.SUPPORTED:
            return FixtureVerificationWithheld(verdict.semantic_assessment, verdict.complete_citations)
        return PipelineOutcome(
            self.pipeline_id, "verified_fixture_answer", answer=draft.text,
            provenance=Provenance.VERIFIED_FIXTURE,
            enough_evidence=True,
            complete_citations=verdict.complete_citations,
            semantic_assessment=verdict.semantic_assessment,
        )


PipelinePlan = LegacyPlan | RetrievalPlan


@dataclass(frozen=True)
class PipelineRegistry:
    """A/B/D execution plans. G can only be a terminal result of a retrieval plan."""

    legacy: LegacyPlan
    fast: RetrievalPlan
    hierarchical: RetrievalPlan

    def __post_init__(self) -> None:
        if self.fast.pipeline_id != "B" or self.hierarchical.pipeline_id != "D":
            raise ValueError("fixture registry requires B and D retrieval plans")
        if self.fast.on_insufficient is not None:
            raise ValueError("fixture plan B cannot fall back to another retrieval plan")
        if self.hierarchical.on_insufficient is not self.fast:
            object.__setattr__(self, "hierarchical", replace(self.hierarchical, on_insufficient=self.fast))

    def as_dict(self) -> dict[str, PipelinePlan]:
        """Return executable A/B/D plans without exposing the internal registry."""
        return {"A": self.legacy, "B": self.fast, "D": self.hierarchical}

    def with_retrieval_overrides(
        self,
        pipeline_id: Literal["B", "D"],
        *,
        retriever: Retriever | None = None,
        reranker: Reranker | None = None,
    ) -> PipelineRegistry:
        if pipeline_id not in ("B", "D"):
            raise ValueError("only B and D accept retrieval overrides")
        plan = self.fast if pipeline_id == "B" else self.hierarchical
        updated = replace(
            plan,
            retriever=plan.retriever if retriever is None else retriever,
            reranker=plan.reranker if reranker is None else reranker,
        )
        return replace(self, fast=updated) if pipeline_id == "B" else replace(self, hierarchical=updated)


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
        context, tuple(
            ClaimFixture(ClaimAssessment.SUPPORTED, (item.evidence_id,), ContradictionVerdict.ABSENT)
            for item in evidence
        ),
    )


def _contains_linked_hierarchy(evidence: tuple[FixtureEvidence, ...]) -> bool:
    headings = {(item.source_id, item.section_id) for item in evidence if item.kind == "heading"}
    return any(item.kind == "passage" and (item.source_id, item.section_id) in headings for item in evidence)


def fixture_registry(
    legacy: Callable[[FixtureRequest], str], *, use_shared_verification: bool = False,
) -> PipelineRegistry:
    catalog = MappingProxyType({item.evidence_id: item for item in _FIXTURES})
    fast = RetrievalPlan(
        pipeline_id="B",
        retriever=_fast_retriever,
        reranker=_lexical_fixture_reranker,
        context_builder=_fixture_context,
        generator=_passage_excerpts,
        verifier=fixture_verifier,
        trusted_catalog=catalog,
        enough=bool,
        shared_verifier=verify_claims if use_shared_verification else None,
    )
    hierarchical = replace(
        fast, pipeline_id="D", retriever=_hierarchical_retriever,
        enough=_contains_linked_hierarchy,
    )
    return PipelineRegistry(LegacyPlan(legacy), fast, hierarchical)


def fixture_plans(legacy: Callable[[FixtureRequest], str]) -> dict[str, PipelinePlan]:
    return fixture_registry(legacy).as_dict()


def _fixture_context(evidence: tuple[FixtureEvidence, ...]) -> FixtureContext:
    return FixtureContext(
        "\n".join(item.text for item in evidence), tuple(item.evidence_id for item in evidence),
    )
