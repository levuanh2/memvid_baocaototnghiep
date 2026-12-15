"""Unit tests with invented receipt metadata only."""
import unittest

from evaluation.scripts.source_first_fixture_receipts import (
    verify_fixture, verify_packet_coverage, verify_packet_receipts,
)

ROSTER = ("fixture:reviewer-a", "fixture:reviewer-b")


def row(**kwargs):
    return dict({
        "case": "fixture:case1", "split": "development", "reviewer": ROSTER[0],
        "scope": "fixture:independent-scope1", "source_ids": ["fixture:doc1"],
        "version": "fixture:rubric1", "lock_order": 2, "lock_digest": "1" * 64,
        "reveal_order": 5, "reveal_lock_digest": "1" * 64, "first_view": "source_only",
        "raw_rating_ref": "fixture:rating1", "adjudication_ref": "fixture:decision1",
        "adjudication_order": 6,
    }, **kwargs)


class FixtureTests(unittest.TestCase):
    def check(self, rows):
        return verify_fixture(rows, confirmed_fixture_reviewers=ROSTER)

    def test_independent_first_receipts_and_disjoint_splits(self):
        self.assertEqual(self.check([
            # Row order is not event order.
            row(reviewer=ROSTER[1], raw_rating_ref="fixture:rating2", lock_order=4,
                reveal_order=None, reveal_lock_digest=None),
            row(),
            row(case="fixture:case2", split="candidate-test", source_ids=["fixture:doc2"],
                scope="fixture:independent-scope2", raw_rating_ref="fixture:rating3",
                adjudication_ref=None, adjudication_order=None),
            row(case="fixture:case2", split="candidate-test", source_ids=["fixture:doc2"],
                scope="fixture:independent-scope2", raw_rating_ref="fixture:rating4",
                reviewer=ROSTER[1], lock_order=3, reveal_order=None,
                reveal_lock_digest=None, adjudication_ref=None, adjudication_order=None),
        ]), [])

    def test_reveal_between_two_valid_locks_is_rejected(self):
        for reveal_order in (3, 4):
            with self.subTest(reveal_order=reveal_order):
                result = self.check([
                    row(reveal_order=reveal_order),
                    row(reviewer=ROSTER[1], raw_rating_ref="fixture:rating2", lock_order=4,
                        reveal_order=None, reveal_lock_digest=None),
                ])
                self.assertEqual(result, ["FIXTURE_REVEAL_BEFORE_LOCK"])

    def test_missing_peer_is_incomplete_not_a_valid_lock(self):
        for peer in ([], [row(reviewer=ROSTER[1], raw_rating_ref="fixture:rating2",
                             lock_order=None, lock_digest=None,
                             reveal_order=None, reveal_lock_digest=None)]):
            with self.subTest(peer=bool(peer)):
                self.assertEqual(self.check([row(reveal_order=None, reveal_lock_digest=None,
                                                 adjudication_ref=None, adjudication_order=None),
                                             *peer]),
                                 ["FIXTURE_REQUIRED_LOCK_INCOMPLETE"])
        self.assertEqual(self.check([row()]), ["FIXTURE_REQUIRED_LOCK_INCOMPLETE"])
        self.assertEqual(self.check([row(lock_order=None)]), ["FIXTURE_REQUIRED_LOCK_INCOMPLETE"])
        self.assertIn("FIXTURE_REVEAL_ORDER_INVALID", self.check([row(reveal_order=True)]))

    def test_adjudication_needs_order_after_both_locks(self):
        peer = row(reviewer=ROSTER[1], raw_rating_ref="fixture:rating2", lock_order=4,
                   reveal_order=None, reveal_lock_digest=None)
        early = row(adjudication_order=3)
        self.assertEqual(self.check([early, peer]), ["FIXTURE_ADJUDICATION_BEFORE_LOCK"])
        unordered = row()
        del unordered["adjudication_order"]
        self.assertEqual(self.check([unordered, peer]), ["FIXTURE_ADJUDICATION_ORDER_MISSING"])

    def test_early_reveal_and_wrong_lock(self):
        self.assertIn("FIXTURE_REVEAL_BEFORE_LOCK", self.check([row(reveal_order=2)]))
        self.assertIn("FIXTURE_REVEAL_LOCK_MISMATCH", self.check([row(reveal_lock_digest="2" * 64)]))

    def test_missing_or_invalid_first_lock(self):
        self.assertIn("FIXTURE_LOCK_INVALID", self.check([row(lock_order=True)]))
        self.assertIn("FIXTURE_NOT_SOURCE_FIRST", self.check([row(first_view="ai_visible")]))

    def test_dedup_reviewer_same_case_and_unconfirmed(self):
        self.assertIn("FIXTURE_REVIEWER_ID_DUPLICATE_FOR_CASE",
                      self.check([row(), row(raw_rating_ref="fixture:rating2")]))
        self.assertIn("FIXTURE_REVIEWER_UNCONFIRMED", self.check([row(reviewer="fixture:unknown")]))

    def test_scope_identity_and_source_overlap(self):
        self.assertIn("FIXTURE_SOURCE_OVERLAPS_SPLITS",
                      self.check([row(), row(case="fixture:case2", split="candidate-test")]))
        self.assertIn("FIXTURE_CASE_IDENTITY_CONFLICT",
                      self.check([row(), row(reviewer=ROSTER[1], scope="fixture:alternate")]))

    def test_adjudication_cannot_reuse_another_raw_rating(self):
        self.assertIn("FIXTURE_RAW_RATING_NOT_SEPARATE", self.check([
            row(adjudication_ref="fixture:rating2"),
            row(reviewer=ROSTER[1], raw_rating_ref="fixture:rating2"),
        ]))

    def test_unknown_payload_field_is_not_admitted(self):
        self.assertEqual(self.check([row(answer="invented")]), ["FIXTURE_FIELDS_INVALID"])
        self.assertEqual(self.check([row(case="not-a-fixture")]), ["FIXTURE_METADATA_INVALID"])

    def test_duplicate_fixture_roster_is_invalid(self):
        self.assertEqual(verify_fixture([row()], confirmed_fixture_reviewers=(ROSTER[0], ROSTER[0])),
                         ["FIXTURE_REVIEWER_ID_DUPLICATE"])


