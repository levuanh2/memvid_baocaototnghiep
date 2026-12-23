#!/usr/bin/env python3
"""Verdict for an M1 restore receipt (scripts/qualify/m1_restore_lane.py), derived from its raw
fields only. Nothing here trusts a boolean the lane computed: every check is recomputed from the
recorded HTTP codes, ids, readbacks, the reconciliation report, docker events, the state file's
text and the sampled ingress states (Personal Dot 6483533350, Dot Business 8001225770).

    python3 restore_gate.py <restore.json>      exit 0 PASS, 1 FAIL
"""
from __future__ import annotations

import json
import re
import sys

PREFLIGHT = ("github_hosted", "opt_memvid_fresh", "no_containers", "port_5432_free")
ROLES = ("memvid_backend", "memvid_mindmap_worker")
DISPOSITIONS = ("recovered", "retry_required", "no_chunks")


def _good_readback(rb, sid) -> bool:
    """200 ready, search 200 with the document's own id first and its marker on top, chunks > 0."""
    try:
        return (rb["source"] == [200, "ready"] and rb["search_http"] == 200
                and bool(rb["hits"]) and rb["hits"][0] == sid and rb["marker_top"] is True
                and len(rb["chunks"]) == 1 and int(rb["chunks"][0]) > 0)
    except (KeyError, TypeError, ValueError, IndexError):
        return False


def _upload_ok(d) -> bool:
    return isinstance(d, dict) and d.get("upload") == 201 and isinstance(d.get("sid"), str) \
        and len(d["sid"]) >= 8 and isinstance(d.get("marker"), str) and len(d["marker"]) >= 6


def _states(rep, phase):
    return [e[2] for e in rep.get("timeline") or [] if e[1] == phase]


def _clean_cycle(ev, image_roles, image) -> bool:
    dies = [e for e in ev if e.get("action") == "die" and e.get("name") in ROLES]
    starts = [e for e in ev if e.get("action") == "start" and e.get("name") in ROLES]
    return (sorted(e["name"] for e in dies) == sorted(ROLES) and all(e.get("exitCode") == "0" for e in dies)
            and sorted(e["name"] for e in starts) == sorted(ROLES)
            and max(e["t"] for e in dies) < min(e["t"] for e in starts)
            and all((image_roles or {}).get(r, "").split() == [image, "running"] for r in ROLES))


