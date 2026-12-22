"""Prepare and validate a paired Round 4 benchmark plan; never execute it."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

PLAN_SCHEMA = "studymap-round4-benchmark-plan-v2"
DIGEST_FIELDS = (
    "corpus_manifest_sha256",
    "evaluation_set_manifest_sha256",
    "index_snapshot_manifest_sha256",
    "protocol_manifest_sha256",
)
IDENTITY_FIELDS = frozenset((*DIGEST_FIELDS, "prototype_git_sha", "split"))
SPLITS = frozenset(("synthetic", "development", "held_out"))
SHA256 = re.compile(r"[0-9a-f]{64}")
GIT_SHA = re.compile(r"[0-9a-f]{40}")

# All arms share the same unconditional authorization and publication policies.
# The optional verifier here denotes the *additional research treatment*.
_ARM_SPECS = (
    ("legacy", "disabled", "A", False),
    ("fixed", "fixed", "B", False),
    ("adaptive", "adaptive", None, False),
    ("adaptive_with_verification", "adaptive", None, True),
)


def _digest(payload: dict) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _matches(pattern: re.Pattern, value: object) -> bool:
    return type(value) is str and pattern.fullmatch(value) is not None


def _validate_identity(identity: dict) -> None:
    if type(identity) is not dict or set(identity) != IDENTITY_FIELDS:
        raise ValueError("provide exactly the frozen identity fields")
    for key in DIGEST_FIELDS:
        if not _matches(SHA256, identity[key]):
            raise ValueError(f"{key} must be a lowercase SHA-256 digest")
    if not _matches(GIT_SHA, identity["prototype_git_sha"]):
        raise ValueError("prototype_git_sha must be an exact lowercase commit SHA")
    if type(identity["split"]) is not str or identity["split"] not in SPLITS:
        raise ValueError("split must be synthetic, development, or held_out")


def build_plan(identity: dict) -> dict:
    """Build four reproducible configs referencing one shared identity."""
    _validate_identity(identity)
    identity = dict(identity)
    shared_sha = _digest(identity)
    payload = {
        "schema_version": PLAN_SCHEMA,
        "state": "PREPARED_NOT_RUN",
        "shared_identity": identity,
        "shared_identity_sha256": shared_sha,
        # A shared config lock does not observe stage-level execution parity.
        # Do not convert synthetic successes into a verifier-only estimand.
        "comparison_contract": {
            "adaptive_vs_fixed": "adaptive_vs_fixed_b",
            "adaptive_verification": "verification_policy_bundle",
            "primary_denominator": "all_paired_queries",
            "outcomes": ["answered", "abstained", "skipped", "failed"],
            "secondary_stratum": ["B", "D"],
            "negative_control": "A",
            "uncertainty_unit": "source_document_cluster",
        },
        "arms": [
            {
                "arm_id": arm,
                "routing_mode": routing,
                "fixed_pipeline_id": pipeline,
                "additional_verification": verify,
                "shared_identity_sha256": shared_sha,
            }
            for arm, routing, pipeline, verify in _ARM_SPECS
        ],
    }
    return {**payload, "plan_sha256": _digest(payload)}


def validate_plan(plan: dict, *, expected_plan_sha256: str) -> None:
    """Fail on drift, even when an edited plan has had its digests recomputed."""
    if not _matches(SHA256, expected_plan_sha256):
        raise ValueError("an independently recorded expected plan SHA-256 is required")
    if type(plan) is not dict:
        raise ValueError("plan must be a JSON object")
    # Rebuilding from one source of truth rejects unknown and arm-specific fields.
    # Compare canonical digests rather than Python equality (True == 1).
    expected = build_plan(plan.get("shared_identity"))
    if _digest(plan) != _digest(expected):
        raise ValueError("plan differs from the canonical four-arm configuration")
    if expected["plan_sha256"] != expected_plan_sha256:
        raise ValueError("plan does not match the independently recorded SHA-256")


def _strict_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON property")
        result[key] = value
    return result


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_strict_object)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare", help="generate the four-arm plan from identity metadata")
    prepare.add_argument("identity", type=Path)
    validate = commands.add_parser("validate", help="verify the plan against its recorded digest")
    validate.add_argument("plan", type=Path)
    validate.add_argument("--expected-plan-sha256", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            print(json.dumps(build_plan(_read_json(args.identity)), indent=2, sort_keys=True))
        else:
            validate_plan(_read_json(args.plan), expected_plan_sha256=args.expected_plan_sha256)
            print("Valid four-arm plan (PREPARED_NOT_RUN)")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
