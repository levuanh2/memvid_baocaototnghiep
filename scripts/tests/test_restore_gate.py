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
A, C, R = "aaaaaaaa-1111", "cccccccc-3333", "rrrrrrrr-9999"


def rb(sid, marker_top=True, chunks="1"):
    return {"source": [200, "ready"], "search_http": 200, "hits": [sid], "marker_top": marker_top, "chunks": [chunks]}


def good():
    roles = {r: f"{IMG} running" for r in restore_gate.ROLES}
    ev = [{"t": 1, "action": "die", "name": "memvid_mindmap_worker", "exitCode": "0"},
          {"t": 2, "action": "die", "name": "memvid_backend", "exitCode": "0"},
          {"t": 3, "action": "start", "name": "memvid_backend", "exitCode": None},
          {"t": 4, "action": "start", "name": "memvid_mindmap_worker", "exitCode": None}]
    return {
        "image": IMG, "preflight": {k: True for k in restore_gate.PREFLIGHT},
        "register": {"http": 201, "token_present": True},
        "marker_a": {"upload": 201, "sid": A, "marker": "mka1234abcd", "readback": rb(A)},
        "backup": {"rc": 0, "archives": ["memvid-data-x.tar.gz"], "finished": "2026-12-23T10:00:00"},
        "marker_c": {"upload": 201, "sid": C, "marker": "mkc1234abcd", "uploaded_at": "2026-12-23T10:00:05",
                     "readback_before_restore": rb(C)},
        "restore": {"rc": 0, "probe_after": "closed", "out_tail": "... restore held — traffic stays closed",
                    "state_text": "t restore started\nt restore HELD: ...", "events": ev, "roles": roles,
                    "cut_before": "2026-12-23T09:00:00Z\n", "cut_after": "2026-12-23T09:00:00Z\n",
                    "archive_cut": "2026-12-23T09:00:00Z\n", "archive_state": [".restore-archive-prestop-1"],
                    "asides": ["data.pre-restore-1"], "live_hash": "h1", "aside_hash": "h1",
                    "report": {"read_only": True, "counts": {"recovered": 1, "retry_required": 1, "no_chunks": 0},
                               "id_reuse_rows": 1,
                               "documents": [{"document_id": A, "disposition": "recovered", "id_reuse_rows": 0},
                                             {"document_id": C, "disposition": "retry_required", "id_reuse_rows": 1}]},
                    "pg_document_ids": [A, C], "bound_readback_a": rb(A), "bound_readback_before_writes": True,
                    "b_attempt": {"http": 503, "docs_before": 2, "docs_after": 2},
                    "restart_while_held": {"rc": 1, "out": "a restore awaits the owner's reconciliation", "probe": "closed"}},
        "owner": {"dispositions": {A: "recovered", C: "retry_required"}, "state_present_at_reopen": False,
                  "restart_rc": 0, "probe": "forwarded", "roles": roles, "readback_a": rb(A),
                  "c_retry": {"upload": 201, "sid": R, "marker": "mkc1234abcd", "readback": rb(R)}},
        "restore_failure": {"rc": 1, "probe": "closed", "marker": True, "new_aside": ["data.pre-restore-2"],
                            "incident": "t restore stopped after the data swap: restored data in /opt/memvid/data, "
                                        "previous data at /opt/memvid/data.pre-restore-2; nothing reopened",
                            "state_text": "t FAILED after the swap (exit 1)", "live_hash": "h2", "aside_hash": "h2",
                            "restart": {"rc": 1, "out": "an ingress incident is recorded", "probe": "closed"}},
        "owner_after_failure": {"restart_rc": 0, "probe": "forwarded", "readback_a": rb(A)},
        "rename_failure": {"rc": 1, "data_missing": True, "aside": "data.pre-restore-3", "staged_kept": True,
                           "state_text": "t FAILED during the swap (exit 1): /opt/memvid/data is MISSING; previous data at "
                                         "/opt/memvid/data.pre-restore-3; restored copy at /opt/memvid/.restore-Ab12Cd/data",
                           "live_hash": "h3", "aside_hash": "h3",
                           "restart": {"rc": 1, "out": "a restore awaits the owner's reconciliation", "probe": "closed"}},
        "owner_after_rename": {"restart_rc": 0, "probe": "forwarded", "readback_a": rb(A)},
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


NEGATIVES = {
    "baseline_non_200": (mutate(["marker_a", "readback", "source"], [500, None]), "a_before_backup_reads_back"),
    "baseline_empty_hits": (mutate(["marker_a", "readback", "hits"], []), "a_before_backup_reads_back"),
    "baseline_other_doc_first": (mutate(["marker_a", "readback", "hits"], [C, A]), "a_before_backup_reads_back"),
    "failed_upload": (mutate(["marker_c", "upload"], 500), "uploads_ok_and_distinct"),
    "duplicate_upload": (mutate(["marker_c", "sid"], A), "uploads_ok_and_distinct"),
    "missing_marker": (mutate(["marker_a", "readback", "marker_top"], False), "a_before_backup_reads_back"),
    "zero_chunks": (mutate(["marker_c", "readback_before_restore", "chunks"], ["0"]), "c_after_backup_reads_back"),
    "c_before_backup": (mutate(["marker_c", "uploaded_at"], "2026-12-23T09:59:00"), "c_after_backup_reads_back"),
    "register_failed": (mutate(["register", "http"], 400), "registered"),
    "missing_role": (lambda r: r["restore"].__setitem__("events", [e for e in r["restore"]["events"] if e["name"] != "memvid_mindmap_worker"]),
                     "restore_roles_cycled_on_recorded_image"),
    "unclean_stop": (lambda r: r["restore"]["events"][0].__setitem__("exitCode", "137"), "restore_roles_cycled_on_recorded_image"),
    "restore_reopened": (mutate(["restore", "probe_after"], "forwarded"), "restore_held_not_reopened"),
    "c_unaccounted": (lambda r: r["restore"]["report"]["documents"].pop(), "report_every_document_disposed"),
    "c_called_recovered": (mutate(["restore", "report", "documents"], [{"document_id": A, "disposition": "recovered"},
                                                                       {"document_id": C, "disposition": "recovered"}]),
                           "report_a_recovered_c_retry"),
    "bound_reader_after_writes": (mutate(["restore", "bound_readback_before_writes"], False), "held_bound_reader_a_reads_back"),
    "b_admitted": (mutate(["restore", "b_attempt", "docs_after"], 3), "held_b_rejected_and_not_admitted"),
    "restart_allowed_while_held": (mutate(["restore", "restart_while_held", "rc"], 0), "held_restart_refused"),
    "reopen_with_record_present": (mutate(["owner", "state_present_at_reopen"], True), "owner_reopens_only_after_disposition"),
    "retry_not_found": (mutate(["owner", "c_retry", "readback", "hits"], []), "owner_c_retry_recovered"),
    "retry_credited_to_old_c": (mutate(["owner", "c_retry", "readback", "hits"], [C, A]), "owner_c_retry_recovered"),
    "id_reuse_not_flagged": (mutate(["restore", "report", "id_reuse_rows"], 0), "report_flags_c_id_reuse"),
    "archive_state_restored": (mutate(["restore", "cut_after"], "2026-12-22T00:00:00Z\n"), "restore_kept_live_controller_state"),
    "failure_no_incident": (mutate(["restore_failure", "incident"], ""), "failure_held_with_incident"),
    "rename_no_record": (mutate(["rename_failure", "state_text"], ""), "rename_failure_recorded_outside_data"),
    "rename_stage_dropped": (mutate(["rename_failure", "staged_kept"], False), "rename_failure_recorded_outside_data"),
    "rename_restart_allowed": (mutate(["rename_failure", "restart", "rc"], 0), "rename_failure_restart_refused"),
    "preflight_missing_key": (lambda r: r["preflight"].pop("no_containers"), "preflight"),
}


class RestoreGate(unittest.TestCase):
    def test_good_passes(self):
        chk = restore_gate.evaluate(good())
        self.assertEqual([k for k, v in chk.items() if v is not True], [])

    def test_negatives(self):
        for name, (fn, check) in NEGATIVES.items():
            with self.subTest(name):
                rep = copy.deepcopy(good())
                fn(rep)
                chk = restore_gate.evaluate(rep)
                self.assertIs(chk[check], False, name)


if __name__ == "__main__":
    unittest.main(verbosity=1)
