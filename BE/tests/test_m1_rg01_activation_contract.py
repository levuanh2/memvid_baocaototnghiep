"""M1 RG-01: the candidate activation verdict never passes on liveness alone.

Invented records, no process and no database. Each made-up record below must fail the pure
`evaluate_activation` / `evaluate` of BE/scripts/m1_rg01_activation_check.py; only the
complete record passes. Web `/health` is 200 in every failing role record, so a pass could
only come from liveness standing in for posture.
"""
from __future__ import annotations

import copy
import importlib.util
from pathlib import Path

import pytest

_path = Path(__file__).resolve().parents[1] / "scripts" / "m1_rg01_activation_check.py"
_spec = importlib.util.spec_from_file_location("m1_rg01_activation_check", _path)
act = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(act)

WEB_CMD = ["python", "-m", "gunicorn", "-w", "1", "-k", "gthread", "--threads", "4",
           "-b", "0.0.0.0:8080", "--timeout", "300", "app.main:app"]


def role(name: str) -> dict:
    rec = {
        "posture_evidence": {"read_from": "/proc/PID/environ after exec",
                             "environ_posture": {"PROCESS_ROLE": name, "AUTH_PROTECT_APP_APIS": "true",
                                                 "HITL_ENABLED": "off"},
                             "wrapper_assess_issues": []},
        "launch": {"argv": ["python", "/w/guarded_entry.py", name],
                   "exec_cmdline": WEB_CMD if name == "web" else ["python", "-m", "app.jobs.guided_worker"],
                   "via_guarded_entry": True, "exec_matches_wrapper_plan": True, "same_pid": True},
        "sigterm_exit": 0}
    if name == "web":
        rec.update({"health_status": 200, "unauthenticated_list_indexed": 401})
    else:
        rec.update({"new_worker_rows": 1, "heartbeat_advanced": True})
    return rec


def record() -> dict:
    return {"roles": {"web": role("web"), "mindmap-worker": role("mindmap-worker")}}


def edit(path, value, base=None):
    r = copy.deepcopy(base or record())
    *parents, last = path
    node = r
    for key in parents:
        node = node[key]
    if value is DROP:
        node.pop(last)
    else:
        node[last] = value
    return r


DROP = object()


def test_complete_record_passes():
    verdict, checks = act.evaluate_activation(record())
    assert verdict == "pass", checks


BAD = {
    "web posture evidence missing": (("roles", "web", "posture_evidence"), None),
    "web posture evidence dropped": (("roles", "web", "posture_evidence"), DROP),
    "web posture key missing": (("roles", "web", "posture_evidence", "environ_posture"),
                                {"PROCESS_ROLE": "web", "HITL_ENABLED": "off"}),
    "web posture from harness intent, not the process": (
        ("roles", "web", "posture_evidence", "read_from"), "harness env dict"),
    "web wrapper assess not recorded": (("roles", "web", "posture_evidence", "wrapper_assess_issues"), None),
    "web wrapper assess not empty": (("roles", "web", "posture_evidence", "wrapper_assess_issues"),
                                     ["AUTH_NOT_EXPLICITLY_ON"]),
    "web auth false in process": (("roles", "web", "posture_evidence", "environ_posture",
                                   "AUTH_PROTECT_APP_APIS"), "false"),
    "web auth unset in process": (("roles", "web", "posture_evidence", "environ_posture",
                                   "AUTH_PROTECT_APP_APIS"), None),
    "web hitl on in process": (("roles", "web", "posture_evidence", "environ_posture", "HITL_ENABLED"), "on"),
    "web role label wrong": (("roles", "web", "posture_evidence", "environ_posture", "PROCESS_ROLE"),
                             "mindmap-worker"),
    "web started without the wrapper": (("roles", "web", "launch", "via_guarded_entry"), False),
    "web image differs from the wrapper plan": (("roles", "web", "launch", "exec_matches_wrapper_plan"), False),
    "web launch not recorded": (("roles", "web", "launch"), DROP),
    "web anonymous list allowed": (("roles", "web", "unauthenticated_list_indexed"), 200),
    "web not stopped cleanly": (("roles", "web", "sigterm_exit"), "killed after 30 s"),
    "web role absent": (("roles", "web"), DROP),
    "worker role absent": (("roles", "mindmap-worker"), DROP),
    "worker posture evidence missing": (("roles", "mindmap-worker", "posture_evidence"), None),
    "worker hitl unset in process": (("roles", "mindmap-worker", "posture_evidence", "environ_posture",
                                      "HITL_ENABLED"), None),
    "worker started without the wrapper": (("roles", "mindmap-worker", "launch", "via_guarded_entry"), False),
    "worker heartbeat not advancing": (("roles", "mindmap-worker", "heartbeat_advanced"), False),
    "worker heartbeat rows ambiguous": (("roles", "mindmap-worker", "new_worker_rows"), 2),
    "worker no heartbeat": (("roles", "mindmap-worker", "new_worker_rows"), 0),
}


