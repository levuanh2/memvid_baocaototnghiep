#!/usr/bin/env python3
"""Release gate on a qualification report (365-PD-003, Personal Dot 6472222961).

Independent of the lane's own verdict: the deploy goes ahead only if the report is for this
commit and this start layout, every scenario of that layout is present and true, nothing
stopped the run, and the migration and every role in every recorded phase ran the image ID of
the selected digest (no rebuild, no other local image).

Usage: gate.py <report.json> --sha S --legacy-sha L --start legacy|candidate --image-id ID --ref REF --run-id R
Exit 0 only when every condition holds; prints each failed condition.
"""
from __future__ import annotations

import argparse
import json
import sys

COMMON = [
    "routine_ok", "routine_no_pending_records", "routine_old_roles_exited_0",
    "routine_only_closed_or_forwarded", "routine_forwarding",
    "paused_role_refused", "missing_handover_refused", "pending_records_refused",
    "restart_refuses_other_worker_image", "unverified_stop_checked_by_id", "refusals_kept_forwarding",
    "interrupt_stop_left_intent", "interrupt_records_left_pending", "interrupt_records_refused",
    "interrupt_records_reconciled_reopened", "interrupt_only_closed_or_forwarded",
    "hold_receipts_refused", "hold_confirmed", "hold_no_forward_after_close",
    "incident_recorded", "incident_blocks_withdrawal", "incident_blocks_restart", "ingress_down_refused",
    "restart_refuses_other_checkout", "restart_reopens_after_gate",
    "stop_leaves_hold", "restart_after_stop_reopens", "stop_restart_only_closed_or_forwarded",
    "receipts_recorded",
    "accepted_upload_forwarded", "accepted_work_mid_flight", "accepted_work_graceful", "accepted_job_interrupted",
    "accepted_source_index_ready", "accepted_no_replay", "accepted_staged_input_same",
    "accepted_reservation_held_for_lease", "accepted_no_charge", "accepted_quota_held_then_restored",
    "accepted_sweep_expired_it", "accepted_search_no_provider_call", "accepted_index_found_before",
    "accepted_index_same_after_restart", "accepted_index_owner_scoped",
    "unclean_work_mid_flight", "unclean_work_held_and_recorded", "unclean_work_restart_refused",
    "unclean_work_reopened_after_ack", "unclean_job_interrupted", "unclean_no_replay",
    "unclean_staged_input_same", "unclean_index_found_before", "unclean_index_same_after_restart", "unclean_reservation_held_then_swept",
    "unclean_no_charge", "unclean_quota_held_then_restored", "unclean_only_closed_or_forwarded",
    "cut_before_index_caught", "cut_before_index_killed", "cut_before_index_restarted",
    "cut_before_index_job_interrupted", "cut_before_index_document_error", "cut_before_index_nothing_indexed",
    "cut_before_index_no_provider_call", "cut_before_index_staged_input_same",
    "cut_before_index_reservation_held_then_swept", "cut_before_index_no_charge", "cut_before_index_quota_restored",
    "cut_before_index_reupload_found", "cut_before_index_only_closed_or_forwarded",
]
REQUIRED = {
    "legacy": ["legacy_serving_8080", "unauthorized_refused", "unauthorized_nothing_changed", "cutover_ok",
               "cutover_recorded", "cutover_ingress_owns_8080", "cutover_forwarding",
               "cutover_no_unknown_answers"] + COMMON,
    "candidate": ["candidate_serving_through_ingress"] + COMMON,
}
# Exactly one of each pair, depending on how the roles actually ended.
ONE_OF = [
    ("interrupt_stop_verified_then_reopened", "interrupt_stop_unclean_refused"),
]
PHASES = ["after_start", "after_routine", "after_interrupts", "final"]
ROLES = {"memvid_backend", "memvid_mindmap_worker"}


