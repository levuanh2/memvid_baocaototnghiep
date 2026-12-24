#!/usr/bin/env python3
"""scripts/qualify/gate.py refuses every report that is not a complete pass for this commit,
layout and digest. Run by the release workflow's qualify job before the lane."""
from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GATE = os.path.join(ROOT, "scripts", "qualify", "gate.py")
sys.path.insert(0, os.path.join(ROOT, "scripts", "qualify"))
import gate  # noqa: E402

SHA, LEG, IMG = "a" * 40, "b" * 40, "sha256:" + "c" * 64
REF = "ghcr.io/x/memvid-backend@sha256:" + "d" * 64
RUN = "123.1.first-cutover"


def good(start="candidate"):
    chk = {k: True for k in gate.REQUIRED[start]}
    chk["interrupt_stop_verified_then_reopened"] = True
    return {"verdict": "pass", "failures": [], "app_sha": SHA, "legacy_compose_from": LEG,
            "start_from": start, "checks": chk, "hold_worker_exit_code": "0",
            "migration_image": IMG, "migration_exit_code": "0", "image_id": IMG, "repo_digests": [REF],
            "run_id": RUN, "ref": REF,
            "receipts": [f"2026-12-23T00:00:00Z {SHA} scratch-cutover ref={REF} image={IMG}",
                         f"2026-12-23T00:01:00Z {SHA} restart ref={REF} image={IMG}"],
            "records_pending_after_kill": f"2026-12-23T00:00:30Z {SHA} {IMG} ref={REF}\n",
            "role_images": {ph: {"memvid_backend": IMG, "memvid_mindmap_worker": IMG} for ph in gate.PHASES}}


def run(report, start="candidate", **over):
    args = dict(sha=SHA, legacy_sha=LEG, start=start, image_id=IMG, ref=REF, run_id=RUN)
    args.update(over)
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(report, f)
    cmd = [sys.executable, "-I", GATE, f.name] + sum(([f"--{k.replace('_', '-')}", v] for k, v in args.items()), [])
    p = subprocess.run(cmd, capture_output=True, text=True)
    os.unlink(f.name)
    return p.returncode, p.stdout


class Gate(unittest.TestCase):
    def test_exit_receipt_nonzero_needs_reconciliation(self):
        r = good(); r["hold_worker_exit_code"] = "137"; r["checks"]["unclean_stop_remembered"] = True
        rc, out = run(r)
        self.assertEqual(rc, 0, out)

    def test_pass(self):
        for start in ("candidate", "legacy"):
            rc, out = run(good(start), start)
            self.assertEqual(rc, 0, out)

    def refused(self, r, start="candidate", **over):
        rc, out = run(r, start, **over)
        self.assertEqual(rc, 1, out)
        self.assertIn("GATE FAIL", out)

    def test_each_refusal(self):
        cases = []
        r = good(); r["verdict"] = "fail"; cases.append(r)
        r = good(); r["stopped"] = "RuntimeError: x"; cases.append(r)
        r = good(); r["app_sha"] = "e" * 40; cases.append(r)
        r = good(); r["legacy_compose_from"] = "e" * 40; cases.append(r)
        r = good(); r["start_from"] = "legacy"; cases.append(r)
        r = good(); del r["checks"]["hold_confirmed"]; cases.append(r)
        r = good(); r["checks"]["hold_confirmed"] = False; cases.append(r)
        r = good(); r["checks"]["extra_scenario"] = False; cases.append(r)
        r = good(); del r["checks"]["interrupt_stop_verified_then_reopened"]; cases.append(r)
        r = good(); r["checks"]["interrupt_stop_unclean_refused"] = True; cases.append(r)
        r = good(); r["hold_worker_exit_code"] = "137"; cases.append(r)
        r = good(); r["migration_image"] = "sha256:" + "f" * 64; cases.append(r)
        r = good(); r["role_images"]["final"]["memvid_mindmap_worker"] = "sha256:" + "f" * 64; cases.append(r)
        r = good(); del r["role_images"]["after_interrupts"]; cases.append(r)
        r = good(); r["repo_digests"] = []; cases.append(r)
        r = good(); r["image_id"] = "sha256:" + "f" * 64; cases.append(r)
        # Personal Dot 6472490886: five reports that the first gate let through.
        r = good(); del r["role_images"]["final"]["memvid_mindmap_worker"]; cases.append(r)
        r = good(); del r["role_images"]["after_start"]["memvid_backend"]; cases.append(r)
        r = good(); r["role_images"]["after_routine"] = {"memvid_ingress": IMG}; cases.append(r)
        r = good(); del r["hold_worker_exit_code"]; cases.append(r)
        r = good(); r["repo_digests"] = [REF + "x"]; cases.append(r)
        r = good(); r["repo_digests"] = f'["{REF}"]'; cases.append(r)
        r = good(); r["hold_worker_exit_code"] = "exited"; cases.append(r)
        r = good(); r["migration_exit_code"] = "1"; cases.append(r)
        r = good(); del r["migration_exit_code"]; cases.append(r)
        r = good(); r["run_id"] = "122.1.first-cutover"; cases.append(r)
        r = good(); del r["run_id"]; cases.append(r)
        # Personal Dot 6473517715: the controller's records must carry the digest reference.
        r = good(); r["ref"] = "local-build"; cases.append(r)
        r = good(); r["receipts"][1] = r["receipts"][1].replace(f"ref={REF}", "ref=local-build"); cases.append(r)
        r = good(); r["receipts"] = []; cases.append(r)
        r = good(); r["records_pending_after_kill"] = f"x {SHA} {IMG} ref=local-build\n"; cases.append(r)
        r = good(); r["records_pending_after_kill"] = ""; cases.append(r)
        for r in cases:
            self.refused(r)
        self.refused(good("candidate"), "legacy")       # a candidate-start report for a first cutover
        self.refused(good(), image_id="sha256:" + "f" * 64)

    def test_unreadable(self):
        p = subprocess.run([sys.executable, "-I", GATE, "/nonexistent.json", "--sha", SHA, "--legacy-sha", LEG,
                            "--start", "candidate", "--image-id", IMG, "--ref", REF, "--run-id", RUN],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 1)


if __name__ == "__main__":
    unittest.main()