@pytest.mark.parametrize("label", sorted(BAD))
def test_made_up_record_fails_even_with_health_200(label):
    path, value = BAD[label]
    r = edit(path, value)
    web = r["roles"].get("web")
    if web is not None:
        assert web.get("health_status") == 200  # liveness stays green in every case
    assert act.evaluate_activation(r)[0] == "fail", label


@pytest.mark.parametrize("values,role,codes", [
    ({"PROCESS_ROLE": "web", "AUTH_PROTECT_APP_APIS": "on", "HITL_ENABLED": "0"}, "web", []),
    ({"PROCESS_ROLE": " Web ", "AUTH_PROTECT_APP_APIS": "YES", "HITL_ENABLED": "No"}, "web", []),
    ({"PROCESS_ROLE": "web", "AUTH_PROTECT_APP_APIS": "", "HITL_ENABLED": "off"}, "web",
     ["AUTH_NOT_EXPLICITLY_ON"]),
    ({"PROCESS_ROLE": "web", "AUTH_PROTECT_APP_APIS": "true", "HITL_ENABLED": ""}, "web",
     ["HITL_NOT_EXPLICITLY_OFF"]),
    ({"PROCESS_ROLE": None, "AUTH_PROTECT_APP_APIS": None, "HITL_ENABLED": None}, "mindmap-worker",
     ["ROLE_UNVERIFIED", "AUTH_NOT_EXPLICITLY_ON", "HITL_NOT_EXPLICITLY_OFF"]),
    ({"PROCESS_ROLE": "admin", "AUTH_PROTECT_APP_APIS": "true", "HITL_ENABLED": "off"}, "admin",
     ["ROLE_UNVERIFIED"]),
])
def test_posture_mirror_matches_the_wrapper_codes(values, role, codes):
    # Same sets and codes as docs/release/m1/fixtures/rg01/posture.py at 747f81bb.
    assert act.posture_issues(values, role) == codes


def report() -> dict:
    def scenario(name):
        web_mode, with_worker, changes, _exp = act.SCENARIOS[name]
        r = record()
        if name == "web_bypass_auth_unset":
            r["roles"]["web"]["posture_evidence"]["environ_posture"]["AUTH_PROTECT_APP_APIS"] = None
            r["roles"]["web"]["posture_evidence"]["wrapper_assess_issues"] = ["AUTH_NOT_EXPLICITLY_ON"]
            r["roles"]["web"]["launch"].update(via_guarded_entry=False, exec_matches_wrapper_plan=False)
            r["roles"]["web"]["unauthenticated_list_indexed"] = 200
        if name == "web_bypass_posture_set":
            r["roles"]["web"]["launch"]["via_guarded_entry"] = False
        if name == "worker_absent":
            r["roles"].pop("mindmap-worker")
        r["verdict"] = act.evaluate_activation(r)[0]
        return r
    return {"identity": {"app_worktree_clean": True},
            "isolation": {"attested_before_start": True, "interfaces": ["lo"],
                          "egress_probe": {f"{h}:{p}": "ENETUNREACH" for h, p in act.smoke.EGRESS_TARGETS},
                          "listen_addresses": "127.0.0.1", "hosted_or_production_db": False},
            "scenarios": {name: scenario(name) for name in act.SCENARIOS},
            "jobs_rows_at_end": 0, "db_connections_at_end": 0}


def test_complete_report_passes():
    verdict, checks = act.evaluate(report())
    assert verdict == "pass", checks


REPORT_BAD = {
    "candidate missing": (("scenarios", "candidate"), DROP),
    "candidate fails": (("scenarios", "candidate", "roles", "web", "posture_evidence"), None),
    "recorded verdict disagrees": (("scenarios", "worker_absent", "verdict"), "pass"),
    "negative without health 200": (("scenarios", "web_bypass_posture_set", "roles", "web",
                                     "health_status"), 503),
    "negative fails for another reason": (("scenarios", "web_bypass_posture_set", "roles", "web",
                                           "unauthenticated_list_indexed"), 200),
    "negative scenario missing": (("scenarios", "web_bypass_auth_unset"), DROP),
    "not isolated": (("isolation", "interfaces"), ["eth0", "lo"]),
    "egress reachable": (("isolation", "egress_probe", "1.1.1.1:443"), "connected"),
    "db not loopback": (("isolation", "listen_addresses"), "*"),
    "dirty worktree": (("identity", "app_worktree_clean"), False),
    "jobs touched": (("jobs_rows_at_end",), 1),
    "connections left": (("db_connections_at_end",), 1),
}


@pytest.mark.parametrize("label", sorted(REPORT_BAD))
def test_made_up_report_fails(label):
    path, value = REPORT_BAD[label]
    assert act.evaluate(edit(path, value, report()))[0] == "fail", label
