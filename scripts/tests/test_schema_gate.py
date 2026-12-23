"""Negative controls for scripts/qualify/schema_gate.py (Dot Business 8000269976)."""
import copy
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "qualify"))
import schema_gate as g  # noqa: E402

A, B, C = "sha256:a", "sha256:b", "sha256:c"


def ev(t, action, name, id_, code=None):
    return {"t": t, "action": action, "name": name, "id": id_, "image": "memvid-backend:x", "exitCode": code}


def good():
    run = {k: True for k in g.REQUIRED}
    return {
        "verdict": "pass", "run_id": "r", "app_sha": "s", "checks": run, "image_a": A, "image_b": B, "image_c": C,
        "preflight": {"github_hosted": True, "opt_memvid_fresh": True, "no_containers": True, "port_5432_free": True},
        "fixture_c_nonce": "n1",
        "roles_on_a": {"memvid_backend": f"{A} running", "memvid_mindmap_worker": f"{A} running"},
        "forward": {"version": ["m1fx_add_note"],
                    "roles": {"memvid_backend": f"{B} running", "memvid_mindmap_worker": f"{B} running"},
                    "events": [ev(1, "die", "memvid_mindmap_worker", "w", "0"), ev(2, "die", "memvid_backend", "b", "0"),
                               ev(3, "start", "p-backend-run-1", "m"), ev(4, "die", "p-backend-run-1", "m", "0"),
                               ev(5, "start", "p-backend-run-2", "v"), ev(6, "die", "p-backend-run-2", "v", "0"),
                               ev(7, "start", "memvid_backend", "b2"), ev(8, "start", "memvid_mindmap_worker", "w2")]},
        "abort": {"version": ["m1fx_add_note"], "fail_table": ["f"], "partial_rows": ["0"], "reached_forced_error": True,
                  "b_schema_kept": {"table": ["t"], "column": ["1"]},
                  "events": [ev(11, "die", "memvid_mindmap_worker", "w2", "0"), ev(12, "die", "memvid_backend", "b2", "0"),
                             ev(13, "start", "p-backend-run-3", "c"), ev(14, "die", "p-backend-run-3", "c", "1")]},
        "recover": {"roles": {"memvid_backend": f"{B} running", "memvid_mindmap_worker": f"{B} running"}},
        "timeline": [[0, "setup", "forwarded"], [1, "forward", "forwarded"], [2, "forward", "closed"],
                     [3, "forward", "forwarded"], [4, "abort", "forwarded"], [5, "abort", "closed"],
                     [6, "recover", "closed"], [7, "recover", "forwarded"]],
    }


ARGS = SimpleNamespace(sha="s", run_id="r", image_id=A)


class SchemaGate(unittest.TestCase):
    def test_good_passes(self):
        self.assertEqual(g.check(good(), ARGS), [])

    def bad(self, mutate, needle):
        r = good(); mutate(r)
        out = g.check(r, ARGS)
        self.assertTrue(any(needle in b for b in out), out)

    def test_missing_c_start(self):
        self.bad(lambda r: r["abort"]["events"].pop(2), "abort: not exactly one one-shot")

    def test_c_error_not_reached(self):
        self.bad(lambda r: r["abort"].update(reached_forced_error=False), "forced error")

    def test_verification_ran_in_abort(self):
        self.bad(lambda r: r["abort"]["events"].extend([ev(15, "start", "p-backend-run-4", "v2"),
                                                        ev(16, "die", "p-backend-run-4", "v2", "0")]),
                 "abort: not exactly one one-shot")

    def test_migration_started_before_old_roles_stopped(self):
        self.bad(lambda r: r["forward"]["events"][2].update(t=1.5), "a one-shot started before")

    def test_role_started_before_migration_finished(self):
        self.bad(lambda r: r["forward"]["events"][6].update(t=5.5), "a role started before")

    def test_migration_failed_in_forward(self):
        self.bad(lambda r: r["forward"]["events"][3].update(exitCode="1"), "forward: not exactly two")

    def test_empty_samples(self):
        self.bad(lambda r: r.update(timeline=[]), "sampled states")

    def test_forward_never_closed(self):
        self.bad(lambda r: r.update(timeline=[t for t in r["timeline"] if t[2] != "closed" or t[1] != "forward"]),
                 "forward: sampled states")

    def test_recover_not_ending_forwarded(self):
        self.bad(lambda r: r["timeline"].pop(), "recover: sampled states")

    def test_role_started_on_c(self):
        self.bad(lambda r: r["abort"]["events"].append(ev(15, "start", "memvid_backend", "b3")), "a role started on C")

    def test_preflight(self):
        self.bad(lambda r: r["preflight"].update(no_containers=False), "preflight")


if __name__ == "__main__":
    unittest.main()
