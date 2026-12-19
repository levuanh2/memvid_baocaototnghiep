"""M1-PD-005: the RG-01 worker smoke verdict passes only a complete, exact report.

Invented report records, no worker and no database: each must fail the pure `evaluate`.
"""
from __future__ import annotations

import copy
import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "m1_rg01_worker_smoke", Path(__file__).resolve().parents[1] / "scripts" / "m1_rg01_worker_smoke.py")
smoke = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(smoke)


def good() -> dict:
    return {
        "identity": {"app_worktree_clean": True},
        "isolation": {"attested_before_start": True, "interfaces": ["lo"], "isolated": True,
                      "egress_probe": {f"{h}:{p}": "ENETUNREACH" for h, p in smoke.EGRESS_TARGETS},
                      "listen_addresses": "127.0.0.1", "hosted_or_production_db": False},
        "invalid_posture": [{"case": label, "exit": 2, "stderr": code, "heartbeats_after": 0,
                             "jobs_after": 0} for label, _r, _c, code in smoke.INVALID],
        "positive": {"same_pid_exec": True, "worker_rows": 1, "heartbeat_advanced": True,
                     "worker_id_prefix_ok": True, "first_heartbeat_seconds": 1.5, "sigterm_exit": 0,
                     "heartbeat_unchanged_after_exit": True, "db_connections_after_exit": 0,
                     "jobs_rows": 0}}


def test_complete_report_passes():
    assert smoke.evaluate(good())[0] == "pass"


def _mutate(path, value):
    r = copy.deepcopy(good())
    *parents, last = path
    node = r
    for k in parents:
        node = node[k]
    if value is KeyError:
        del node[last]
    else:
        node[last] = value
    return r


@pytest.mark.parametrize("label, record", [
    ("wrong refusal reason", _mutate(("invalid_posture", 0, "stderr"), "HITL_NOT_EXPLICITLY_OFF")),
    ("refusal with extra text", _mutate(("invalid_posture", 2, "stderr"), "HITL_NOT_EXPLICITLY_OFF,ROLE_UNVERIFIED")),
    ("refused with wrong exit", _mutate(("invalid_posture", 3, "exit"), 1)),
    ("heartbeat during refusal", _mutate(("invalid_posture", 4, "heartbeats_after"), 1)),
    ("refusal case missing", _mutate(("invalid_posture",), good()["invalid_posture"][:-1])),
    ("probe timed out", _mutate(("isolation", "egress_probe", "1.1.1.1:443"), "timeout")),
    ("probe refused, not unreachable", _mutate(("isolation", "egress_probe", "8.8.8.8:53"), "ECONNREFUSED")),
    ("probe connected", _mutate(("isolation", "egress_probe", "1.1.1.1:443"), "connected")),
    ("probe missing", _mutate(("isolation", "egress_probe"), {"1.1.1.1:443": "ENETUNREACH"})),
    ("no isolation attestation", _mutate(("isolation", "attested_before_start"), KeyError)),
    ("isolation section absent", _mutate(("isolation",), KeyError)),
    ("extra network interface", _mutate(("isolation", "interfaces"), ["eth0", "lo"])),
    ("database not loopback", _mutate(("isolation", "listen_addresses"), "*")),
    ("no first heartbeat time", _mutate(("positive", "first_heartbeat_seconds"), None)),
    ("heartbeat did not advance", _mutate(("positive", "heartbeat_advanced"), False)),
    ("unclean exit", _mutate(("positive", "sigterm_exit"), "killed after 20 s")),
    ("heartbeat after exit", _mutate(("positive", "heartbeat_unchanged_after_exit"), False)),
    ("connection left open", _mutate(("positive", "db_connections_after_exit"), 1)),
    ("positive section absent", _mutate(("positive",), KeyError)),
])
def test_incomplete_or_wrong_reports_fail(label, record):
    result, checks = smoke.evaluate(record)
    assert result == "fail", label
    assert not all(checks.values())
