"""Unit tests with invented receipt metadata only."""
import unittest

from evaluation.scripts.source_first_fixture_receipts import verify_fixture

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


if __name__ == "__main__":
    unittest.main()
