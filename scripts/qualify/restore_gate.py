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
DISPOSITIONS = ("index_metadata_present", "retry_required", "deleted", "no_chunks")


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


def _closes_once(states) -> bool:
    """Ordered samples of one phase: some forwarded (or none), then closed to the end; a reopen
    after the first close, or any other state, fails (Personal Dot 6483965965)."""
    if not states or states[-1] != "closed" or not set(states) <= {"closed", "forwarded"}:
        return False
    first = states.index("closed")
    return all(x == "closed" for x in states[first:])


def _report_ok(rpt, expect_ids) -> bool:
    """Counts recomputed from the rows, one row per document, every PostgreSQL document present."""
    try:
        docs = rpt["documents"]
        ids = [d["document_id"] for d in docs]
        counts = {k: sum(1 for d in docs if d["disposition"] == k) for k in DISPOSITIONS}
        return (rpt.get("read_only") is True and len(ids) == len(set(ids)) and sorted(ids) == sorted(expect_ids)
                and all(d["disposition"] in DISPOSITIONS for d in docs) and rpt["counts"] == counts
                and rpt["id_reuse_rows"] == sum(d["id_reuse_rows"] for d in docs)
                and rpt["duplicate_id_rows"] == sum(d["duplicate_id_rows"] for d in docs)
                and rpt["clean"] == (counts["retry_required"] == 0 and rpt["id_reuse_rows"] == 0 and rpt["duplicate_id_rows"] == 0))
    except (KeyError, TypeError):
        return False


def _clean_cycle(ev, image_roles, image) -> bool:
    dies = [e for e in ev if e.get("action") == "die" and e.get("name") in ROLES]
    starts = [e for e in ev if e.get("action") == "start" and e.get("name") in ROLES]
    return (sorted(e["name"] for e in dies) == sorted(ROLES) and all(e.get("exitCode") == "0" for e in dies)
            and sorted(e["name"] for e in starts) == sorted(ROLES)
            and max(e["t"] for e in dies) < min(e["t"] for e in starts)
            and all((image_roles or {}).get(r, "").split() == [image, "running"] for r in ROLES))


def _owner_reconciled(o, expect_before, expect_after) -> bool:
    """After a swap. expect_before / expect_after: every accepted document so far (A, C, C's
    retry) with the disposition it must have in the first and the fresh report; the set must
    be exactly PostgreSQL's own list, so no document may silently disappear (Personal Dot
    6484894473). Each retry_required document is settled through the application; the ingress
    stays closed and the records stay in place on the unclean report; the fresh report is clean;
    only then the reopen, with A read back."""
    try:
        if not expect_before or any(not k for k in expect_before):
            return False
        before, after = o["report_before"], o["report_after"]
        known = sorted(expect_before)
        rb_docs = {d["document_id"]: d["disposition"] for d in before["documents"]}
        ra_docs = {d["document_id"]: d["disposition"] for d in after["documents"]}
        retry = {k for k, v in expect_before.items() if v == "retry_required"}
        a_sid = next(k for k, v in expect_before.items() if v == "index_metadata_present")
        diag = before["clean"] is True or (o["probe_while_unclean"] == "closed" and o["record_present_while_unclean"] is True)
        return (sorted(o["pg_document_ids"]) == known and sorted(o["pg_document_ids_after"]) == known
                and _report_ok(before, known) and _report_ok(after, known)
                and rb_docs == expect_before and ra_docs == expect_after and diag
                and set(o["settled"]) == retry and all(v == [200, "deleted"] for v in o["settled"].values())
                and after["clean"] is True and o["probe_before_reopen"] == "closed"
                and o["restart_rc"] == 0 and o["probe"] == "forwarded"
                and _good_readback(o["readback_a"], a_sid))
    except (KeyError, TypeError, StopIteration):
        return False


