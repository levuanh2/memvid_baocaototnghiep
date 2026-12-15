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
_OPTIONAL_KEYS = {"adjudication_order"}


def _matches(pattern: re.Pattern[str], value: Any) -> bool:
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _order(value: Any) -> bool:
    return type(value) is int and value > 0


def verify_fixture(rows: Any, *, confirmed_fixture_reviewers: Any) -> list[str]:
    """Check a two-rater fixture using one shared event order per case.

    An absent or unusable first-pass receipt leaves its case incomplete.
    Adjudication requires an explicit event order; row order is irrelevant.
    Returns fixed reason codes, never raw values.
    """
    if not isinstance(rows, list) or not rows:
        return ["FIXTURE_MISSING"]
    if (not isinstance(confirmed_fixture_reviewers, tuple) or
            not all(_matches(_ID, x) for x in confirmed_fixture_reviewers)):
        return ["FIXTURE_ROSTER_INVALID"]
    reviewers = set(confirmed_fixture_reviewers)
    if len(reviewers) != len(confirmed_fixture_reviewers):
        return ["FIXTURE_REVIEWER_ID_DUPLICATE"]
    if len(reviewers) != 2:
        return ["FIXTURE_ROSTER_INVALID"]
    issues: set[str] = set()
    reviewed: set[tuple[str, str]] = set()
    rating_refs: set[str] = set()
    sources: dict[str, str] = {}
    cases: dict[str, tuple[str, str, frozenset[str], str]] = {}
    lock_orders: dict[str, dict[str, int]] = {}
    case_events: list[tuple[str, int, str]] = []
    for row in rows:
        if (not isinstance(row, dict) or not _KEYS.issubset(row) or
                not set(row).issubset(_KEYS | _OPTIONAL_KEYS)):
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
        if lock is None or digest is None:
            issues.add("FIXTURE_REQUIRED_LOCK_INCOMPLETE")
        if ((lock is not None and not _order(lock)) or
                (digest is not None and not _matches(_DIGEST, digest))):
            issues.add("FIXTURE_LOCK_INVALID")
        if (_order(lock) and _matches(_DIGEST, digest) and
                reviewer in reviewers and row["first_view"] == "source_only"):
            ordered = lock_orders.setdefault(case, {})
            ordered[reviewer] = max(lock, ordered.get(reviewer, 0))
        if reveal is not None and not _order(reveal):
            issues.add("FIXTURE_REVEAL_ORDER_INVALID")
        elif _order(reveal) and _order(lock) and reveal <= lock:
            issues.add("FIXTURE_REVEAL_BEFORE_LOCK")
        if ((reveal is None and reveal_digest is not None) or
                (reveal is not None and (not _matches(_DIGEST, reveal_digest) or reveal_digest != digest))):
            issues.add("FIXTURE_REVEAL_LOCK_MISMATCH")
        if _order(reveal):
            case_events.append((case, reveal, "FIXTURE_REVEAL_BEFORE_LOCK"))
        adjudication_order = row.get("adjudication_order")
        if adj is not None and adjudication_order is None:
            issues.add("FIXTURE_ADJUDICATION_ORDER_MISSING")
        elif adjudication_order is not None:
            if adj is None or not _order(adjudication_order):
                issues.add("FIXTURE_ADJUDICATION_ORDER_INVALID")
            else:
                case_events.append((case, adjudication_order, "FIXTURE_ADJUDICATION_BEFORE_LOCK"))
    for case in cases:
        if reviewers != set(lock_orders.get(case, {})):
            issues.add("FIXTURE_REQUIRED_LOCK_INCOMPLETE")
    for case, order, reason in case_events:
        if any(order <= lock for lock in lock_orders.get(case, {}).values()):
            issues.add(reason)
    # Adjudication may be shared across two ratings for a case, but must not
    # reuse any raw rating reference, including one appearing in a later row.
    if any(isinstance(r, dict) and _matches(_ID, r.get("adjudication_ref")) and
           r["adjudication_ref"] in rating_refs for r in rows):
        issues.add("FIXTURE_RAW_RATING_NOT_SEPARATE")
    return sorted(issues)


