"""RG-05 synthetic receipt controls; no engine or actual rollback."""

import importlib.util
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[2] / "scripts" / "rg05_retained_image_rehearsal.py"
spec = importlib.util.spec_from_file_location("rg05_retained_image_rehearsal", path)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)
expected = dict(zip(("web", "rq-consumer", "guided-worker"),
                    ("sha256:" + char * 64 for char in "abc")))


class RetainedImageRehearsalTests(unittest.TestCase):
    def test_exact_set_with_no_build(self):
        self.assertEqual(checker.retained_image_verdict(expected, expected.copy(), 0),
                         "retained_images_match")

    def test_same_artifact_multiset_with_wrong_roles(self):
        swapped = {**expected, "rq-consumer": expected["guided-worker"],
                   "guided-worker": expected["rq-consumer"]}
        self.assertEqual(checker.retained_image_verdict(expected, swapped, 0),
                         "role_image_mismatch")

    def test_build_disqualifies_same_resulting_images(self):
        self.assertEqual(checker.retained_image_verdict(expected, expected, 1),
                         "unexpected_build")

    def test_missing_or_untyped_build_capture(self):
        for count in (None, False, "0", -1):
            with self.subTest(count=count):
                self.assertEqual(checker.retained_image_verdict(expected, expected, count),
                                 "build_history_unknown")

    def test_missing_or_unexpected_role_disqualifies_receipt(self):
        for roles in ({"web": expected["web"]}, {**expected, "extra": expected["web"]}):
            with self.subTest(roles=roles):
                self.assertEqual(checker.retained_image_verdict(expected, roles, 0),
                                 "invalid_observed_set")

    def test_mutable_tag_and_short_ids_are_not_pins(self):
        self.assertEqual(checker.retained_image_verdict(
            {**expected, "web": "backend:latest"}, expected, 0
        ), "invalid_retained_set")
        self.assertEqual(checker.retained_image_verdict(
            expected, {**expected, "web": expected["web"][:20]}, 0
        ), "invalid_observed_set")
