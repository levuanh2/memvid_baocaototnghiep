#!/usr/bin/env python3
"""Independent check of an m1_schema_lane.py report (scratch qualification only, not a release gate).

It does not trust the lane's booleans alone: the ordering, the one-shot containers, the forced
error of fixture C and the traffic states are derived again from the recorded events, outputs
and sampled timeline.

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
    "abort_held", "abort_c_migration_reached_its_error", "abort_nothing_started_on_c", "abort_database_unchanged",
    "abort_only_closed_or_forwarded",
    "recover_reopened_on_b", "recover_old_data_readable", "recover_new_upload_works", "recover_only_closed_or_forwarded",
]
ROLES = ("memvid_backend", "memvid_mindmap_worker")


def _shots(events):
    out = {}
    for e in events or []:
        if e.get("name") not in ROLES + ("memvid_ingress",):
            out.setdefault(e.get("id"), {})[e.get("action")] = e
    return out


def check(r: dict, a) -> list[str]:
    bad = []
    if r.get("verdict") != "pass":
        bad.append(f"verdict {r.get('verdict')!r}")
    if "stopped" in r:
        bad.append(f"run stopped: {r['stopped']}")
    if not all((r.get("preflight") or {}).values()) or not r.get("preflight"):
        bad.append(f"preflight not passed: {r.get('preflight')!r}")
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
        if not roles or set(roles) != set(ROLES):
            bad.append(f"{ph}: roles not recorded exactly")
            continue
        for role, v in roles.items():
            if (v or "").split() != [want, "running"]:
                bad.append(f"{ph}: {role} is {v!r}, not {want} running")

    # Forward, from the events: both old roles die 0, then exactly two one-shots (migration,
    # verification) each start and die 0, then both roles start, after the last one-shot died.
    f = r.get("forward") or {}
    ev = f.get("events") or []
    dies = [e for e in ev if e.get("action") == "die" and e.get("name") in ROLES]
    starts = [e for e in ev if e.get("action") == "start" and e.get("name") in ROLES]
    shots = _shots(ev)
    if sorted(e.get("name") for e in dies) != sorted(ROLES) or any(e.get("exitCode") != "0" for e in dies):
        bad.append(f"forward: old roles did not each die once with exit 0: {[(e.get('name'), e.get('exitCode')) for e in dies]}")
    if len(shots) != 2 or not all("start" in v and "die" in v and v["die"].get("exitCode") == "0" for v in shots.values()):
        bad.append(f"forward: not exactly two one-shots that started and exited 0: {list(shots.values())}")
    elif dies and max(e["t"] for e in dies) >= min(v["start"]["t"] for v in shots.values()):
        bad.append("forward: a one-shot started before the old roles had stopped")
    if sorted(e.get("name") for e in starts) != sorted(ROLES):
        bad.append(f"forward: the new roles did not each start once: {[e.get('name') for e in starts]}")
    elif len(shots) == 2 and all("die" in v for v in shots.values()) \
            and min(e["t"] for e in starts) <= max(v["die"]["t"] for v in shots.values()):
        bad.append("forward: a role started before the migration and verification had finished")
    if f.get("version") != ["m1fx_add_note"]:
        bad.append("forward did not leave the schema at the fixture revision")

    # Abort: exactly one one-shot (the migration; no verification), it exits 1, the forced error
    # of this run's fixture C is in the output, no role starts, the revision stays at B.
    x = r.get("abort") or {}
    xs = _shots(x.get("events"))
    if len(xs) != 1 or not all("start" in v and "die" in v and v["die"].get("exitCode") == "1" for v in xs.values()):
        bad.append(f"abort: not exactly one one-shot that started and exited 1: {list(xs.values())}")
    nonce = r.get("fixture_c_nonce") or ""
    if not nonce or x.get("reached_forced_error") is not True:
        bad.append("abort: fixture C's forced error for this run was not reached")
    if any(e.get("action") == "start" and e.get("name") in ROLES for e in x.get("events") or []):
        bad.append("abort: a role started on C")
    if x.get("version") != ["m1fx_add_note"] or x.get("fail_table") != ["f"] or x.get("partial_rows") != ["0"]:
        bad.append("abort: the failed migration left a change")
    if x.get("b_schema_kept") != {"table": ["t"], "column": ["1"]}:
        bad.append("abort: B's schema is not intact")

    # Traffic, from the sampled timeline.
    tl = r.get("timeline") or []
    by = {}
    for t_, ph, st in tl:
        by.setdefault(ph, []).append(st)
    if set(by.get("forward", [])) != {"closed", "forwarded"}:
        bad.append(f"forward: sampled states {sorted(set(by.get('forward', [])))}, not closed and forwarded")
    if not by.get("abort") or not set(by["abort"]) <= {"closed", "forwarded"} or by["abort"][-1] != "closed":
        bad.append(f"abort: sampled states {by.get('abort')}, not ending closed")
    if not by.get("recover") or not set(by["recover"]) <= {"closed", "forwarded"} or by["recover"][-1] != "forwarded":
        bad.append(f"recover: sampled states {by.get('recover')}, not ending forwarded")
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