def verify_packet_coverage(
    manifest: Any, rater_exports: Any, *, confirmed_fixture_reviewers: Any,
) -> list[str]:
    """Compare synthetic per-rater export metadata against an independent manifest.

    The caller supplies the approved manifest separately from either export.
    An empty result means coverage only for this packet and split; it does not
    verify lock receipts or authorize reveal or adjudication. Use
    verify_fixture separately to check per-case receipt ordering.
    """
    if (not isinstance(confirmed_fixture_reviewers, tuple) or
            len(confirmed_fixture_reviewers) != 2 or
            not all(_matches(_ID, x) for x in confirmed_fixture_reviewers)):
        return ["FIXTURE_ROSTER_INVALID"]
    reviewers = set(confirmed_fixture_reviewers)
    if len(reviewers) != 2:
        return ["FIXTURE_REVIEWER_ID_DUPLICATE"]

    if not isinstance(manifest, dict) or set(manifest) != {"split", "case_ids"}:
        return ["FIXTURE_PACKET_MANIFEST_INVALID"]
    split = manifest["split"]
    case_ids = manifest["case_ids"]
    if (split not in ("development", "candidate-test") or not isinstance(case_ids, list) or
            not case_ids or not all(_matches(_ID, v) for v in case_ids)):
        return ["FIXTURE_PACKET_MANIFEST_INVALID"]
    expected = set(case_ids)
    if len(expected) != len(case_ids):
        return ["FIXTURE_PACKET_MANIFEST_CASE_DUPLICATE"]

    if not isinstance(rater_exports, list):
        return ["FIXTURE_PACKET_EXPORTS_INVALID"]
    issues: set[str] = set()
    seen: set[str] = set()
    complete: set[str] = set()
    if len(rater_exports) > 2:
        issues.add("FIXTURE_PACKET_EXPORT_COUNT_INVALID")
    for export in rater_exports:
        if not isinstance(export, dict) or set(export) != {"reviewer", "split", "case_ids"}:
            issues.add("FIXTURE_PACKET_EXPORT_INVALID")
            continue
        reviewer = export["reviewer"]
        if not _matches(_ID, reviewer):
            issues.add("FIXTURE_PACKET_EXPORT_INVALID")
            continue
        if reviewer not in reviewers:
            issues.add("FIXTURE_PACKET_REVIEWER_UNCONFIRMED")
            continue
        if reviewer in seen:
            issues.add("FIXTURE_PACKET_REVIEWER_EXPORT_DUPLICATE")
        seen.add(reviewer)

        if export["split"] != split:
            issues.add("FIXTURE_PACKET_SPLIT_MISMATCH")
        values = export["case_ids"]
        if not isinstance(values, list) or not all(_matches(_ID, v) for v in values):
            issues.add("FIXTURE_PACKET_EXPORT_INVALID")
            continue
        actual = set(values)
        if len(actual) != len(values):
            issues.add("FIXTURE_PACKET_CASE_DUPLICATE")
        if expected - actual:
            issues.add("FIXTURE_PACKET_CASE_MISSING")
        if actual - expected:
            issues.add("FIXTURE_PACKET_CASE_EXTRA")
        if actual == expected and len(actual) == len(values) and export["split"] == split:
            complete.add(reviewer)
    if seen != reviewers or len(complete) == 1:
        issues.add("FIXTURE_PACKET_PEER_INCOMPLETE")
    return sorted(issues)


def verify_packet_receipts(
    manifest: Any, rater_exports: Any, rows: Any, *, confirmed_fixture_reviewers: Any,
) -> list[str]:
    """Check coverage, lock timing and key agreement for supplied synthetic inputs.

    Matching keys do not establish packet provenance or grant event authority.
    """
    coverage = verify_packet_coverage(
        manifest, rater_exports, confirmed_fixture_reviewers=confirmed_fixture_reviewers,
    )
    receipts = verify_fixture(rows, confirmed_fixture_reviewers=confirmed_fixture_reviewers)
    if coverage or receipts:
        return sorted(set(coverage) | set(receipts))

    expected = {(manifest["split"], case, reviewer)
                for case in manifest["case_ids"] for reviewer in confirmed_fixture_reviewers}
    observed = {(row["split"], row["case"], row["reviewer"]) for row in rows}
    if observed != expected:
        return ["FIXTURE_PACKET_RECEIPT_KEYS_MISMATCH"]
    return []