class PacketCoverageTests(unittest.TestCase):
    CASES = ["fixture:case1", "fixture:case2", "fixture:case3"]

    def export(self, reviewer, case_ids=None, *, split="development"):
        return {"reviewer": reviewer, "split": split,
                "case_ids": self.CASES[:] if case_ids is None else case_ids}

    def check(self, exports, *, manifest=None):
        if manifest is None:
            manifest = {"split": "development", "case_ids": self.CASES[:]}
        return verify_packet_coverage(manifest, exports, confirmed_fixture_reviewers=ROSTER)

    def test_complete_exports_can_arrive_in_any_order(self):
        self.assertEqual(self.check([
            self.export(ROSTER[1], list(reversed(self.CASES))),
            self.export(ROSTER[0], [self.CASES[i] for i in (1, 2, 0)]),
        ]), [])

    def test_same_missing_case_in_both_exports_does_not_pass(self):
        self.assertEqual(self.check([
            self.export(ROSTER[0], self.CASES[:2]), self.export(ROSTER[1], self.CASES[:2]),
        ]), ["FIXTURE_PACKET_CASE_MISSING"])

    def test_equal_counts_do_not_hide_an_extra_or_repeated_case(self):
        for third, reason in (
            ("fixture:extra", "FIXTURE_PACKET_CASE_EXTRA"),
            (self.CASES[0], "FIXTURE_PACKET_CASE_DUPLICATE"),
        ):
            with self.subTest(reason=reason):
                self.assertEqual(set(self.check([
                    self.export(ROSTER[0]),
                    self.export(ROSTER[1], [*self.CASES[:2], third]),
                ])), {reason, "FIXTURE_PACKET_CASE_MISSING", "FIXTURE_PACKET_PEER_INCOMPLETE"})

    def test_matching_case_ids_in_wrong_split_are_rejected(self):
        self.assertEqual(self.check([
            self.export(ROSTER[0]), self.export(ROSTER[1], split="candidate-test"),
        ]), ["FIXTURE_PACKET_PEER_INCOMPLETE", "FIXTURE_PACKET_SPLIT_MISMATCH"])
        self.assertEqual(self.check([
            self.export(ROSTER[0], split="candidate-test"),
            self.export(ROSTER[1], split="candidate-test"),
        ], manifest={"split": "candidate-test", "case_ids": self.CASES[:]}), [])

    def test_absent_and_partial_peer_are_incomplete(self):
        a = self.export(ROSTER[0])
        self.assertEqual(self.check([a]), ["FIXTURE_PACKET_PEER_INCOMPLETE"])
        self.assertEqual(self.check([a, self.export(ROSTER[1], [])]),
                         ["FIXTURE_PACKET_CASE_MISSING", "FIXTURE_PACKET_PEER_INCOMPLETE"])

    def test_two_exports_cannot_be_submitted_by_same_rater(self):
        a = self.export(ROSTER[0])
        self.assertEqual(self.check([a, a]), ["FIXTURE_PACKET_PEER_INCOMPLETE",
                                              "FIXTURE_PACKET_REVIEWER_EXPORT_DUPLICATE"])

    def test_manifest_must_provide_unique_invented_ids(self):
        exports = [self.export(ROSTER[0]), self.export(ROSTER[1])]
        self.assertEqual(self.check(exports, manifest={
            "split": "development", "case_ids": [self.CASES[0]] * 2,
        }), ["FIXTURE_PACKET_MANIFEST_CASE_DUPLICATE"])
        self.assertEqual(self.check(exports, manifest={
            "split": "development", "case_ids": ["non-fixture-id"],
        }), ["FIXTURE_PACKET_MANIFEST_INVALID"])

    def test_packet_coverage_does_not_override_missing_lock_evidence(self):
        exports = [self.export(ROSTER[0]), self.export(ROSTER[1])]
        self.assertEqual(self.check(exports), [])
        self.assertIn("FIXTURE_REQUIRED_LOCK_INCOMPLETE",
                      verify_fixture([row()], confirmed_fixture_reviewers=ROSTER))


