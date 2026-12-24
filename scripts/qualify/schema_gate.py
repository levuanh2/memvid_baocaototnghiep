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


PREFLIGHT = {"github_hosted", "opt_memvid_fresh", "no_containers", "port_5432_free"}
HEX64 = set("0123456789abcdef")


def _shots(events):
    out = {}
    for e in events or []:
        if e.get("name") not in ROLES + ("memvid_ingress",):
            out.setdefault(e.get("id"), {}).setdefault(e.get("action"), []).append(e)
    return out


def _shot_errors(ph, shots, tag):
    """Each one-shot: a full container id, one start then one die, compose's one-off of the
    backend service on the selected tag. Returns (errors, [(start, die, exit)] in start order)."""
    bad, rows = [], []
    for cid, acts in shots.items():
        if not (isinstance(cid, str) and len(cid) == 64 and set(cid) <= HEX64):
            bad.append(f"{ph}: one-shot without a full container id: {cid!r}")
        st, di = acts.get("start", []), acts.get("die", [])
        if len(st) != 1 or len(di) != 1 or set(acts) - {"start", "die"}:
            bad.append(f"{ph}: one-shot {str(cid)[:12]} has not exactly one start and one die")
            continue
        st, di = st[0], di[0]
        if not st["t"] < di["t"]:
            bad.append(f"{ph}: one-shot {str(cid)[:12]} died before it started")
        for e in (st, di):
            if e.get("image") != tag or e.get("oneoff") != "True" or e.get("service") != "backend":
                bad.append(f"{ph}: one-shot {str(cid)[:12]} is not a backend one-off on {tag}: "
                           f"{e.get('image')!r} {e.get('oneoff')!r} {e.get('service')!r}")
        rows.append((st["t"], di["t"], di.get("exitCode")))
    return bad, sorted(rows)


def _role_events(events, action):
    return [e for e in events or [] if e.get("action") == action and e.get("name") in ROLES]


