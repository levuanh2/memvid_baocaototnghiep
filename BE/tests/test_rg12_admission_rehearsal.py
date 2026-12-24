"""Offline RG-12 controls. The inputs are invented, never server observations."""
import importlib.util
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[2] / "scripts" / "rg12_admission_rehearsal.py"
spec = importlib.util.spec_from_file_location("rg12_admission_rehearsal", path)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)

INSTANCES = {"web": "web-new", "rq-consumer": "rq-new", "guided-worker": "guided-new"}
START = [("start_isolated", r, ident, True) for r, ident in INSTANCES.items()]
READY = [("ready", r, ident, True) for r, ident in INSTANCES.items()]
OPEN = ("traffic_open", "", "", True)
RESTORE = ("restore_complete", "", "", True)


class AdmissionRehearsalTests(unittest.TestCase):
    def test_isolated_start_then_role_readiness_then_traffic(self):
        self.assertEqual(checker.admission_verdict("activate", INSTANCES, START + READY + [OPEN]),
                         "ordered_simulated_admission")

    def test_liveness_cannot_replace_readiness_even_for_expected_instances(self):
        trace = START + READY[:-1] + [("liveness", "guided-worker", "guided-new", True), OPEN]
        self.assertEqual(checker.admission_verdict("activate", INSTANCES, trace),
                         "traffic_before_readiness")

    def test_failed_recheck_invalidates_earlier_pass(self):
        trace = START + READY + [("ready", "web", "web-new", False), OPEN]
        self.assertEqual(checker.admission_verdict("activate", INSTANCES, trace),
                         "traffic_before_readiness")

    def test_stale_revision_instance_probe_cannot_open_traffic(self):
        trace = START + [("ready", "web", "web-old", True)] + READY[1:] + [OPEN]
        self.assertEqual(checker.admission_verdict("activate", INSTANCES, trace),
                         "wrong_instance")

    def test_restore_must_finish_before_isolated_start(self):
        self.assertEqual(checker.admission_verdict("restore", INSTANCES, START + READY + [OPEN]),
                         "invalid_start_boundary")
        self.assertEqual(checker.admission_verdict("restore", INSTANCES, [RESTORE] + START + READY + [OPEN]),
                         "ordered_simulated_admission")

    def test_rollback_uses_same_readiness_boundary(self):
        self.assertEqual(checker.admission_verdict("rollback", INSTANCES, START + [OPEN]),
                         "traffic_before_readiness")
        self.assertEqual(checker.admission_verdict("rollback", INSTANCES, START + READY + [OPEN]),
                         "ordered_simulated_admission")

    def test_no_open_event_means_traffic_stayed_closed(self):
        self.assertEqual(checker.admission_verdict("activate", INSTANCES, START + READY),
                         "traffic_remained_closed")
