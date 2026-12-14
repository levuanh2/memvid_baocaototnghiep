"""Serial offline fixture for an explicit post-result observation boundary."""
import unittest
from unittest.mock import Mock, patch

from evaluation import round4_shadow
from evaluation.round4_shadow_execution import ShadowRoute, prepare_legacy_shadow


class DeferredShadowTest(unittest.TestCase):
    def test_handoff_is_ready_before_clock_or_router_work(self):
        events = []
        answer = object()

        def legacy():
            events.append("legacy")
            return answer

        def classify(*args, **kwargs):
            events.append("classifier")
            return original(*args, **kwargs)

        original = round4_shadow.choose_route
        with patch.object(round4_shadow, "choose_route", side_effect=classify) as router:
            with patch("evaluation.round4_shadow_execution.perf_counter_ns",
                       side_effect=[10_000_000, 14_000_000]) as clock:
                ready, observe = prepare_legacy_shadow(legacy, query="Tóm tắt tài liệu này.",
                                                       selected_source_count=1)
                self.assertIs(ready, answer)
                events.append("fixture sink")
                router.assert_not_called()
                clock.assert_not_called()
                snapshot = observe()
                self.assertEqual(events, ["legacy", "fixture sink", "classifier"])
                self.assertEqual(snapshot.elapsed_ms, 4.0)
                self.assertEqual((snapshot.actual_route, snapshot.would_route),
                                 (ShadowRoute.LEGACY, ShadowRoute.HIERARCHICAL))
                self.assertIs(observe(), snapshot)
                router.assert_called_once()
                self.assertEqual(clock.call_count, 2)

    def test_discarded_observation_never_runs_the_classifier(self):
        legacy = Mock(return_value="legacy only")
        with patch.object(round4_shadow, "choose_route") as router:
            result, _ = prepare_legacy_shadow(legacy, query="AI là gì?", selected_source_count=1)
        self.assertEqual(result, "legacy only")
        router.assert_not_called()
        legacy.assert_called_once_with()

    def test_legacy_failure_propagates_unchanged_before_observation_exists(self):
        error = RuntimeError("synthetic legacy failure")
        legacy = Mock(side_effect=error)
        with patch.object(round4_shadow, "choose_route") as router:
            with self.assertRaises(RuntimeError) as caught:
                prepare_legacy_shadow(legacy, query="AI là gì?", selected_source_count=1)
        self.assertIs(caught.exception, error)
        router.assert_not_called()
        legacy.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
