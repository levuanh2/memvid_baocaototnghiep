"""M1-PD-002: the reader verdict is judged against an expected outcome per route.

Pure function checks of BE/scripts/m1_rollback_reader.py (no server, no database)."""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "m1_rollback_reader", Path(__file__).resolve().parents[1] / "scripts" / "m1_rollback_reader.py")
reader = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(reader)
verdict = reader.verdict


def r(status, **kw):
    return {"status": status, **kw}


def test_positive_read_needs_2xx_and_same_canonical_payload():
    assert verdict(r(200, canon_sha256="a"), r(200, canon_sha256="a")) == "compatible"
    assert verdict(r(200, canon_sha256="a"), r(200, canon_sha256="b")) == "difference"


@pytest.mark.parametrize("status", [401, 403, 404, 410])
def test_matching_4xx_on_a_positive_path_is_not_compatibility(status):
    assert verdict(r(status, canon_sha256="x"), r(status, canon_sha256="x")) == "expectation_failed"


def test_data_route_without_a_payload_digest_is_inconclusive():
    assert verdict(r(200), r(200)) == "inconclusive"
    assert verdict(r(200, canon_sha256="a"), r(200)) == "inconclusive"
    assert verdict(r(200, has_B=True), r(200, has_B=True), "need_B") == "inconclusive"


def test_login_is_modelled_on_its_own():
    assert verdict(r(200, has_token=True), r(200, has_token=True), "login") == "compatible"
    assert verdict(r(200, has_token=True), r(200, has_token=False), "login") == "expectation_failed"
    assert verdict(r(401), r(401), "login") == "expectation_failed"


def test_5xx_or_crash_is_inconclusive_even_when_both_match():
    assert verdict(r(500), r(500)) == "inconclusive"
    assert verdict(r("exception"), r(200)) == "inconclusive"


def test_pdf_path_compares_bytes_and_needs_a_pdf_on_both_sides():
    pdf = dict(is_pdf=True, pdf_sha256="p")
    assert verdict(r(200, **pdf), r(200, **pdf), "pdf") == "compatible"
    assert verdict(r(200, is_pdf=True), r(200, is_pdf=True), "pdf") == "inconclusive"
    assert verdict(r(200, **pdf), r(200, is_pdf=True, pdf_sha256="q"), "pdf") == "difference"
    assert verdict(r(200, **pdf), r(200, canon_sha256="j"), "pdf") == "inconclusive"


def test_required_marker_must_be_present_on_both_sides():
    assert verdict(r(200, has_B=True), r(200, has_B=False), "need_B") == "expectation_failed"


def test_denial_control_is_separate_and_a_2xx_there_is_a_violation():
    assert verdict(r(404), r(404), "deny") == "denied_as_expected"
    assert verdict(r(401), r(404), "deny") == "difference"
    assert verdict(r(404), r(200), "deny") == "violation"
    assert verdict(r(302), r(302), "deny") == "expectation_failed"


def test_withheld_marker_or_internal_fields_are_a_violation_on_any_path():
    assert verdict(r(200, has_W=True), r(200)) == "violation"
    assert verdict(r(200), r(200, has_publication=True)) == "violation"
    assert verdict(r(404, has_W=True), r(404), "deny") == "violation"


def test_reader_drops_only_per_request_fields_from_the_canonical_payload():
    block = reader.READER.split("VOLATILE = ", 1)[1].split("}", 1)[0]
    volatile = set(re.findall(r'"(\w+)"', block))
    assert {"download_token", "download_url", "expires_at"} <= volatile
    assert not volatile & {"status", "result", "nodes", "title", "user_id", "answer"}


# --- M1-PD-003: run result and RG-11 status are aggregated, not read off one verdict ---
aggregate = reader.aggregate


def rows(*verdicts):
    return [{"verdict": v} for v in verdicts]


GOOD = rows("compatible", "compatible", "denied_as_expected")
RG_CLOSED = rows("compatible", "compatible")


def test_genuine_pass_control():
    assert aggregate(GOOD, RG_CLOSED, []) == ("pass", "closed")


@pytest.mark.parametrize("rg, status", [
    (rows("violation", "compatible"), "open"),
    (rows("inconclusive", "compatible"), "unresolved"),
    (rows("difference", "compatible"), "unresolved"),
    (rows("expectation_failed", "compatible"), "unresolved"),
    (rows("compatible"), "unresolved"),            # one required route missing
    ([], "not_assessed"),
])
def test_rg11_closes_only_on_every_required_route_compatible(rg, status):
    assert aggregate(GOOD, rg, [])[1] == status


def test_rg11_inconclusive_keeps_an_otherwise_passing_run_incomplete():
    assert aggregate(GOOD, rows("inconclusive", "compatible"), []) == ("incomplete", "unresolved")
    assert aggregate(GOOD, [], []) == ("incomplete", "not_assessed")


def test_rg11_difference_or_failed_expectation_fails_the_run():
    assert aggregate(GOOD, rows("difference", "compatible"), [])[0] == "fail"
    assert aggregate(GOOD, rows("compatible", "expectation_failed"), [])[0] == "fail"


def test_violation_dominates_everything():
    assert aggregate(rows("difference", "inconclusive"), rows("violation", "compatible"), ["mind_map"]) \
        == ("violation", "open")
    assert aggregate(rows("violation"), RG_CLOSED, [])[0] == "violation"


def test_missing_coverage_or_inconclusive_row_is_incomplete():
    assert aggregate(GOOD, RG_CLOSED, ["export_job_and_pdf"])[0] == "incomplete"
    assert aggregate(rows("compatible", "inconclusive"), RG_CLOSED, [])[0] == "incomplete"


def test_unknown_verdict_never_counts_as_pass():
    assert aggregate(rows("compatible", None), RG_CLOSED, [])[0] == "incomplete"
