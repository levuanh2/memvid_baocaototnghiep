#!/usr/bin/env python3
"""Independent check of an m1_schema_lane.py report (scratch qualification only, not a release gate).

Usage: schema_gate.py <report.json> --sha S --run-id R --image-id A
Exit 0 only when every condition holds; prints each failed condition.
"""
from __future__ import annotations

import argparse
import json
import sys

REQUIRED = [
    "a_serving", "a_data_readable",
    "forward_ok", "forward_old_roles_stopped_cleanly_before_migration", "forward_roles_started_after_migration",
    "forward_schema_at_b", "forward_roles_on_b", "forward_old_data_readable", "forward_only_closed_or_forwarded",
    "abort_held", "abort_nothing_started_on_c", "abort_database_unchanged", "abort_only_closed_or_forwarded",
    "recover_reopened_on_b", "recover_old_data_readable", "recover_new_upload_works", "recover_only_closed_or_forwarded",
]


def check(r: dict, a) -> list[str]:
    bad = []
    if r.get("verdict") != "pass":
        bad.append(f"verdict {r.get('verdict')!r}")
    if "stopped" in r:
        bad.append(f"run stopped: {r['stopped']}")
    if r.get("run_id") != a.run_id:
        bad.append(f"run_id {r.get('run_id')!r} is not {a.run_id}")
    if r.get("app_sha") != a.sha:
        bad.append(f"app_sha {r.get('app_sha')!r} is not {a.sha}")
    chk = r.get("checks") or {}
    for k in REQUIRED:
        if chk.get(k) is not True:
            bad.append(f"scenario {k}: {chk.get(k, 'missing')!r}")
    false = [k for k, v in chk.items() if v is not True]
    if false:
        bad.append(f"checks not true: {false}")
    ia, ib, ic = r.get("image_a"), r.get("image_b"), r.get("image_c")
    if ia != a.image_id:
        bad.append(f"image A is {ia!r}, not {a.image_id}")
    if not (ia and ib and ic) or len({ia, ib, ic}) != 3:
        bad.append(f"images A, B and C are not three distinct images: {ia!r} {ib!r} {ic!r}")
    for ph, want in (("roles_on_a", ia), ("forward", ib), ("recover", ib)):
        roles = r.get(ph) if ph == "roles_on_a" else (r.get(ph) or {}).get("roles")
        if not roles or set(roles) != {"memvid_backend", "memvid_mindmap_worker"}:
            bad.append(f"{ph}: roles not recorded exactly")
            continue
        for role, v in roles.items():
            if (v or "").split() != [want, "running"]:
                bad.append(f"{ph}: {role} is {v!r}, not {want} running")
    if (r.get("forward") or {}).get("version") != ["m1fx_add_note"]:
        bad.append("forward did not leave the schema at the fixture revision")
    if (r.get("abort") or {}).get("version") != ["m1fx_add_note"]:
        bad.append("the failed migration changed the recorded revision")
    return bad


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("report")
    for k in ("--sha", "--run-id", "--image-id"):
        ap.add_argument(k, required=True)
    a = ap.parse_args()
    try:
        r = json.load(open(a.report))
    except Exception as exc:
        print(f"SCHEMA GATE FAIL: no readable report ({type(exc).__name__})")
        sys.exit(1)
    bad = check(r, a)
    for b in bad:
        print("SCHEMA GATE FAIL:", b)
    if bad:
        sys.exit(1)
    print(f"SCHEMA GATE PASS: {len(REQUIRED)} scenarios, A {r['image_a']}, B {r['image_b']}, C {r['image_c']}")


if __name__ == "__main__":
    main()