def evaluate(rep: dict, expect: dict | None = None) -> dict:
    """expect: the run's own identity, obtained by the caller outside the receipt
    (app_sha, run_id, image)."""
    c: dict = {}
    img = rep.get("image") or ""
    ex = expect or {}
    c["receipt_identity"] = bool(ex) and all(isinstance(ex.get(k), str) and ex[k] and rep.get(k) == ex[k]
                                             for k in ("app_sha", "run_id", "image"))
    pre = rep.get("preflight") or {}
    c["preflight"] = sorted(pre) == sorted(PREFLIGHT) and all(pre[k] is True for k in PREFLIGHT)
    reg = rep.get("register") or {}
    c["registered"] = reg.get("http") in (200, 201) and reg.get("token_present") is True
    a, cc = rep.get("marker_a") or {}, rep.get("marker_c") or {}
    c["uploads_ok_and_distinct"] = _upload_ok(a) and _upload_ok(cc) and a["sid"] != cc["sid"] \
        and a["marker"] != cc["marker"]
    c["a_before_backup_reads_back"] = _good_readback(a.get("readback"), a.get("sid")) \
        and bool(a.get("uploaded_at")) and a["uploaded_at"] < (rep.get("backup") or {}).get("started", "")
    b = rep.get("backup") or {}
    c["backup_one_archive"] = b.get("rc") == 0 and len(b.get("archives") or []) == 1
    c["c_after_backup_reads_back"] = _good_readback(cc.get("readback_before_restore"), cc.get("sid")) \
        and b.get("finished", "") < cc.get("uploaded_at", "")

    r = rep.get("restore") or {}
    c["restore_held_not_reopened"] = r.get("rc") == 0 and r.get("probe_after") == "closed" \
        and "restore held" in (r.get("out_tail") or "") and "restore HELD" in (r.get("state_text") or "") \
        and "staged copy at /opt/memvid/.restore-" in (r.get("state_text") or "") \
        and _closes_once(_states(rep, "restore"))
    c["restore_roles_cycled_on_recorded_image"] = _clean_cycle(r.get("events") or [], r.get("roles"), img)
    c["restore_kept_live_controller_state"] = r.get("cut_before") is not None \
        and r.get("cut_after") == r.get("cut_before") and r.get("archive_cut") == r.get("cut_before") \
        and len(r.get("archive_state") or []) == 1
    c["restore_previous_files_aside"] = len(r.get("asides") or []) == 1 and bool(r.get("live_hash")) \
        and r.get("aside_hash") == r.get("live_hash")
    rpt = r.get("report") or {}
    docs = {d.get("document_id"): d for d in rpt.get("documents") or []}
    c["report_every_document_disposed"] = _report_ok(rpt, r.get("pg_document_ids") or [])
    c["report_a_present_c_retry"] = (docs.get(a.get("sid")) or {}).get("disposition") == "index_metadata_present" \
        and (docs.get(cc.get("sid")) or {}).get("disposition") == "retry_required"
    # C's ids are not handed out again (the application numbers above every PostgreSQL id), and
    # the numbering before #365 would have reused them; C alone keeps the report unclean.
    c["report_c_unclean_without_reuse"] = rpt.get("clean") is False and rpt.get("id_reuse_rows") == 0 \
        and rpt.get("duplicate_id_rows") == 0 \
        and (docs.get(cc.get("sid")) or {}).get("index_only_reuse_rows", 0) > 0 \
        and isinstance(rpt.get("next_id"), int) and isinstance(rpt.get("next_index_id"), int) \
        and rpt["next_id"] > rpt["next_index_id"]
    hc = r.get("bound_readback_c") or {}
    c["held_bound_reader_c_missing_from_search"] = hc.get("source") == [200, "ready"] and hc.get("search_http") == 200 \
        and cc.get("sid") not in (hc.get("hits") or []) and hc.get("chunks") == ["1"]
    c["held_bound_reader_a_reads_back"] = _good_readback(r.get("bound_readback_a"), a.get("sid")) \
        and r.get("bound_readback_before_writes") is True
    bb = r.get("b_attempt") or {}
    c["held_b_rejected_and_not_admitted"] = bb.get("http") not in range(200, 300) \
        and bb.get("docs_before") is not None and bb.get("docs_after") == bb.get("docs_before")
    rr = r.get("restart_while_held") or {}
    c["held_restart_refused"] = rr.get("rc") not in (0, None) and "awaits the owner's reconciliation" in (rr.get("out") or "") \
        and rr.get("probe") == "closed"

    o = rep.get("owner") or {}
    c["owner_blocked_on_unclean_report"] = o.get("first_report_clean") is False and o.get("reopen_blocked_by_report") is True \
        and o.get("probe_while_blocked") == "closed" and o.get("state_present_while_blocked") is True
    ar = o.get("report_after_remediation") or {}
    adocs = {d.get("document_id"): d for d in ar.get("documents") or []}
    settle = o.get("owner_settles_c") or {}
    old_ids = settle.get("old_c_embedding_ids") or []
    c["owner_settles_c_through_the_app"] = settle.get("delete_http") == 200 and settle.get("delete_status") == "deleted" \
        and len(old_ids) == 1 and settle.get("rows_after") == ["1"]
    # The fresh report is held against PostgreSQL's own document list, read separately
    # (Personal Dot 6484400916).
    c["owner_fresh_report_clean_before_reopen"] = _report_ok(ar, o.get("pg_document_ids_after_remediation") or []) \
        and sorted(o.get("pg_document_ids_after_remediation") or []) == sorted(r.get("pg_document_ids") or []) \
        and ar.get("clean") is True \
        and (adocs.get(cc.get("sid")) or {}).get("disposition") == "deleted" \
        and (adocs.get(a.get("sid")) or {}).get("disposition") == "index_metadata_present" \
        and len(old_ids) == 1 and o.get("probe_before_reopen") == "closed"
    c["owner_reopens_only_after_clean_report"] = o.get("state_present_at_reopen") is False and o.get("restart_rc") == 0 \
        and o.get("probe") == "forwarded" and all((o.get("roles") or {}).get(x, "").split() == [img, "running"] for x in ROLES) \
        and _states(rep, "owner")[-1:] == ["forwarded"] and _states(rep, "owner")[0] == "closed"
    c["owner_a_still_reads_back"] = _good_readback(o.get("readback_a"), a.get("sid"))
    retry = o.get("c_retry") or {}
    rids = retry.get("embedding_ids") or []
    c["owner_c_retry_own_identity"] = _upload_ok(retry) and retry["sid"] not in (a.get("sid"), cc.get("sid")) \
        and retry.get("marker") == cc.get("marker") and _good_readback(retry.get("readback"), retry["sid"]) \
        and len(rids) == 1 and retry.get("rows_per_id") == {rids[0]: 1} \
        and len(old_ids) == 1 and rids[0].isdigit() and old_ids[0].isdigit() and int(rids[0]) > int(old_ids[0])

    f = rep.get("restore_failure") or {}
    new = (f.get("new_aside") or [None])[0]
    c["failure_held_with_incident"] = f.get("rc") not in (0, None) and f.get("probe") == "closed" and f.get("marker") is True \
        and bool(new) and f"previous data at /opt/memvid/{new}" in (f.get("incident") or "") \
        and "restored data in /opt/memvid/data" in (f.get("incident") or "") \
        and "FAILED after the swap" in (f.get("state_text") or "") and f.get("aside_hash") == f.get("live_hash") \
        and bool(f.get("live_hash")) and _closes_once(_states(rep, "restore_failure"))
    fr = f.get("restart") or {}
    c["failure_restart_refused"] = fr.get("rc") not in (0, None) and fr.get("probe") == "closed" \
        and ("incident is recorded" in (fr.get("out") or "") or "awaits the owner's reconciliation" in (fr.get("out") or ""))
    # The second restore brings back the archive, which lacks C's retry: it must be reported
    # retry_required and settled before the reopen (Dot Business 8003125064).
    # Every document accepted so far, with the status it already has: A present, C deleted by its
    # owner, C's retry absent from the re-restored archive (retry_required, then deleted).
    ra, rc_, rr = a.get("sid"), cc.get("sid"), retry.get("sid")
    c["failure_owner_reconciles_every_id"] = _owner_reconciled(
        rep.get("owner_after_failure") or {},
        {ra: "index_metadata_present", rc_: "deleted", rr: "retry_required"},
        {ra: "index_metadata_present", rc_: "deleted", rr: "deleted"})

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
    c["rename_failure_owner_reconciles_every_id"] = _owner_reconciled(
        rep.get("owner_after_rename") or {},
        {ra: "index_metadata_present", rc_: "deleted", rr: "deleted"},
        {ra: "index_metadata_present", rc_: "deleted", rr: "deleted"})
    c["no_stop"] = "stopped" not in rep
    return c


def main(argv) -> int:
    # restore_gate.py <restore.json> <app_sha> <run_id> <image>
    rep = json.load(open(argv[1]))
    chk = evaluate(rep, {"app_sha": argv[2], "run_id": argv[3], "image": argv[4]} if len(argv) == 5 else None)
    fails = [k for k, v in chk.items() if v is not True]
    print("RESTORE GATE", "PASS" if not fails else "FAIL", f"{len(chk) - len(fails)}/{len(chk)}", fails)
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
