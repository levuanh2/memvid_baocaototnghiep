"""Negative controls for scripts/qualify/schema_gate.py (Dot Business 8000269976, Personal Dot 6483084948)."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "qualify"))
import schema_gate as g  # noqa: E402

A, B, C = "sha256:a", "sha256:b", "sha256:c"
TAG = "memvid-backend:s"
NONCE = "0123456789ab"


def cid(n):
    return f"{n:064x}"


def ev(t, action, name, n, code=None, oneoff=None, image=TAG):
    return {"t": t, "action": action, "name": name, "id": cid(n), "image": image, "exitCode": code,
            "oneoff": oneoff, "service": "backend" if oneoff else ("mindmap-worker" if "worker" in name else "backend")}


def shot(t0, t1, n, code):
    return [ev(t0, "start", f"p-backend-run-{n}", n, oneoff="True"), ev(t1, "die", f"p-backend-run-{n}", n, code, oneoff="True")]


def good():
    rb = {"source": [200, "ready"], "search_http": 200, "top": [["sid1", True]]}
    return {
        "verdict": "pass", "run_id": "r", "app_sha": "s", "checks": {k: True for k in g.REQUIRED},
        "image_a": A, "image_b": B, "image_c": C, "fixture_c_nonce": NONCE,
        "preflight": {"github_hosted": True, "opt_memvid_fresh": True, "no_containers": True, "port_5432_free": True},
        "selected": [{"for": "migrate_a", "tag": TAG, "id": A}, {"for": "start_a", "tag": TAG, "id": A},
                     {"for": "forward", "tag": TAG, "id": B}, {"for": "abort", "tag": TAG, "id": C},
                     {"for": "recover", "tag": TAG, "id": B}],
        "roles_on_a": {"memvid_backend": f"{A} running", "memvid_mindmap_worker": f"{A} running"},
        "data_on_a": {"sid": "sid1", "readback": dict(rb)},
        "forward": {"version": ["m1fx_add_note"], "readback_old_data": dict(rb),
                    "roles": {"memvid_backend": f"{B} running", "memvid_mindmap_worker": f"{B} running"},
                    "events": [ev(1, "die", "memvid_mindmap_worker", 1, "0"), ev(2, "die", "memvid_backend", 2, "0")]
                    + shot(3, 4, 3, "0") + shot(5, 6, 4, "0")
                    + [ev(7, "start", "memvid_backend", 5), ev(8, "start", "memvid_mindmap_worker", 6)]},
        "abort": {"version": ["m1fx_add_note"], "fail_table": ["f"], "partial_rows": ["0"], "reached_forced_error": True,
                  "b_schema_kept": {"table": ["t"], "column": ["1"]},
                  "output_tail": ("INFO Running upgrade m1fx_add_note -> m1fx_fail, fixture\n"
                                  f"M1FX_REACHED {NONCE} after the DDL and the INSERT\n"
                                  f"RuntimeError: M1FX_FORCED {NONCE}\nHOLD confirmed"),
                  "events": [ev(11, "die", "memvid_mindmap_worker", 6, "0"), ev(12, "die", "memvid_backend", 5, "0")]
                  + shot(13, 14, 7, "1")},
        "recover": {"version": ["m1fx_add_note"], "readback_old_data": dict(rb),
                    "roles": {"memvid_backend": f"{B} running", "memvid_mindmap_worker": f"{B} running"},
                    "new_upload": {"sid": "sid2", "readback": {"source": [200, "ready"], "search_http": 200,
                                                               "top": [["sid2", True]]}}},
        "timeline": [[0, "setup", "forwarded"], [1, "forward", "forwarded"], [2, "forward", "closed"],
                     [3, "forward", "forwarded"], [4, "abort", "forwarded"], [5, "abort", "closed"],
                     [6, "recover", "closed"], [7, "recover", "forwarded"]],
    }


ARGS = SimpleNamespace(sha="s", run_id="r", image_id=A)


def shots_of(r, ph):
    return [e for e in r[ph]["events"] if e["oneoff"]]


class SchemaGate(unittest.TestCase):
    def test_good_passes(self):
        self.assertEqual(g.check(good(), ARGS), [])

    def bad(self, mutate, needle):
        r = good(); mutate(r)
        out = g.check(r, ARGS)
        self.assertTrue(any(needle in b for b in out), out)

    # Personal Dot 6483084948, one test per mutation.
    def test_pd1_preflight_keys_missing(self):
        self.bad(lambda r: r.update(preflight={"github_hosted": True}), "preflight")

    def test_pd2_marker_absent_with_flag_true(self):
        self.bad(lambda r: r["abort"].update(output_tail="RuntimeError: something else"), "marker and forced error")

    def test_pd3_one_shot_dies_before_start(self):
        def m(r):
            s_ = shots_of(r, "forward"); s_[0]["t"], s_[1]["t"] = 4, 3
        self.bad(m, "died before it started")

    def test_pd4_verifier_before_migration_done(self):
        self.bad(lambda r: shots_of(r, "forward")[2].update(t=3.5), "verification started before the migration")

    def test_pd5_b_role_dies_after_c_start(self):
        self.bad(lambda r: r["abort"]["events"][1].update(t=13.5), "C migration started before both B roles")

    def test_pd6_old_readback_404(self):
        self.bad(lambda r: r["recover"]["readback_old_data"].update(source=[404, None]), "old data after recovery")

    def test_pd7_recovery_version_wrong(self):
        self.bad(lambda r: r["recover"].update(version=["20261208_v7_preferences"]), "recovery revision")

    def test_pd8_unexpected_one_shot_image(self):
        self.bad(lambda r: shots_of(r, "abort")[0].update(image="other:1"), "not a backend one-off")

    # Dot Business 8000269976 and earlier controls.
    def test_missing_c_start(self):
        self.bad(lambda r: r["abort"]["events"].remove(shots_of(r, "abort")[0]), "not exactly one start and one die")

    def test_verification_ran_in_abort(self):
        self.bad(lambda r: r["abort"]["events"].extend(shot(15, 16, 8, "0")), "not exactly one one-shot")

    def test_migration_before_old_roles_stopped(self):
        self.bad(lambda r: shots_of(r, "forward")[0].update(t=1.5), "migration started before the old roles")

    def test_role_before_verification_done(self):
        self.bad(lambda r: r["forward"]["events"][-2].update(t=5.5), "a role started before the verification")

    def test_short_container_id(self):
        def m(r):
            for e in shots_of(r, "abort"):
                e["id"] = "abc"
        self.bad(m, "full container id")

    def test_wrong_selected_image(self):
        self.bad(lambda r: r["selected"][3].update(id=B), "abort: the selected image")

    def test_marker_order(self):
        self.bad(lambda r: r["abort"].update(output_tail=f"Running upgrade m1fx_add_note -> m1fx_fail\n"
                                                         f"RuntimeError: M1FX_FORCED {NONCE}\n"
                                                         f"M1FX_REACHED {NONCE} after the DDL and the INSERT"),
                 "in that order")

    def test_new_upload_same_document(self):
        self.bad(lambda r: r["recover"]["new_upload"].update(sid="sid1"), "new upload after recovery")

    def test_empty_samples(self):
        self.bad(lambda r: r.update(timeline=[]), "sampled states")

    def test_recover_not_ending_forwarded(self):
        self.bad(lambda r: r["timeline"].pop(), "recover: sampled states")

    def test_role_started_on_c(self):
        self.bad(lambda r: r["abort"]["events"].append(ev(15, "start", "memvid_backend", 9)), "a role started on C")


if __name__ == "__main__":
    unittest.main()