def check(r: dict, a) -> list[str]:
    bad = []
    if r.get("verdict") != "pass":
        bad.append(f"verdict {r.get('verdict')!r}")
    if "stopped" in r:
        bad.append(f"run stopped: {r['stopped']}")
    pf = r.get("preflight") or {}
    if set(pf) != PREFLIGHT or any(v is not True for v in pf.values()):
        bad.append(f"preflight is not exactly {sorted(PREFLIGHT)} all true: {pf!r}")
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
    tag = f"memvid-backend:{a.sha}"
    sel = {x.get("for"): x for x in r.get("selected") or []}
    for why, want in (("start_a", ia), ("forward", ib), ("abort", ic), ("recover", ib)):
        x = sel.get(why) or {}
        if x.get("tag") != tag or x.get("id") != want:
            bad.append(f"{why}: the selected image under {tag} was {x.get('id')!r}, not {want}")
    for ph, want in (("roles_on_a", ia), ("forward", ib), ("recover", ib)):
        roles = r.get(ph) if ph == "roles_on_a" else (r.get(ph) or {}).get("roles")
        if not roles or set(roles) != set(ROLES):
            bad.append(f"{ph}: roles not recorded exactly")
            continue
        for role, v in roles.items():
            if (v or "").split() != [want, "running"]:
                bad.append(f"{ph}: {role} is {v!r}, not {want} running")

    # Forward: both old roles die 0; then the migration starts, dies 0; then the verification
    # starts, dies 0; then both new roles start.
    f = r.get("forward") or {}
    ev = f.get("events") or []
    dies, starts = _role_events(ev, "die"), _role_events(ev, "start")
    e_, rows = _shot_errors("forward", _shots(ev), tag)
    bad += e_
    if sorted(e.get("name") for e in dies) != sorted(ROLES) or any(e.get("exitCode") != "0" for e in dies):
        bad.append(f"forward: old roles did not each die once with exit 0: {[(e.get('name'), e.get('exitCode')) for e in dies]}")
    if sorted(e.get("name") for e in starts) != sorted(ROLES):
        bad.append(f"forward: the new roles did not each start once: {[e.get('name') for e in starts]}")
    if len(rows) != 2 or any(x[2] != "0" for x in rows):
        bad.append(f"forward: not exactly two one-shots that exited 0: {rows}")
    elif dies and starts:
        mig, ver = rows
        if not max(e["t"] for e in dies) < mig[0]:
            bad.append("forward: the migration started before the old roles had stopped")
        if not mig[1] < ver[0]:
            bad.append("forward: the verification started before the migration had finished")
        if not ver[1] < min(e["t"] for e in starts):
            bad.append("forward: a role started before the verification had finished")
    if f.get("version") != ["m1fx_add_note"]:
        bad.append("forward did not leave the schema at the fixture revision")

    # Abort: both B roles die 0 before the one migration one-shot starts; it exits 1; the run's
    # own C marker and forced error are in the raw output; no role starts; nothing changed.
    x = r.get("abort") or {}
    xev = x.get("events") or []
    xdies = _role_events(xev, "die")
    e_, xrows = _shot_errors("abort", _shots(xev), tag)
    bad += e_
    if sorted(e.get("name") for e in xdies) != sorted(ROLES) or any(e.get("exitCode") != "0" for e in xdies):
        bad.append(f"abort: the B roles did not each die once with exit 0: {[(e.get('name'), e.get('exitCode')) for e in xdies]}")
    if len(xrows) != 1 or xrows[0][2] != "1":
        bad.append(f"abort: not exactly one one-shot that exited 1: {xrows}")
    elif xdies and not max(e["t"] for e in xdies) < xrows[0][0]:
        bad.append("abort: the C migration started before both B roles had stopped")
    nonce, tail = r.get("fixture_c_nonce") or "", x.get("output_tail") or ""
    reached, forced = f"M1FX_REACHED {nonce} after the DDL and the INSERT", f"RuntimeError: M1FX_FORCED {nonce}"
    if len(nonce) != 12 or reached not in tail or forced not in tail or tail.find(reached) > tail.find(forced):
        bad.append("abort: this run's fixture C marker and forced error are not in the raw output, in that order")
    if "Running upgrade m1fx_add_note -> m1fx_fail" not in tail:
        bad.append("abort: the raw output does not show the upgrade to the C revision")
    if _role_events(xev, "start"):
        bad.append("abort: a role started on C")
    if x.get("version") != ["m1fx_add_note"] or x.get("fail_table") != ["f"] or x.get("partial_rows") != ["0"]:
        bad.append("abort: the failed migration left a change")
    if x.get("b_schema_kept") != {"table": ["t"], "column": ["1"]}:
        bad.append("abort: B's schema is not intact")

    # Data: what was written on A reads the same after the forward and after the recovery; the
    # new upload after the recovery is its own document, found first.
    d = r.get("data_on_a") or {}
    sid = d.get("sid")
    want_rb = {"source": [200, "ready"], "search_http": 200, "top": [[sid, True]]}
    for where, rb in (("on A", d.get("readback")), ("after forward", f.get("readback_old_data")),
                      ("after recovery", (r.get("recover") or {}).get("readback_old_data"))):
        if not sid or rb != want_rb:
            bad.append(f"old data {where}: {rb!r}, not {want_rb!r}")
    rc = r.get("recover") or {}
    if rc.get("version") != ["m1fx_add_note"]:
        bad.append(f"recovery revision {rc.get('version')!r}, not m1fx_add_note")
    nu = rc.get("new_upload") or {}
    if not nu.get("sid") or nu.get("sid") == sid or \
            nu.get("readback") != {"source": [200, "ready"], "search_http": 200, "top": [[nu.get("sid"), True]]}:
        bad.append(f"new upload after recovery: {nu!r}")

    # Traffic, from the sampled timeline.
    by = {}
    for _t, ph, st in r.get("timeline") or []:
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
