"""Synthetic control cases for the shared, offline Round 4 verification contract."""
from __future__ import annotations

import unittest
from dataclasses import replace

from evaluation.round4_pipeline_fixture import FixtureEvidence
from evaluation.round4_verification_fixture import (
    AbstentionReason,
    AbstentionVerdict,
    CitationVerdict,
    ClaimAssessment,
    ClaimFixture,
    ContradictionVerdict,
    ProvenanceVerdict,
    ScopeVerdict,
    SufficiencyVerdict,
    SupportVerdict,
    assess_claim_fixtures,
    verify_claims,
    verify_evidence,
)


GUIDE = FixtureEvidence("guide-stage", "guide", "intro", "passage", "Có hai giai đoạn.")
APPENDIX = FixtureEvidence("appendix-example", "appendix", "example", "passage", "Phụ lục nêu một ví dụ.")
CATALOG = {item.evidence_id: item for item in (GUIDE, APPENDIX)}
BOTH_SOURCES = frozenset({"guide", "appendix"})
BOTH_IDS = frozenset(CATALOG)
SUPPORTED = ClaimFixture(ClaimAssessment.SUPPORTED, (GUIDE.evidence_id,), ContradictionVerdict.ABSENT)


class VerificationFixtureTests(unittest.TestCase):
    def test_known_scope_provenance_and_coverage_have_positive_fixture_outcome(self):
        evidence = verify_evidence((GUIDE, APPENDIX), allowed_source_ids=BOTH_SOURCES,
                                   trusted_catalog=CATALOG, required_evidence_ids=BOTH_IDS)
        self.assertTrue(evidence.can_generate)
        result = verify_claims(
            (SUPPORTED, replace(SUPPORTED, citation_ids=(APPENDIX.evidence_id,))),
            evidence=evidence,
        )
        self.assertEqual(result.scope, ScopeVerdict.VALID)
        self.assertEqual(result.provenance, ProvenanceVerdict.VERIFIED_FIXTURE)
        self.assertEqual(result.sufficiency, SufficiencyVerdict.SUFFICIENT)
        self.assertEqual(result.citations, CitationVerdict.COMPLETE)
        self.assertEqual(result.semantic_support, SupportVerdict.SUPPORTED)
        self.assertEqual(result.contradiction, ContradictionVerdict.ABSENT)
        self.assertEqual(result.abstention, AbstentionVerdict.NOT_REQUIRED)
        self.assertEqual(result.reasons, ())

    def test_missing_scope_and_explicit_empty_scope_are_distinct(self):
        options = {"trusted_catalog": CATALOG, "structurally_sufficient": True}
        unknown = verify_evidence((GUIDE,), allowed_source_ids=None, **options)
        invalid = verify_evidence((GUIDE,), allowed_source_ids=frozenset(), **options)
        self.assertEqual(unknown.scope, ScopeVerdict.UNKNOWN)
        self.assertEqual(invalid.scope, ScopeVerdict.INVALID)
        self.assertEqual(invalid.provenance, ProvenanceVerdict.VERIFIED_FIXTURE)
        self.assertFalse(unknown.can_generate)
        self.assertFalse(invalid.can_generate)
        self.assertEqual(verify_claims((SUPPORTED,), evidence=unknown).reasons,
                         (AbstentionReason.UNKNOWN_SCOPE,))
        self.assertEqual(verify_claims((SUPPORTED,), evidence=invalid).reasons,
                         (AbstentionReason.INVALID_SCOPE,))

    def test_missing_catalog_and_known_catalog_mismatch_are_distinct(self):
        options = {"allowed_source_ids": BOTH_SOURCES, "structurally_sufficient": True}
        unknown = verify_evidence((GUIDE,), trusted_catalog=None, **options)
        absent = verify_evidence((GUIDE,), trusted_catalog={}, **options)
        different_fixture_version = replace(GUIDE, text="A different fixture revision.")
        mismatched = verify_evidence((different_fixture_version,), trusted_catalog=CATALOG, **options)
        self.assertEqual(unknown.provenance, ProvenanceVerdict.UNKNOWN)
        self.assertEqual(absent.provenance, ProvenanceVerdict.INVALID)
        self.assertEqual(mismatched.provenance, ProvenanceVerdict.INVALID)
        self.assertEqual(mismatched.scope, ScopeVerdict.VALID)
        self.assertEqual(verify_claims((SUPPORTED,), evidence=unknown).reasons,
                         (AbstentionReason.UNKNOWN_PROVENANCE,))
        self.assertEqual(verify_claims((SUPPORTED,), evidence=absent).reasons,
                         (AbstentionReason.INVALID_PROVENANCE,))

    def test_duplicate_fixture_ids_are_not_a_positive_provenance_proof(self):
        evidence = verify_evidence((GUIDE, GUIDE), allowed_source_ids=BOTH_SOURCES,
                                   trusted_catalog=CATALOG, structurally_sufficient=True)
        self.assertFalse(evidence.can_generate)
        self.assertEqual(evidence.provenance, ProvenanceVerdict.INVALID)
        self.assertEqual(verify_claims((SUPPORTED,), evidence=evidence).reasons,
                         (AbstentionReason.INVALID_PROVENANCE,))

    def test_document_coverage_and_unknown_policy_do_not_borrow_from_claim_labels(self):
        options = {"allowed_source_ids": BOTH_SOURCES, "trusted_catalog": CATALOG}
        unknown = verify_evidence((GUIDE,), **options)
        inadequate = verify_evidence((GUIDE,), required_evidence_ids=BOTH_IDS, **options)
        explicit_denial = verify_evidence((GUIDE, APPENDIX), required_evidence_ids=BOTH_IDS,
                                          structurally_sufficient=False, **options)
        self.assertEqual(unknown.sufficiency, SufficiencyVerdict.UNKNOWN)
        self.assertEqual(inadequate.sufficiency, SufficiencyVerdict.INSUFFICIENT)
        self.assertEqual(explicit_denial.sufficiency, SufficiencyVerdict.INSUFFICIENT)
        self.assertEqual(verify_claims((SUPPORTED,), evidence=unknown).reasons,
                         (AbstentionReason.UNKNOWN_SUFFICIENCY,))
        result = verify_claims((SUPPORTED,), evidence=inadequate)
        self.assertEqual(result.semantic_support, SupportVerdict.SUPPORTED)
        self.assertEqual(result.reasons, (AbstentionReason.INSUFFICIENT_EVIDENCE,))

    def test_no_evidence_is_insufficient_not_invented_positive_proof(self):
        evidence = verify_evidence((), allowed_source_ids=frozenset(), trusted_catalog=CATALOG,
                                   structurally_sufficient=True)
        result = verify_claims(None, evidence=evidence)
        self.assertEqual(result.scope, ScopeVerdict.VALID)
        self.assertEqual(result.provenance, ProvenanceVerdict.UNKNOWN)
        self.assertEqual(result.sufficiency, SufficiencyVerdict.INSUFFICIENT)
        self.assertEqual(result.citations, CitationVerdict.UNKNOWN)
        self.assertEqual(result.reasons[0], AbstentionReason.INSUFFICIENT_EVIDENCE)

    def test_citation_must_name_the_actual_post_ranking_evidence(self):
        evidence = self._guide_only()
        not_used = replace(SUPPORTED, citation_ids=(APPENDIX.evidence_id,))
        invalid = verify_claims((SUPPORTED, not_used), evidence=evidence)
        incomplete = verify_claims((replace(SUPPORTED, citation_ids=()),), evidence=evidence)
        self.assertEqual(invalid.provenance, ProvenanceVerdict.VERIFIED_FIXTURE)
        self.assertEqual(invalid.citations, CitationVerdict.INVALID)
        self.assertEqual(invalid.reasons, (AbstentionReason.INVALID_CITATIONS,))
        self.assertEqual(incomplete.citations, CitationVerdict.INCOMPLETE)
        self.assertEqual(incomplete.reasons, (AbstentionReason.INCOMPLETE_CITATIONS,))

    def test_unassessed_citations_differ_from_assessed_empty_claims(self):
        evidence = self._guide_only()
        self.assertEqual(verify_claims(None, evidence=evidence).citations, CitationVerdict.UNKNOWN)
        self.assertEqual(verify_claims((), evidence=evidence).citations, CitationVerdict.INCOMPLETE)

    def test_provenance_and_complete_citations_do_not_prove_semantics(self):
        evidence = self._guide_only()
        unassessed = replace(SUPPORTED, assessment=ClaimAssessment.UNASSESSED)
        result = verify_claims((unassessed,), evidence=evidence)
        self.assertEqual(result.provenance, ProvenanceVerdict.VERIFIED_FIXTURE)
        self.assertEqual(result.citations, CitationVerdict.COMPLETE)
        self.assertEqual(result.sufficiency, SufficiencyVerdict.SUFFICIENT)
        self.assertEqual(result.semantic_support, SupportVerdict.UNKNOWN)
        self.assertEqual(result.reasons, (AbstentionReason.UNKNOWN_SEMANTIC_SUPPORT,))
        self.assertEqual(result.abstention, AbstentionVerdict.REQUIRED)

    def test_support_and_contradiction_can_coexist_without_publication(self):
        evidence = self._guide_only()
        conflict = replace(SUPPORTED, contradiction=ContradictionVerdict.PRESENT)
        result = verify_claims((SUPPORTED, conflict), evidence=evidence)
        self.assertEqual(result.semantic_support, SupportVerdict.SUPPORTED)
        self.assertEqual(result.contradiction, ContradictionVerdict.PRESENT)
        self.assertEqual(result.reasons, (AbstentionReason.CONTRADICTION,))
        self.assertEqual(result.abstention, AbstentionVerdict.REQUIRED)

    def test_no_conflict_label_is_unknown_not_absent(self):
        evidence = self._guide_only()
        incomplete = replace(SUPPORTED, contradiction=ContradictionVerdict.UNKNOWN)
        result = verify_claims((SUPPORTED, incomplete), evidence=evidence)
        self.assertEqual(result.contradiction, ContradictionVerdict.UNKNOWN)
        self.assertEqual(result.reasons, (AbstentionReason.UNKNOWN_CONTRADICTION,))
        self.assertEqual(result.abstention, AbstentionVerdict.REQUIRED)

    def test_explicit_unsupported_claim_does_not_imply_a_contradiction(self):
        evidence = self._guide_only()
        unsupported = replace(SUPPORTED, assessment=ClaimAssessment.UNSUPPORTED)
        result = verify_claims((SUPPORTED, unsupported), evidence=evidence)
        self.assertEqual(result.semantic_support, SupportVerdict.UNSUPPORTED)
        self.assertEqual(result.contradiction, ContradictionVerdict.ABSENT)
        self.assertEqual(result.reasons, (AbstentionReason.UNSUPPORTED_CLAIMS,))

    def test_legacy_labeled_adapter_retains_existing_behavior(self):
        old = ClaimFixture(ClaimAssessment.SUPPORTED, (GUIDE.evidence_id,))
        legacy = assess_claim_fixtures((old,), evidence_ids=frozenset({GUIDE.evidence_id}))
        self.assertTrue(legacy.evidence_sufficient)
        self.assertFalse(legacy.would_abstain)
        self.assertEqual(verify_claims((old,), evidence=self._guide_only()).abstention,
                         AbstentionVerdict.REQUIRED)

    @staticmethod
    def _guide_only():
        return verify_evidence((GUIDE,), allowed_source_ids=BOTH_SOURCES, trusted_catalog=CATALOG,
                               required_evidence_ids=frozenset({GUIDE.evidence_id}))


if __name__ == "__main__":
    unittest.main()