class PacketReceiptTests(unittest.TestCase):
    def setUp(self):
        self.cases = ["fixture:case1", "fixture:case2"]
        self.manifest = {"split": "development", "case_ids": self.cases[:]}
        self.exports = [dict(reviewer=r, split="development", case_ids=self.cases[::-1])
                        for r in reversed(ROSTER)]
        self.rows = [row(case=case, reviewer=r, raw_rating_ref=f"fixture:rating-{i}-{j}")
                     for i, case in enumerate(self.cases) for j, r in enumerate(ROSTER)]

    def check(self):
        return verify_packet_receipts(self.manifest, self.exports, self.rows,
                                      confirmed_fixture_reviewers=ROSTER)

    def test_permutations_and_shared_lists_are_preserved(self):
        self.exports[0]["case_ids"] = self.manifest["case_ids"]
        self.rows.reverse()
        self.assertEqual(self.check(), [])
        self.assertEqual(self.manifest["case_ids"], self.cases)
        self.assertEqual(self.exports[1]["case_ids"], self.cases[::-1])
        self.assertEqual(self.rows[0]["reviewer"], ROSTER[1])

    def test_valid_receipts_for_stale_case_or_wrong_split(self):
        for field, value in (("case", "fixture:stale"), ("split", "candidate-test")):
            with self.subTest(field=field):
                rows = [dict(r, **{field: value}) if field == "split" or r["case"] == self.cases[0]
                        else r for r in self.rows]
                self.assertEqual(verify_fixture(rows, confirmed_fixture_reviewers=ROSTER), [])
                self.assertEqual(verify_packet_receipts(self.manifest, self.exports, rows,
                                 confirmed_fixture_reviewers=ROSTER),
                                 ["FIXTURE_PACKET_RECEIPT_KEYS_MISMATCH"])

    def test_shared_missing_case(self):
        del self.rows[2:]
        self.assertEqual(self.check(), ["FIXTURE_PACKET_RECEIPT_KEYS_MISMATCH"])
        for export in self.exports:
            export["case_ids"].remove(self.cases[1])
        self.assertEqual(self.check(), ["FIXTURE_PACKET_CASE_MISSING"])

    def test_unusable_and_late_peer_locks(self):
        self.rows[1]["lock_order"] = None
        self.assertEqual(self.check(), ["FIXTURE_REQUIRED_LOCK_INCOMPLETE"])
        self.rows[1]["lock_order"] = 6
        self.assertEqual(self.check(), ["FIXTURE_ADJUDICATION_BEFORE_LOCK",
                                        "FIXTURE_REVEAL_BEFORE_LOCK"])

    def test_partial_duplicate_unconfirmed_and_malformed_receipts(self):
        peer = self.rows.pop()
        self.assertEqual(self.check(), ["FIXTURE_REQUIRED_LOCK_INCOMPLETE"])
        self.rows.extend([peer, peer])
        self.assertIn("FIXTURE_REVIEWER_ID_DUPLICATE_FOR_CASE", self.check())
        self.rows.pop()
        peer["reviewer"] = "fixture:other"
        self.assertIn("FIXTURE_REVIEWER_UNCONFIRMED", self.check())
        peer["case"] = []
        self.assertIn("FIXTURE_METADATA_INVALID", self.check())


if __name__ == "__main__":
    unittest.main()