def evaluate(rep: dict) -> dict:
    c: dict = {}
    img = rep.get("image") or ""
    pre = rep.get("preflight") or {}
    c["preflight"] = sorted(pre) == sorted(PREFLIGHT) and all(pre[k] is True for k in PREFLIGHT)
    reg = rep.get("register") or {}
    c["registered"] = reg.get("http") in (200, 201) and reg.get("token_present") is True
    a, cc = rep.get("marker_a") or {}, rep.get("marker_c") or {}
    c["uploads_ok_and_distinct"] = _upload_ok(a) and _upload_ok(cc) and a["sid"] != cc["sid"] \
        and a["marker"] != cc["marker"]
    c["a_before_backup_reads_back"] = _good_readback(a.get("readback"), a.get("sid"))
    b = rep.get("backup") or {}
    c["backup_one_archive"] = b.get("rc") == 0 and len(b.get("archives") or []) == 1
    c["c_after_backup_reads_back"] = _good_readback(cc.get("readback_before_restore"), cc.get("sid")) \
        and b.get("finished", "") < cc.get("uploaded_at", "")

    r = rep.get("restore") or {}
    c["restore_held_not_reopened"] = r.get("rc") == 0 and r.get("probe_after") == "closed" \
        and "restore held" in (r.get("out_tail") or "") and "restore HELD" in (r.get("state_text") or "") \
        and _states(rep, "restore")[-1:] == ["closed"] and set(_states(rep, "restore")) <= {"closed", "forwarded"}
    c["restore_roles_cycled_on_recorded_image"] = _clean_cycle(r.get("events") or [], r.get("roles"), img)
    c["restore_kept_live_controller_state"] = r.get("cut_before") is not None \
        and r.get("cut_after") == r.get("cut_before") and r.get("archive_cut") == r.get("cut_before") \
        and len(r.get("archive_state") or []) == 1
    c["restore_previous_files_aside"] = len(r.get("asides") or []) == 1 and bool(r.get("live_hash")) \
        and r.get("aside_hash") == r.get("live_hash")
    rpt = r.get("report") or {}
    docs = {d.get("document_id"): d for d in rpt.get("documents") or []}
    c["report_every_document_disposed"] = rpt.get("read_only") is True and bool(docs) \
        and all(d.get("disposition") in DISPOSITIONS for d in docs.values()) \
        and sum((rpt.get("counts") or {}).values()) == len(docs) \
        and sorted(docs) == sorted(r.get("pg_document_ids") or [])
    c["report_a_recovered_c_retry"] = (docs.get(a.get("sid")) or {}).get("disposition") == "recovered" \
        and (docs.get(cc.get("sid")) or {}).get("disposition") == "retry_required"
    c["report_flags_c_id_reuse"] = isinstance(rpt.get("id_reuse_rows"), int) \
        and (docs.get(cc.get("sid")) or {}).get("id_reuse_rows", 0) > 0 \
        and rpt["id_reuse_rows"] == sum(d.get("id_reuse_rows", 0) for d in docs.values())
    c["held_bound_reader_a_reads_back"] = _good_readback(r.get("bound_readback_a"), a.get("sid")) \
        and r.get("bound_readback_before_writes") is True
    bb = r.get("b_attempt") or {}
    c["held_b_rejected_and_not_admitted"] = bb.get("http") not in range(200, 300) \
        and bb.get("docs_before") is not None and bb.get("docs_after") == bb.get("docs_before")
    rr = r.get("restart_while_held") or {}
    c["held_restart_refused"] = rr.get("rc") not in (0, None) and "awaits the owner's reconciliation" in (rr.get("out") or "") \
        and rr.get("probe") == "closed"

    o = rep.get("owner") or {}
    c["owner_reopens_only_after_disposition"] = o.get("dispositions") == {a.get("sid"): "recovered", cc.get("sid"): "retry_required"} \
        and o.get("state_present_at_reopen") is False and o.get("restart_rc") == 0 and o.get("probe") == "forwarded" \
        and all((o.get("roles") or {}).get(x, "").split() == [img, "running"] for x in ROLES) \
        and _states(rep, "owner")[-1:] == ["forwarded"]
    c["owner_a_still_reads_back"] = _good_readback(o.get("readback_a"), a.get("sid"))
    retry = o.get("c_retry") or {}
    c["owner_c_retry_recovered"] = _upload_ok(retry) and retry["sid"] not in (a.get("sid"), cc.get("sid")) \
        and retry.get("marker") == cc.get("marker") and _good_readback(retry.get("readback"), retry["sid"])

    f = rep.get("restore_failure") or {}
    new = (f.get("new_aside") or [None])[0]
    c["failure_held_with_incident"] = f.get("rc") not in (0, None) and f.get("probe") == "closed" and f.get("marker") is True \
        and bool(new) and f"previous data at /opt/memvid/{new}" in (f.get("incident") or "") \
        and "restored data in /opt/memvid/data" in (f.get("incident") or "") \
        and "FAILED after the swap" in (f.get("state_text") or "") and f.get("aside_hash") == f.get("live_hash") \
        and bool(f.get("live_hash")) and set(_states(rep, "restore_failure")) <= {"closed", "forwarded"} \
        and _states(rep, "restore_failure")[-1:] == ["closed"]
    fr = f.get("restart") or {}
    c["failure_restart_refused"] = fr.get("rc") not in (0, None) and fr.get("probe") == "closed" \
        and ("incident is recorded" in (fr.get("out") or "") or "awaits the owner's reconciliation" in (fr.get("out") or ""))
    of = rep.get("owner_after_failure") or {}
    c["failure_owner_reopen"] = of.get("restart_rc") == 0 and of.get("probe") == "forwarded" \
        and _good_readback(of.get("readback_a"), a.get("sid"))

    n = rep.get("rename_failure") or {}
    st = n.get("state_text") or ""
    na = n.get("aside") or ""
    c["rename_failure_recorded_outside_data"] = n.get("rc") not in (0, None) and n.get("data_missing") is True \
        and bool(na) and "is MISSING" in st and f"previous data at /opt/memvid/{na}" in st \
        and bool(re.search(r"restored copy at /opt/memvid/\.restore-[A-Za-z0-9]+/data", st)) \
        and n.get("staged_kept") is True and n.get("aside_hash") == n.get("live_hash") and bool(n.get("live_hash"))
    nr = n.get("restart") or {}
    c["rename_failure_restart_refused"] = nr.get("rc") not in (0, None) and "awaits the owner's reconciliation" in (nr.get("out") or "") \
        and nr.get("probe") == "closed"
    on = rep.get("owner_after_rename") or {}
    c["rename_failure_owner_recovers"] = on.get("restart_rc") == 0 and on.get("probe") == "forwarded" \
        and _good_readback(on.get("readback_a"), a.get("sid"))
    c["no_stop"] = "stopped" not in rep
    return c


def main(argv) -> int:
    rep = json.load(open(argv[1]))
    chk = evaluate(rep)
    fails = [k for k, v in chk.items() if v is not True]
    print("RESTORE GATE", "PASS" if not fails else "FAIL", f"{len(chk) - len(fails)}/{len(chk)}", fails)
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
