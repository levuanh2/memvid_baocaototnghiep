"""Contract checks using only frozen invented queries and typed fixture scopes."""
from dataclasses import asdict, replace
import json
import unittest
from unittest.mock import Mock

from evaluation.round4_shadow_replay import ScopeState, observe_fixture, replay_fixture
from evaluation.round4_shadow_execution import ShadowReason, ShadowRoute
from shared.interfaces.rag import AuthorizedScope


def _scope(*stems):
    return AuthorizedScope.from_authorized(
        "synthetic-private-owner", stems, all_sources=True, auth_protected=True,
    )


class SyntheticReplayTests(unittest.TestCase):
    def test_legacy_once_and_no_request_content_in_record(self):
        legacy = Mock(return_value=object())
        answer, record = observe_fixture(
            legacy, case_id="summary-v1", scope=_scope("synthetic-private-stem"),
        )
        self.assertIs(answer, legacy.return_value)
        legacy.assert_called_once_with()
        self.assertIs(record.actual_route, ShadowRoute.LEGACY)
        self.assertEqual(replay_fixture(record), (ShadowRoute.HIERARCHICAL, ShadowReason.SINGLE_SOURCE_SUMMARY))
        legacy.assert_called_once_with()
        stored = json.dumps(asdict(record))
        for fragment in ("Tóm tắt", "synthetic-private-owner", "synthetic-private-stem"):
            self.assertNotIn(fragment, stored)

    def test_source_count_is_the_enumerated_authorized_scope_not_a_request_count(self):
        for scope, state, count, route in (
            (_scope("guide"), ScopeState.ENUMERATED, 1, ShadowRoute.HIERARCHICAL),
            (_scope("guide", "notes"), ScopeState.ENUMERATED, 2, ShadowRoute.LEGACY),
            (_scope(), ScopeState.ENUMERATED, 0, ShadowRoute.LEGACY),
            (None, ScopeState.UNKNOWN, None, ShadowRoute.LEGACY),
            (AuthorizedScope.from_authorized(None, (), all_sources=True, auth_protected=False),
             ScopeState.UNKNOWN, None, ShadowRoute.LEGACY),
        ):
            with self.subTest(state=state, count=count):
                _, record = observe_fixture(lambda: "", case_id="summary-v1", scope=scope)
                self.assertEqual((record.scope_state, record.source_count), (state, count))
                self.assertIs(replay_fixture(record)[0], route)
        with self.assertRaises(TypeError):
            observe_fixture(lambda: "", case_id="summary-v1", scope=_scope("guide"), selected_source_count=9)

    def test_a_frozen_rewrite_can_change_the_replayed_recommendation(self):
        scope = _scope("guide")
        records = [
            observe_fixture(lambda: "", case_id=case, scope=scope)[1]
            for case in ("followup-unresolved-v1", "followup-resolved-v1")
        ]
        self.assertIs(replay_fixture(records[0])[0], ShadowRoute.LEGACY)
        self.assertIs(replay_fixture(records[1])[0], ShadowRoute.FACTUAL)
        self.assertNotEqual(records[0].input_digest, records[1].input_digest)

    def test_replay_rejects_unmatched_version_fixture_or_expected_decision(self):
        _, record = observe_fixture(lambda: "", case_id="summary-v1", scope=_scope("guide"))
        for edit in (
            {"replay_version": "unknown"}, {"router_version": "unknown"},
            {"case_id": "missing"}, {"case_id": "followup-resolved-v1"}, {"source_count": 2},
            {"route_reason": ShadowReason.LEGACY_DEFAULT},
        ):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                replay_fixture(replace(record, **edit))


if __name__ == "__main__":
    unittest.main()
