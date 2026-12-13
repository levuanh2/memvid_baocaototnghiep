from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from evaluation.round4_benchmark import build_plan, validate_plan


def _identity() -> dict:
    return {
        "corpus_manifest_sha256": "1" * 64,
        "evaluation_set_manifest_sha256": "2" * 64,
        "index_snapshot_manifest_sha256": "3" * 64,
        "protocol_manifest_sha256": "4" * 64,
        "prototype_git_sha": "b" * 40,
        "split": "synthetic",
    }


class BenchmarkPlanTest(unittest.TestCase):
    def test_only_treatment_fields_differ_between_paired_arms(self) -> None:
        plan = build_plan(_identity())
        self.assertEqual(plan["state"], "PREPARED_NOT_RUN")
        self.assertEqual(
            [(a["arm_id"], a["routing_mode"], a["fixed_pipeline_id"], a["additional_verification"])
             for a in plan["arms"]],
            [
                ("legacy", "disabled", "A", False),
                ("fixed", "fixed", "B", False),
                ("adaptive", "adaptive", None, False),
                ("adaptive_with_verification", "adaptive", None, True),
            ],
        )
        self.assertEqual(
            {a["shared_identity_sha256"] for a in plan["arms"]},
            {plan["shared_identity_sha256"]},
        )
        self.assertEqual(build_plan(dict(reversed(tuple(_identity().items())))), plan)
        validate_plan(plan, expected_plan_sha256=plan["plan_sha256"])

    def test_arm_overrides_removed_arms_and_non_boolean_switches_fail(self) -> None:
        original = build_plan(_identity())
        for key, value in (
            ("evaluation_set_manifest_sha256", "5" * 64),
            ("model", "unpaired-model"),
            ("additional_verification", 1),
            ("shared_identity_sha256", "0" * 64),
        ):
            with self.subTest(key=key):
                plan = copy.deepcopy(original)
                plan["arms"][3][key] = value
                with self.assertRaisesRegex(ValueError, "canonical"):
                    validate_plan(plan, expected_plan_sha256=original["plan_sha256"])
        plan = copy.deepcopy(original)
        plan["arms"].pop()
        with self.assertRaisesRegex(ValueError, "canonical"):
            validate_plan(plan, expected_plan_sha256=original["plan_sha256"])

    def test_reprepared_corpus_eval_index_or_protocol_still_needs_a_new_lock(self) -> None:
        original = build_plan(_identity())
        for field in ("corpus_manifest_sha256", "evaluation_set_manifest_sha256",
                      "index_snapshot_manifest_sha256", "protocol_manifest_sha256"):
            with self.subTest(field=field):
                plan = build_plan({**_identity(), field: "a" * 64})
                with self.assertRaisesRegex(ValueError, "independently recorded"):
                    validate_plan(plan, expected_plan_sha256=original["plan_sha256"])
                validate_plan(plan, expected_plan_sha256=plan["plan_sha256"])

    def test_preregistration_does_not_allow_a_verifier_only_causal_claim(self) -> None:
        plan = build_plan(_identity())
        contract = plan["comparison_contract"]
        self.assertEqual(contract["adaptive_verification"], "verification_policy_bundle")
        self.assertEqual(contract["adaptive_vs_fixed"], "adaptive_vs_fixed_b")
        self.assertEqual(contract["primary_denominator"], "all_paired_queries")
        self.assertEqual(contract["outcomes"], ["answered", "abstained", "skipped", "failed"])
        self.assertEqual(contract["secondary_stratum"], ["B", "D"])
        self.assertEqual(contract["negative_control"], "A")
        self.assertEqual(contract["uncertainty_unit"], "source_document_cluster")

        # Even a newly calculated lock cannot turn this into a valid canonical plan.
        from evaluation.round4_benchmark import _digest

        tampered = copy.deepcopy(plan)
        tampered["comparison_contract"]["adaptive_verification"] = "verifier_only"
        tampered.pop("plan_sha256")
        edited_sha = _digest(tampered)
        with self.assertRaisesRegex(ValueError, "canonical"):
            validate_plan({**tampered, "plan_sha256": edited_sha},
                          expected_plan_sha256=edited_sha)

    def test_identity_accepts_only_opaque_pinned_metadata(self) -> None:
        for changes in (
            {"evaluation_set_path": "/do-not-open"},
            {"prototype_git_sha": "main"},
            {"corpus_manifest_sha256": "fixture-corpus"},
            {"split": "train"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                build_plan({**_identity(), **changes})

    def test_claimed_quality_results_are_not_valid_plan_fields(self) -> None:
        plan = build_plan(_identity())
        drifted = {**plan, "quality": {"accuracy": 0.99}, "state": "SUCCESS"}
        with self.assertRaisesRegex(ValueError, "canonical"):
            validate_plan(drifted, expected_plan_sha256=plan["plan_sha256"])

    def test_cli_prepares_validates_and_rejects_duplicate_keys(self) -> None:
        cli = [sys.executable, "-m", "evaluation.round4_benchmark"]
        with tempfile.TemporaryDirectory() as tmpdir:
            identity_path = Path(tmpdir) / "identity.json"
            identity_path.write_text(json.dumps(_identity()), encoding="utf-8")
            plan_path = Path(tmpdir) / "plan.json"
            prepared = subprocess.run(
                [*cli, "prepare", str(identity_path)], check=True, text=True, capture_output=True,
            )
            plan = json.loads(prepared.stdout)
            plan_path.write_text(prepared.stdout, encoding="utf-8")
            validated = subprocess.run(
                [*cli, "validate", str(plan_path), "--expected-plan-sha256", plan["plan_sha256"]],
                check=True, text=True, capture_output=True,
            )
            self.assertIn("PREPARED_NOT_RUN", validated.stdout)
            plan_path.write_text(prepared.stdout.replace('"state":', '"state": null, "state":', 1),
                                 encoding="utf-8")
            rejected = subprocess.run(
                [*cli, "validate", str(plan_path), "--expected-plan-sha256", plan["plan_sha256"]],
                text=True, capture_output=True,
            )
            self.assertEqual(rejected.returncode, 2)
            self.assertIn("duplicate JSON property", rejected.stderr)


if __name__ == "__main__":
    unittest.main()
