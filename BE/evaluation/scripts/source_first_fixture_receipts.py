"""Synthetic-only checks for an invented source-first receipt ledger.

This is not the review UI, an importer, a source authorization check, or an
annotation validator. Public metadata is not evidence of completed ratings.
No file, packet, label, or answer is read. The caller must pass invented input
with the fixture: ID namespace; this function is not for production data.
"""
from __future__ import annotations

import re
from typing import Any

_ID = re.compile(r"fixture:[a-z0-9][a-z0-9_-]{0,47}")
_DIGEST = re.compile(r"[0-9a-f]{64}")
_KEYS = {
    "case", "split", "reviewer", "scope", "source_ids", "version",
    "lock_order", "lock_digest", "reveal_order", "reveal_lock_digest",
    "first_view", "raw_rating_ref", "adjudication_ref",
}


def _matches(pattern: re.Pattern[str], value: Any) -> bool:
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _order(value: Any) -> bool:
    return type(value) is int and value > 0


def verify_fixture(rows: Any, *, confirmed_fixture_reviewers: Any) -> list[str]:
    """Return deduplicated fixed reason codes; no raw values are included."""
    if not isinstance(rows, list) or not rows:
        return ["FIXTURE_MISSING"]
    if (not isinstance(confirmed_fixture_reviewers, tuple) or
            not all(_matches(_ID, x) for x in confirmed_fixture_reviewers)):
        return ["FIXTURE_ROSTER_INVALID"]
    reviewers = set(confirmed_fixture_reviewers)
    if len(reviewers) != len(confirmed_fixture_reviewers):
        return ["FIXTURE_REVIEWER_ID_DUPLICATE"]
    issues: set[str] = set()
    reviewed: set[tuple[str, str]] = set()
    rating_refs: set[str] = set()
    sources: dict[str, str] = {}
    cases: dict[str, tuple[str, str, frozenset[str], str]] = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != _KEYS:
            issues.add("FIXTURE_FIELDS_INVALID")
            continue
        values = (row["case"], row["reviewer"], row["scope"], row["version"], row["raw_rating_ref"])
        source_ids = row["source_ids"]
        split = row["split"]
        adj = row["adjudication_ref"]
        if (not all(_matches(_ID, x) for x in values) or
                not isinstance(source_ids, list) or not source_ids or
                not all(_matches(_ID, v) for v in source_ids) or
                (adj is not None and not _matches(_ID, adj)) or
                split not in ("development", "candidate-test")):
            issues.add("FIXTURE_METADATA_INVALID")
            continue
        case, reviewer, scope, version, raw = values
        if reviewer not in reviewers:
            issues.add("FIXTURE_REVIEWER_UNCONFIRMED")
        if (case, reviewer) in reviewed:
            issues.add("FIXTURE_REVIEWER_ID_DUPLICATE_FOR_CASE")
        reviewed.add((case, reviewer))
        if raw in rating_refs or raw == adj:
            issues.add("FIXTURE_RAW_RATING_NOT_SEPARATE")
        rating_refs.add(raw)
        if row["first_view"] != "source_only":
            issues.add("FIXTURE_NOT_SOURCE_FIRST")
        source_set = frozenset(source_ids)
        if len(source_ids) != len(source_set):
            issues.add("FIXTURE_SOURCE_DUPLICATE")
        case_identity = (split, scope, source_set, version)
        if case in cases and cases[case] != case_identity:
            issues.add("FIXTURE_CASE_IDENTITY_CONFLICT")
        cases[case] = case_identity
        for source in source_set:
            if source in sources and sources[source] != split:
                issues.add("FIXTURE_SOURCE_OVERLAPS_SPLITS")
            sources[source] = split
        lock = row["lock_order"]
        reveal = row["reveal_order"]
        digest = row["lock_digest"]
        reveal_digest = row["reveal_lock_digest"]
        if not _order(lock) or not _matches(_DIGEST, digest):
            issues.add("FIXTURE_LOCK_INVALID")
        if reveal is not None and (not _order(reveal) or not _order(lock) or reveal <= lock):
            issues.add("FIXTURE_REVEAL_BEFORE_LOCK")
        if ((reveal is None and reveal_digest is not None) or
                (reveal is not None and (not _matches(_DIGEST, reveal_digest) or reveal_digest != digest))):
            issues.add("FIXTURE_REVEAL_LOCK_MISMATCH")
    # Adjudication may be shared across two ratings for a case, but must not
    # reuse any raw rating reference, including one appearing in a later row.
    if any(isinstance(r, dict) and _matches(_ID, r.get("adjudication_ref")) and
           r["adjudication_ref"] in rating_refs for r in rows):
        issues.add("FIXTURE_RAW_RATING_NOT_SEPARATE")
    return sorted(issues)
