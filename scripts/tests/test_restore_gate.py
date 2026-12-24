#!/usr/bin/env python3
"""restore_gate.py against a synthetic good receipt and benign negatives (Personal Dot 6483533350):
each negative changes one raw field and must fail the named check, nothing else being needed."""
from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "qualify"))
import restore_gate  # noqa: E402

IMG = "sha256:" + "a" * 64
EXPECT = {"app_sha": "f" * 40, "run_id": "123.1.restore", "image": IMG}
A, C, R = "aaaaaaaa-1111", "cccccccc-3333", "rrrrrrrr-9999"


def rb(sid, marker_top=True, chunks="1"):
    return {"source": [200, "ready"], "search_http": 200, "hits": [sid], "marker_top": marker_top, "chunks": [chunks]}


def recon(ids, before, settled, after):
    def report(disp):
        docs = [{"document_id": i, "disposition": disp.get(i, "index_metadata_present"), "id_reuse_rows": 0,
                 "index_only_reuse_rows": 0, "duplicate_id_rows": 0} for i in ids]
        counts = {k: sum(1 for d in docs if d["disposition"] == k)
                  for k in ("index_metadata_present", "retry_required", "deleted", "no_chunks")}
        return {"read_only": True, "documents": docs, "counts": counts, "id_reuse_rows": 0, "duplicate_id_rows": 0,
                "clean": counts["retry_required"] == 0}
    return {"pg_document_ids": list(ids), "report_before": report(before), "settled": dict(settled),
            "report_after": report(after), "pg_document_ids_after": list(ids), "probe_before_reopen": "closed",
            "probe_while_unclean": "closed", "record_present_while_unclean": True,
            "restart_rc": 0, "probe": "forwarded", "readback_a": rb(A)}


def good():
    roles = {r: f"{IMG} running" for r in restore_gate.ROLES}
    ev = [{"t": 1, "action": "die", "name": "memvid_mindmap_worker", "exitCode": "0"},
          {"t": 2, "action": "die", "name": "memvid_backend", "exitCode": "0"},
          {"t": 3, "action": "start", "name": "memvid_backend", "exitCode": None},
          {"t": 4, "action": "start", "name": "memvid_mindmap_worker", "exitCode": None}]
    def doc_row(sid, disp, old=0, ids=("0",)):
        return {"document_id": sid, "disposition": disp, "id_reuse_rows": 0, "index_only_reuse_rows": old,
                "duplicate_id_rows": 0, "embedding_ids": list(ids)}
    return {
        "image": IMG, "app_sha": EXPECT["app_sha"], "run_id": EXPECT["run_id"],
        "preflight": {k: True for k in restore_gate.PREFLIGHT},
        "register": {"http": 201, "token_present": True},
        "marker_a": {"upload": 201, "sid": A, "marker": "mka1234abcd", "uploaded_at": "2026-12-23T09:59:00", "readback": rb(A)},
        "backup": {"rc": 0, "archives": ["memvid-data-x.tar.gz"], "started": "2026-12-23T09:59:30", "finished": "2026-12-23T10:00:00"},
        "marker_c": {"upload": 201, "sid": C, "marker": "mkc1234abcd", "uploaded_at": "2026-12-23T10:00:05",
                     "readback_before_restore": rb(C)},
        "restore": {"rc": 0, "probe_after": "closed", "out_tail": "... restore held — traffic stays closed",
                    "state_text": "t restore started ...; staged copy at /opt/memvid/.restore-Ab12Cd/data\nt restore HELD: ...",
                    "events": ev, "roles": roles,
                    "cut_before": "2026-12-23T09:00:00Z\n", "cut_after": "2026-12-23T09:00:00Z\n",
                    "archive_cut": "2026-12-23T09:00:00Z\n", "archive_state": [".restore-archive-prestop-1"],
                    "asides": ["data.pre-restore-1"], "live_hash": "h1", "aside_hash": "h1",
                    "report": {"read_only": True, "counts": {"index_metadata_present": 1, "retry_required": 1, "deleted": 0, "no_chunks": 0},
                               "id_reuse_rows": 0, "index_only_reuse_rows": 1, "duplicate_id_rows": 0, "clean": False,
                               "next_index_id": 1, "next_id": 2,
                               "documents": [doc_row(A, "index_metadata_present"), doc_row(C, "retry_required", 1, ("1",))]},
                    "pg_document_ids": [A, C], "bound_readback_a": rb(A), "bound_readback_before_writes": True,
                    "bound_readback_c": {"source": [200, "ready"], "search_http": 200, "hits": [A], "marker_top": False, "chunks": ["1"]},
                    "b_attempt": {"http": 503, "docs_before": 2, "docs_after": 2},
                    "restart_while_held": {"rc": 1, "out": "a restore awaits the owner's reconciliation", "probe": "closed"}},
        "owner": {"dispositions": {A: "index_metadata_present", C: "retry_required"}, "first_report_clean": False,
                  "reopen_blocked_by_report": True, "probe_while_blocked": "closed", "state_present_while_blocked": True,
                  "owner_settles_c": {"old_c_embedding_ids": ["1"], "delete_http": 200, "delete_status": "deleted", "rows_after": ["1"]},
                  "report_after_remediation": {"read_only": True, "counts": {"index_metadata_present": 1, "retry_required": 0, "deleted": 1, "no_chunks": 0},
                                               "id_reuse_rows": 0, "index_only_reuse_rows": 1, "duplicate_id_rows": 0, "clean": True,
                                               "documents": [doc_row(A, "index_metadata_present"), doc_row(C, "deleted", 1, ("1",))]},
                  "pg_document_ids_after_remediation": [A, C],
                  "probe_before_reopen": "closed", "state_present_at_reopen": False,
                  "restart_rc": 0, "probe": "forwarded", "roles": roles, "readback_a": rb(A),
                  "c_retry": {"upload": 201, "sid": R, "marker": "mkc1234abcd", "readback": rb(R),
                              "embedding_ids": ["2"], "rows_per_id": {"2": 1}}},
        "restore_failure": {"rc": 1, "probe": "closed", "marker": True, "new_aside": ["data.pre-restore-2"],
                            "incident": "t restore stopped after the data swap: restored data in /opt/memvid/data, "
                                        "previous data at /opt/memvid/data.pre-restore-2; nothing reopened",
                            "state_text": "t FAILED after the swap (exit 1)", "live_hash": "h2", "aside_hash": "h2",
                            "restart": {"rc": 1, "out": "an ingress incident is recorded", "probe": "closed"}},
        "owner_after_failure": recon([A, C, R], {R: "retry_required", C: "deleted"}, {R: [200, "deleted"]},
                                     {R: "deleted", C: "deleted"}),
        "rename_failure": {"rc": 1, "data_missing": True, "aside": "data.pre-restore-3", "staged_kept": True,
                           "state_text": "t FAILED during the swap (exit 1): /opt/memvid/data is MISSING; previous data at "
                                         "/opt/memvid/data.pre-restore-3; restored copy at /opt/memvid/.restore-Ab12Cd/data",
                           "live_hash": "h3", "aside_hash": "h3",
                           "restart": {"rc": 1, "out": "a restore awaits the owner's reconciliation", "probe": "closed"}},
        "owner_after_rename": recon([A, C, R], {R: "deleted", C: "deleted"}, {}, {R: "deleted", C: "deleted"}),
        "timeline": [[1, "restore", "forwarded"], [2, "restore", "closed"], [3, "owner", "closed"], [4, "owner", "forwarded"],
                     [5, "restore_failure", "forwarded"], [6, "restore_failure", "closed"]],
    }

