"""Synthetic RG-06 inputs only; no network, Docker, or host access."""
import importlib.util
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[2] / "scripts" / "rg06_revision_rehearsal.py"
spec = importlib.util.spec_from_file_location("rg06_revision_rehearsal", path)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)

EXPECTED = "a" * 40
BODY = {"status": "ok", "mode": "normal", "revision": EXPECTED}


class RevisionRehearsalTests(unittest.TestCase):
    def test_exact_pinned_revision(self):
        self.assertEqual(checker.revision_verdict(EXPECTED, 200, BODY), "revision_match")

    def test_green_health_is_not_revision_match(self):
        self.assertEqual(checker.revision_verdict(
            EXPECTED, 200, {**BODY, "revision": "b" * 40}
        ), "revision_mismatch")

    def test_missing_or_bad_observed_revision(self):
        for value in (None, "unknown", EXPECTED[:12], EXPECTED.upper(), EXPECTED + "\n", 12):
            with self.subTest(value=value):
                self.assertEqual(checker.revision_verdict(
                    EXPECTED, 200, {**BODY, "revision": value}
                ), "invalid_observed_revision")

    def test_expected_is_an_independent_full_pin(self):
        for value in (None, "", EXPECTED[:12], EXPECTED.upper(), "unknown"):
            with self.subTest(value=value):
                self.assertEqual(checker.revision_verdict(value, 200, BODY),
                                 "invalid_expected_revision")

    def test_failed_http_is_not_success_even_if_revision_matches(self):
        for status in (503, 301, "200", True, None):
            with self.subTest(status=status):
                self.assertEqual(checker.revision_verdict(EXPECTED, status, BODY),
                                 "health_probe_failed")

    def test_invalid_payload_is_not_success_even_if_revision_matches(self):
        for body in (None, [], {}, {"status": "error", "revision": EXPECTED}):
            with self.subTest(body=body):
                self.assertEqual(checker.revision_verdict(EXPECTED, 200, body),
                                 "unhealthy_body")
