"""Deterministic decision fixtures, not a semantic verifier or a serving gate."""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class ClaimAssessment(StrEnum):
    """Labels provided by the fixture author; no text is graded here."""

    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"
    CONTRADICTED = "contradicted"
    UNASSESSED = "unassessed"


@dataclass(frozen=True)
class ClaimFixture:
    assessment: ClaimAssessment
    citation_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class FixtureVerdict:
    semantic_assessment: ClaimAssessment
    citations_complete: bool
    citations_within_fixture: bool
    evidence_sufficient: bool
    would_abstain: bool


def assess_claim_fixtures(
    claims: tuple[ClaimFixture, ...], *, evidence_ids: frozenset[str]
) -> FixtureVerdict:
    """Exercise policy outcomes before selecting a real semantic verifier.

    Membership here is synthetic evidence identity matching. It does not attest
    to runtime authorization or prove that the referenced text supports a claim.
    """
    labels = {claim.assessment for claim in claims}
    if ClaimAssessment.CONTRADICTED in labels:
        semantic = ClaimAssessment.CONTRADICTED
    elif ClaimAssessment.UNSUPPORTED in labels:
        semantic = ClaimAssessment.UNSUPPORTED
    elif claims and labels == {ClaimAssessment.SUPPORTED}:
        semantic = ClaimAssessment.SUPPORTED
    else:
        semantic = ClaimAssessment.UNASSESSED
    complete = bool(claims) and all(claim.citation_ids for claim in claims)
    in_evidence = all(citation in evidence_ids for claim in claims for citation in claim.citation_ids)
    sufficient = semantic == ClaimAssessment.SUPPORTED and complete and in_evidence
    return FixtureVerdict(semantic, complete, in_evidence, sufficient, not sufficient)
