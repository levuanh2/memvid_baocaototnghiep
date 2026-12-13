"""Shared offline verification stages for synthetic Round 4 fixtures only.

Scope/catalog inputs and claim annotations are fixture assertions, not serving policy,
model judgments, or ground truth. No stage examines arbitrary text for semantic support.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class ClaimAssessment(StrEnum):
    """Labels provided by the fixture author; no text is graded here."""

    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"
    CONTRADICTED = "contradicted"
    UNASSESSED = "unassessed"


class ScopeVerdict(StrEnum):
    VALID = "valid"
    INVALID = "invalid"
    UNKNOWN = "unknown"


class ProvenanceVerdict(StrEnum):
    VERIFIED_FIXTURE = "verified_fixture"
    INVALID = "invalid"
    UNKNOWN = "unknown"


class SufficiencyVerdict(StrEnum):
    SUFFICIENT = "sufficient"
    INSUFFICIENT = "insufficient"
    UNKNOWN = "unknown"


class CitationVerdict(StrEnum):
    COMPLETE = "complete"
    INCOMPLETE = "incomplete"
    INVALID = "invalid"
    UNKNOWN = "unknown"


class SupportVerdict(StrEnum):
    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"
    UNKNOWN = "unknown"


class ContradictionVerdict(StrEnum):
    ABSENT = "absent"
    PRESENT = "present"
    UNKNOWN = "unknown"


class AbstentionVerdict(StrEnum):
    NOT_REQUIRED = "not_required"
    REQUIRED = "required"


class AbstentionReason(StrEnum):
    INVALID_PROVENANCE = "invalid_provenance"
    INVALID_CITATIONS = "invalid_citations"
    CONTRADICTION = "contradiction"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    INCOMPLETE_CITATIONS = "incomplete_citations"
    UNSUPPORTED_CLAIMS = "unsupported_claims"
    UNKNOWN_SCOPE = "unknown_scope"
    UNKNOWN_PROVENANCE = "unknown_provenance"
    UNKNOWN_SUFFICIENCY = "unknown_sufficiency"
    UNKNOWN_CITATIONS = "unknown_citations"
    UNKNOWN_SEMANTIC_SUPPORT = "unknown_semantic_support"
    UNKNOWN_CONTRADICTION = "unknown_contradiction"


class VerificationEvidence(Protocol):
    """Structural contract; the catalog compares the whole immutable fixture object."""

    @property
    def evidence_id(self) -> str: ...

    @property
    def source_id(self) -> str: ...


@dataclass(frozen=True)
class ClaimFixture:
    assessment: ClaimAssessment
    citation_ids: tuple[str, ...] = ()
    contradiction: ContradictionVerdict = ContradictionVerdict.UNKNOWN


@dataclass(frozen=True)
class EvidenceVerification:
    scope: ScopeVerdict
    provenance: ProvenanceVerdict
    sufficiency: SufficiencyVerdict
    evidence_ids: frozenset[str]

    @property
    def can_generate(self) -> bool:
        """Strict fixture preflight; missing proof never permits generation."""
        return (self.scope is ScopeVerdict.VALID
                and self.provenance is ProvenanceVerdict.VERIFIED_FIXTURE
                and self.sufficiency is SufficiencyVerdict.SUFFICIENT)


@dataclass(frozen=True)
class VerificationVerdict:
    scope: ScopeVerdict
    provenance: ProvenanceVerdict
    sufficiency: SufficiencyVerdict
    citations: CitationVerdict
    semantic_support: SupportVerdict
    contradiction: ContradictionVerdict
    abstention: AbstentionVerdict | None
    reasons: tuple[AbstentionReason, ...]


def _known_id(value: str) -> bool:
    return isinstance(value, str) and bool(value.strip()) and value == value.strip()


def verify_evidence(
    evidence: Sequence[VerificationEvidence],
    *,
    allowed_source_ids: frozenset[str] | None,
    trusted_catalog: Mapping[str, VerificationEvidence] | None,
    required_evidence_ids: frozenset[str] | None = None,
    structurally_sufficient: bool | None = None,
) -> EvidenceVerification:
    """Check pre-generation properties without inspecting a draft.

    None is missing authorization/catalog/policy information, not an empty grant or
    empty catalog. Sufficiency is an independent structural observation about coverage
    of required IDs or an explicitly injected policy; it is never a semantic verdict.
    For citation assessment, pass only the evidence actually available to the generator.
    """
    ids = tuple(item.evidence_id for item in evidence)
    sources = tuple(item.source_id for item in evidence)
    known_ids = frozenset(evidence_id for evidence_id in ids if _known_id(evidence_id))
    if any(not _known_id(source) for source in sources) or (
        allowed_source_ids is not None and not set(sources).issubset(allowed_source_ids)
    ):
        scope = ScopeVerdict.INVALID
    elif allowed_source_ids is None:
        scope = ScopeVerdict.UNKNOWN
    else:
        scope = ScopeVerdict.VALID

    if len(known_ids) != len(ids) or (
        trusted_catalog is not None and any(trusted_catalog.get(item.evidence_id) != item for item in evidence)
    ):
        provenance = ProvenanceVerdict.INVALID
    elif not evidence or trusted_catalog is None:
        provenance = ProvenanceVerdict.UNKNOWN
    else:
        provenance = ProvenanceVerdict.VERIFIED_FIXTURE

    if not evidence or structurally_sufficient is False or (
        required_evidence_ids is not None and not required_evidence_ids.issubset(known_ids)
    ):
        sufficiency = SufficiencyVerdict.INSUFFICIENT
    elif structurally_sufficient is True or required_evidence_ids:
        sufficiency = SufficiencyVerdict.SUFFICIENT
    else:
        sufficiency = SufficiencyVerdict.UNKNOWN

    return EvidenceVerification(scope, provenance, sufficiency, known_ids)


def _citation_checks(
    claims: tuple[ClaimFixture, ...], evidence_ids: frozenset[str],
) -> tuple[bool, bool]:
    complete = bool(claims) and all(claim.citation_ids for claim in claims)
    in_evidence = all(
        _known_id(citation) and citation in evidence_ids
        for claim in claims
        for citation in claim.citation_ids
    )
    return complete, in_evidence


def verify_claims(
    claims: tuple[ClaimFixture, ...] | None, *, evidence: EvidenceVerification
) -> VerificationVerdict:
    """Assess fixture annotations, separating retrieval abstention from withholding.

    None means the claim step was not run, whereas an empty assessed claim list
    cannot give complete citation coverage. An authored support label never implies
    contradiction was evaluated; explicit ABSENT is required for that axis.
    """
    if evidence.scope is ScopeVerdict.INVALID:
        # Authorization failure is terminal; never assess or score it as abstention.
        return VerificationVerdict(
            evidence.scope, evidence.provenance, evidence.sufficiency, CitationVerdict.UNKNOWN,
            SupportVerdict.UNKNOWN, ContradictionVerdict.UNKNOWN, None, (),
        )
    if claims is None:
        citations = CitationVerdict.UNKNOWN
    else:
        complete, mapped = _citation_checks(claims, evidence.evidence_ids)
        if not mapped:
            citations = CitationVerdict.INVALID
        elif complete:
            citations = CitationVerdict.COMPLETE
        else:
            citations = CitationVerdict.INCOMPLETE

    support_labels = {claim.assessment for claim in claims or ()}
    if ClaimAssessment.UNSUPPORTED in support_labels:
        support = SupportVerdict.UNSUPPORTED
    elif support_labels == {ClaimAssessment.SUPPORTED}:
        support = SupportVerdict.SUPPORTED
    else:
        support = SupportVerdict.UNKNOWN

    conflicts = {
        ContradictionVerdict.PRESENT if claim.assessment is ClaimAssessment.CONTRADICTED
        else claim.contradiction
        for claim in claims or ()
    }
    if ContradictionVerdict.PRESENT in conflicts:
        contradiction = ContradictionVerdict.PRESENT
    elif conflicts == {ContradictionVerdict.ABSENT}:
        contradiction = ContradictionVerdict.ABSENT
    else:
        contradiction = ContradictionVerdict.UNKNOWN

    # Known failures are ordered before unknowns. No stage can erase another one's result.
    reasons = tuple(reason for triggered, reason in (
        (evidence.provenance is ProvenanceVerdict.INVALID, AbstentionReason.INVALID_PROVENANCE),
        (citations is CitationVerdict.INVALID, AbstentionReason.INVALID_CITATIONS),
        (contradiction is ContradictionVerdict.PRESENT, AbstentionReason.CONTRADICTION),
        (evidence.sufficiency is SufficiencyVerdict.INSUFFICIENT, AbstentionReason.INSUFFICIENT_EVIDENCE),
        (citations is CitationVerdict.INCOMPLETE, AbstentionReason.INCOMPLETE_CITATIONS),
        (support is SupportVerdict.UNSUPPORTED, AbstentionReason.UNSUPPORTED_CLAIMS),
        (evidence.scope is ScopeVerdict.UNKNOWN, AbstentionReason.UNKNOWN_SCOPE),
        (evidence.provenance is ProvenanceVerdict.UNKNOWN, AbstentionReason.UNKNOWN_PROVENANCE),
        (evidence.sufficiency is SufficiencyVerdict.UNKNOWN, AbstentionReason.UNKNOWN_SUFFICIENCY),
        (citations is CitationVerdict.UNKNOWN, AbstentionReason.UNKNOWN_CITATIONS),
        (support is SupportVerdict.UNKNOWN, AbstentionReason.UNKNOWN_SEMANTIC_SUPPORT),
        (contradiction is ContradictionVerdict.UNKNOWN, AbstentionReason.UNKNOWN_CONTRADICTION),
    ) if triggered)
    if not reasons:
        abstention = AbstentionVerdict.NOT_REQUIRED
    elif (
        claims is None
        and evidence.scope is ScopeVerdict.VALID
        and evidence.provenance is not ProvenanceVerdict.INVALID
        and evidence.sufficiency is SufficiencyVerdict.INSUFFICIENT
    ):
        abstention = AbstentionVerdict.REQUIRED
    else:
        # Policy withheld (or preflight not confirmed), not a retrieval abstention.
        abstention = None
    return VerificationVerdict(evidence.scope, evidence.provenance, evidence.sufficiency,
                               citations, support, contradiction, abstention, reasons)


@dataclass(frozen=True)
class FixtureVerdict:
    """Legacy B/D adapter result; evidence_sufficient has historical composite semantics."""

    semantic_assessment: ClaimAssessment
    citations_complete: bool
    citations_within_fixture: bool
    evidence_sufficient: bool
    would_abstain: bool


def assess_claim_fixtures(
    claims: tuple[ClaimFixture, ...], *, evidence_ids: frozenset[str]
) -> FixtureVerdict:
    """Preserve historical B/D behavior; use verify_evidence/verify_claims for new plans."""
    labels = {claim.assessment for claim in claims}
    if ClaimAssessment.CONTRADICTED in labels or any(
        claim.contradiction is ContradictionVerdict.PRESENT for claim in claims
    ):
        semantic = ClaimAssessment.CONTRADICTED
    elif ClaimAssessment.UNSUPPORTED in labels:
        semantic = ClaimAssessment.UNSUPPORTED
    elif labels == {ClaimAssessment.SUPPORTED}:
        semantic = ClaimAssessment.SUPPORTED
    else:
        semantic = ClaimAssessment.UNASSESSED
    complete, in_evidence = _citation_checks(claims, evidence_ids)
    sufficient = semantic is ClaimAssessment.SUPPORTED and complete and in_evidence
    return FixtureVerdict(semantic, complete, in_evidence, sufficient, not sufficient)