def check(r: dict, a) -> list[str]:
    bad = []
    if r.get("verdict") != "pass":
        bad.append(f"verdict {r.get('verdict')!r}")
    if r.get("failures"):
        bad.append(f"failures {r.get('failures')}")
    if "stopped" in r:
        bad.append(f"run stopped: {r['stopped']}")
    if r.get("run_id") != a.run_id:
        bad.append(f"run_id {r.get('run_id')!r} is not this run {a.run_id}")
    if r.get("app_sha") != a.sha:
        bad.append(f"app_sha {r.get('app_sha')!r} is not {a.sha}")
    if r.get("legacy_compose_from") != a.legacy_sha:
        bad.append(f"layout {r.get('legacy_compose_from')!r} is not {a.legacy_sha}")
    if r.get("start_from") != a.start:
        bad.append(f"start_from {r.get('start_from')!r} is not {a.start}")
    chk = r.get("checks") or {}
    for k in REQUIRED.get(a.start, ["unknown start"]):
        if chk.get(k) is not True:
            bad.append(f"scenario {k}: {chk.get(k, 'missing')!r}")
    for pair in ONE_OF:
        got = [k for k in pair if k in chk]
        if len(got) != 1 or chk[got[0]] is not True:
            bad.append(f"scenario one of {pair}: {[(k, chk.get(k)) for k in pair]}")
    code = r.get("hold_worker_exit_code")
    if not (isinstance(code, str) and code.isdigit()):
        bad.append(f"hold worker exit code {code!r} is not a recorded exit code")
    elif code != "0" and chk.get("unclean_stop_remembered") is not True:
        bad.append(f"worker exited {code} in the hold but unclean_stop_remembered is not true")
    false = [k for k, v in chk.items() if v is not True]
    if false:
        bad.append(f"checks not true: {false}")
    if r.get("migration_image") != a.image_id:
        bad.append(f"migration ran {r.get('migration_image')!r}, not {a.image_id}")
    if r.get("migration_exit_code") != "0":
        bad.append(f"migration exit code {r.get('migration_exit_code')!r}")
    roles = r.get("role_images") or {}
    for ph in PHASES:
        seen = roles.get(ph)
        if not seen:
            bad.append(f"no role images recorded {ph}")
            continue
        if set(seen) != ROLES:
            bad.append(f"{ph} records roles {sorted(seen)}, not exactly {sorted(ROLES)}")
        for role, img in seen.items():
            if img != a.image_id:
                bad.append(f"{role} {ph} ran {img!r}, not {a.image_id}")
    digests = r.get("repo_digests")
    if not isinstance(digests, list) or a.ref not in digests:
        bad.append(f"the image qualified does not carry the digest {a.ref} (repo digests {digests!r})")
    # The records the controller wrote carry the registry reference, as a deploy's would.
    if r.get("ref") != a.ref:
        bad.append(f"the lane ran with ref {r.get('ref')!r}, not {a.ref}")
    mine = [l for l in (r.get("receipts") or []) if len(l.split()) > 1 and l.split()[1] == a.sha]
    if not mine:
        bad.append("no receipt for this commit")
    for line in mine:
        if f" ref={a.ref} " not in line + " ":
            bad.append(f"receipt without the digest reference: {line!r}")
    pend = (r.get("records_pending_after_kill") or "").split()
    if not pend or pend[-1] != f"ref={a.ref}":
        bad.append(f"the pending record after the kill does not end with ref={a.ref}: {pend!r}")
    if r.get("image_id") != a.image_id:
        bad.append(f"the image qualified is {r.get('image_id')!r}, not {a.image_id}")
    return bad


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("report")
    for k in ("--sha", "--legacy-sha", "--start", "--image-id", "--ref", "--run-id"):
        ap.add_argument(k, required=True)
    a = ap.parse_args()
    try:
        r = json.load(open(a.report))
    except Exception as exc:  # no report is a failed qualification
        print(f"GATE FAIL: no readable report ({type(exc).__name__})")
        sys.exit(1)
    bad = check(r, a)
    for b in bad:
        print("GATE FAIL:", b)
    if bad:
        sys.exit(1)
    print(f"GATE PASS: {a.start} layout from {a.legacy_sha}, {len(r['checks'])} scenarios, "
          f"migration and roles on {a.image_id} ({a.ref})")


if __name__ == "__main__":
    main()