def mutate(path, value):
    def f(rep):
        cur = rep
        for k in path[:-1]:
            cur = cur[k]
        cur[path[-1]] = value
    return f


def vanish(o, sid):
    """Remove one document from both PostgreSQL lists and both reports, counters kept consistent."""
    o["pg_document_ids"] = [i for i in o["pg_document_ids"] if i != sid]
    o["pg_document_ids_after"] = [i for i in o["pg_document_ids_after"] if i != sid]
    for k in ("report_before", "report_after"):
        rep = o[k]
        gone = [d for d in rep["documents"] if d["document_id"] == sid]
        rep["documents"] = [d for d in rep["documents"] if d["document_id"] != sid]
        for d in gone:
            rep["counts"][d["disposition"]] -= 1
    o["settled"].pop(sid, None)


def swap_counts(r):
    r["restore"]["report"]["counts"] = {"index_metadata_present": 0, "retry_required": 2, "deleted": 0, "no_chunks": 0}


NEGATIVES = {
    "baseline_non_200": (mutate(["marker_a", "readback", "source"], [500, None]), "a_before_backup_reads_back"),
    "baseline_empty_hits": (mutate(["marker_a", "readback", "hits"], []), "a_before_backup_reads_back"),
    "baseline_other_doc_first": (mutate(["marker_a", "readback", "hits"], [C, A]), "a_before_backup_reads_back"),
    "a_after_backup_start": (mutate(["marker_a", "uploaded_at"], "2026-12-23T09:59:45"), "a_before_backup_reads_back"),
    "failed_upload": (mutate(["marker_c", "upload"], 500), "uploads_ok_and_distinct"),
    "duplicate_upload": (mutate(["marker_c", "sid"], A), "uploads_ok_and_distinct"),
    "missing_marker": (mutate(["marker_a", "readback", "marker_top"], False), "a_before_backup_reads_back"),
    "zero_chunks": (mutate(["marker_c", "readback_before_restore", "chunks"], ["0"]), "c_after_backup_reads_back"),
    "c_before_backup": (mutate(["marker_c", "uploaded_at"], "2026-12-23T09:59:00"), "c_after_backup_reads_back"),
    "register_failed": (mutate(["register", "http"], 400), "registered"),
    "wrong_app": (mutate(["app_sha"], "0" * 40), "receipt_identity"),
    "wrong_run": (mutate(["run_id"], "999.1.restore"), "receipt_identity"),
    "wrong_image": (mutate(["image"], "sha256:" + "b" * 64), "receipt_identity"),
    "missing_role": (lambda r: r["restore"].__setitem__("events", [e for e in r["restore"]["events"] if e["name"] != "memvid_mindmap_worker"]),
                     "restore_roles_cycled_on_recorded_image"),
    "unclean_stop": (lambda r: r["restore"]["events"][0].__setitem__("exitCode", "137"), "restore_roles_cycled_on_recorded_image"),
    "restore_reopened": (mutate(["restore", "probe_after"], "forwarded"), "restore_held_not_reopened"),
    "restore_excursion": (mutate(["timeline"], [[1, "restore", "closed"], [2, "restore", "forwarded"], [3, "restore", "closed"],
                                                [4, "owner", "closed"], [5, "owner", "forwarded"],
                                                [6, "restore_failure", "forwarded"], [7, "restore_failure", "closed"]]),
                          "restore_held_not_reopened"),
    "stage_not_named": (mutate(["restore", "state_text"], "t restore started\nt restore HELD"), "restore_held_not_reopened"),
    "c_unaccounted": (lambda r: r["restore"]["report"]["documents"].pop(), "report_every_document_disposed"),
    "counts_swapped_same_total": (swap_counts, "report_every_document_disposed"),
    "duplicate_doc_rows": (lambda r: r["restore"]["report"]["documents"].append(dict(r["restore"]["report"]["documents"][0])),
                           "report_every_document_disposed"),
    "c_called_present": (lambda r: r["restore"]["report"]["documents"][1].__setitem__("disposition", "index_metadata_present"),
                         "report_a_present_c_retry"),
    "id_reuse_present": (lambda r: (r["restore"]["report"]["documents"][1].__setitem__("id_reuse_rows", 1),
                                    r["restore"]["report"].__setitem__("id_reuse_rows", 1)),
                         "report_c_unclean_without_reuse"),
    "next_id_not_above_index": (mutate(["restore", "report", "next_id"], 1), "report_c_unclean_without_reuse"),
    "settled_by_row_deletion": (mutate(["owner", "owner_settles_c", "rows_after"], ["0"]), "owner_settles_c_through_the_app"),
    "delete_refused": (mutate(["owner", "owner_settles_c", "delete_http"], 404), "owner_settles_c_through_the_app"),
    "held_c_readback_absent": (lambda r: r["restore"].pop("bound_readback_c"), "held_bound_reader_c_missing_from_search"),
    "held_c_still_found": (mutate(["restore", "bound_readback_c", "hits"], [C]), "held_bound_reader_c_missing_from_search"),
    "bound_reader_after_writes": (mutate(["restore", "bound_readback_before_writes"], False), "held_bound_reader_a_reads_back"),
    "b_admitted": (mutate(["restore", "b_attempt", "docs_after"], 3), "held_b_rejected_and_not_admitted"),
    "restart_allowed_while_held": (mutate(["restore", "restart_while_held", "rc"], 0), "held_restart_refused"),
    "reopened_on_unclean_report": (mutate(["owner", "probe_while_blocked"], "forwarded"), "owner_blocked_on_unclean_report"),
    "no_fresh_report": (mutate(["owner", "report_after_remediation"], None), "owner_fresh_report_clean_before_reopen"),
    "fresh_report_not_clean": (lambda r: r["owner"]["report_after_remediation"].__setitem__("clean", False),
                               "owner_fresh_report_clean_before_reopen"),
    "reopen_with_record_present": (mutate(["owner", "state_present_at_reopen"], True), "owner_reopens_only_after_clean_report"),
    "retry_not_found": (mutate(["owner", "c_retry", "readback", "hits"], []), "owner_c_retry_own_identity"),
    "retry_credited_to_old_c": (mutate(["owner", "c_retry", "readback", "hits"], [C, A]), "owner_c_retry_own_identity"),
    "retry_id_shared": (mutate(["owner", "c_retry", "rows_per_id"], {"2": 2}), "owner_c_retry_own_identity"),
    "retry_reuses_old_c_id": (lambda r: r["owner"]["c_retry"].update({"embedding_ids": ["1"], "rows_per_id": {"1": 1}}),
                              "owner_c_retry_own_identity"),
    "archive_state_restored": (mutate(["restore", "cut_after"], "2026-12-22T00:00:00Z\n"), "restore_kept_live_controller_state"),
    "failure_no_incident": (mutate(["restore_failure", "incident"], ""), "failure_held_with_incident"),
    "rename_no_record": (mutate(["rename_failure", "state_text"], ""), "rename_failure_recorded_outside_data"),
    "rename_stage_dropped": (mutate(["rename_failure", "staged_kept"], False), "rename_failure_recorded_outside_data"),
    "rename_restart_allowed": (mutate(["rename_failure", "restart", "rc"], 0), "rename_failure_restart_refused"),
    "preflight_missing_key": (lambda r: r["preflight"].pop("no_containers"), "preflight"),
    # Dot Business 8003125064: after the second restore, C's retry missing while A is unchanged.
    "failure_retry_missing_a_unchanged": (lambda r: r["owner_after_failure"]["report_before"]["documents"].pop(2),
                                          "failure_owner_reconciles_every_id"),
    "failure_retry_called_present": (lambda r: r["owner_after_failure"]["report_before"]["documents"][2].__setitem__(
        "disposition", "index_metadata_present"), "failure_owner_reconciles_every_id"),
    "failure_reopen_without_settling": (mutate(["owner_after_failure", "settled"], {}), "failure_owner_reconciles_every_id"),
    "failure_reopen_on_unclean_report": (lambda r: r["owner_after_failure"]["report_after"].__setitem__("clean", False),
                                         "failure_owner_reconciles_every_id"),
    "failure_reopened_before_report": (mutate(["owner_after_failure", "probe_before_reopen"], "forwarded"),
                                       "failure_owner_reconciles_every_id"),
    # Personal Dot 6484400916: the fresh report is held against an independent document list.
    "fresh_report_drops_c_and_list": (lambda r: (r["owner"]["report_after_remediation"]["documents"].pop(1),
                                                 r["owner"]["report_after_remediation"]["counts"].__setitem__("deleted", 0)),
                                      "owner_fresh_report_clean_before_reopen"),
    "failure_reopened_while_unclean": (mutate(["owner_after_failure", "probe_while_unclean"], "forwarded"),
                                       "failure_owner_reconciles_every_id"),
    "failure_record_removed_while_unclean": (mutate(["owner_after_failure", "record_present_while_unclean"], False),
                                             "failure_owner_reconciles_every_id"),
    "failure_document_list_changed": (mutate(["owner_after_failure", "pg_document_ids_after"], [A, C]),
                                      "failure_owner_reconciles_every_id"),
    # Personal Dot 6484894473: an accepted document must not disappear from both lists and reports.
    "failure_old_c_vanishes": (lambda r: vanish(r["owner_after_failure"], C), "failure_owner_reconciles_every_id"),
    "rename_old_c_vanishes": (lambda r: vanish(r["owner_after_rename"], C), "rename_failure_owner_reconciles_every_id"),
    "rename_retry_vanishes": (lambda r: vanish(r["owner_after_rename"], R), "rename_failure_owner_reconciles_every_id"),
    "failure_report_missing": (lambda r: r["owner_after_failure"].pop("report_before"), "failure_owner_reconciles_every_id"),
    "failure_probe_missing": (lambda r: r["owner_after_failure"].pop("probe_before_reopen"), "failure_owner_reconciles_every_id"),
    "failure_record_flag_missing": (lambda r: r["owner_after_failure"].pop("record_present_while_unclean"),
                                    "failure_owner_reconciles_every_id"),
    "failure_old_c_status_changed": (lambda r: [d.__setitem__("disposition", "no_chunks") for d in
                                                r["owner_after_failure"]["report_before"]["documents"] if d["document_id"] == C]
                                     and None, "failure_owner_reconciles_every_id"),
    "rename_doc_missing_from_report": (lambda r: r["owner_after_rename"]["report_before"]["documents"].pop(1),
                                       "rename_failure_owner_reconciles_every_id"),
    "rename_unexpected_retry": (lambda r: r["owner_after_rename"]["report_before"]["documents"][2].__setitem__(
        "disposition", "retry_required"), "rename_failure_owner_reconciles_every_id"),
}


class RestoreGate(unittest.TestCase):
    def test_good_passes(self):
        chk = restore_gate.evaluate(good(), EXPECT)
        self.assertEqual([k for k, v in chk.items() if v is not True], [])

    def test_no_expected_identity_fails(self):
        self.assertIs(restore_gate.evaluate(good())["receipt_identity"], False)

    def test_negatives(self):
        for name, (fn, check) in NEGATIVES.items():
            with self.subTest(name):
                rep = copy.deepcopy(good())
                fn(rep)
                chk = restore_gate.evaluate(rep, EXPECT)
                self.assertIs(chk[check], False, name)


if __name__ == "__main__":
    unittest.main(verbosity=1)
