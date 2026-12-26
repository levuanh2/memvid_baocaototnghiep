"""Contract for the RG-01 container rehearsal verdict (scripts/m1_rg01_container_rehearsal.py).

Pure and offline: invented records only, no Docker. The verdict must pass only when every
per-container observation (immutable container id, image id against the independently
expected wrapper image, inspected entrypoint and arguments, host-side process observation
bound by State.Pid, namespace PID and cgroup) agrees, and must fail closed when any of them is
missing or wrong even though liveness stays green (Personal Dot 6345038144).
"""
import copy
import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
_spec = importlib.util.spec_from_file_location("m1_rg01_container_rehearsal",
                                               SCRIPTS / "m1_rg01_container_rehearsal.py")
cr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cr)

WRAP = "sha256:" + "a" * 64
CAND = "sha256:" + "c" * 64
PG = "sha256:" + "e" * 64
NET = {"name": "rg01-0000aaaa-net", "internal": True, "driver": "bridge"}
EXPECTED = {
    "app_commit": "1" * 40, "app_tree": "2" * 40, "candidate_image_id": CAND,
    "wrapper_commit": "3" * 40,
    "wrapper_files": {"guarded_entry.py": {"git_blob": "4" * 40, "sha256": "5" * 64},
                      "posture.py": {"git_blob": "6" * 40, "sha256": "7" * 64}},
    "wrapper_dockerfile_sha256": "8" * 64, "wrapper_image_id": WRAP, "postgres_image_id": PG,
    "rehearsal_script_sha256": "9" * 64, "check_script_sha256": "b" * 64,
}
LAUNCH = {"PORT": "8080", "GUNICORN_THREADS": None, "GUNICORN_TIMEOUT": None}
WEB_CMD = ["/opt/venv/bin/python", "-m", "gunicorn", "-w", "1", "-k", "gthread", "--threads", "4",
           "-b", "0.0.0.0:8080", "--timeout", "300", "app.main:app"]
WORKER_CMD = ["/opt/venv/bin/python", "-m", "app.jobs.guided_worker"]


def role(name: str, cid: str, pid: int, image=WRAP) -> dict:
    rec = {
        "container": {"id": cid, "name": f"x-{name}", "image_id": image, "path": "python",
                      "args": ["/opt/rg01/guarded_entry.py", name], "networks": [NET["name"]],
                      "published_ports": [], "privileged": False, "host_pid": pid},
        "process": {"read_from": "host /proc/<container State.Pid> after exec",
                    "cmdline": WEB_CMD if name == "web" else WORKER_CMD, "nspid": [pid, 1],
                    "cgroup_names_container": cid,
                    "environ_posture": {"PROCESS_ROLE": name, "AUTH_PROTECT_APP_APIS": "true",
                                        "HITL_ENABLED": "off"},
                    "environ_launch": dict(LAUNCH)},
        "egress": {"1.1.1.1:443": "ENETUNREACH", "8.8.8.8:53": "ENETUNREACH"},
        "stop_signal": "SIGTERM", "stop_exit": 0,
    }
    if name == "web":
        rec.update(health_status=200, unauthenticated_list_indexed=401, ready_status=200)
    else:
        rec.update(heartbeat_first={"mindmap-worker:abc123def456": 1765778400.25},
                   heartbeat_second={"mindmap-worker:abc123def456": 1765778403.5})
    return rec


def good_candidate() -> dict:
    return {"roles": {"web": role("web", "d" * 64, 4100),
                      "mindmap-worker": role("mindmap-worker", "f" * 64, 4200)}}


def bypass(auth_unset: bool) -> dict:
    s = good_candidate()
    w = s["roles"]["web"]
    w["container"].update(image_id=CAND, path="sh", args=["-c", "gunicorn ..."])
    w["process"]["cmdline"] = ["sh", "-c", "gunicorn ..."]
    w["stop_exit"] = 137
    if auth_unset:
        w["process"]["environ_posture"]["AUTH_PROTECT_APP_APIS"] = None
        w["unauthenticated_list_indexed"] = 200
    return s


def good_report() -> dict:
    absent = good_candidate()
    del absent["roles"]["mindmap-worker"]
    return {
        "identity": copy.deepcopy(EXPECTED), "network": dict(NET),
        "database": {"image_id": PG, "networks": [NET["name"]], "published_ports": [],
                     "data_on_tmpfs": True, "database": cr.DB, "migrated_by_candidate_image": True},
        "scenarios": {"candidate": good_candidate(), "web_bypass_auth_unset": bypass(True),
                      "web_bypass_posture_set": bypass(False), "worker_absent": absent},
        "jobs_rows_at_end": 0, "containers_left": [], "network_removed": True,
    }


def test_good_report_passes():
    result, checks = cr.evaluate(good_report(), EXPECTED)
    assert result == "pass", checks


def test_candidate_scenario_passes_both_roles():
    verdict, checks = cr.evaluate_scenario(good_candidate(), WRAP, NET)
    assert verdict == "pass", checks


def _set(d: dict, path: str, value):
    keys = path.split(".")
    for k in keys[:-1]:
        d = d[k]
    if value is KeyError:
        d.pop(keys[-1], None)
    else:
        d[keys[-1]] = value


ROLE_BAD = [
    ("container", KeyError), ("container.id", "d" * 12), ("container.id", None),
    ("container.image_id", CAND), ("container.image_id", None), ("container.image_id", "a" * 64),
    ("container.host_pid", 1), ("container.host_pid", None), ("container.host_pid", True),
    ("process", KeyError), ("process.nspid", [4100]), ("process.nspid", [4100, 7]),
    ("process.nspid", [9999, 1]), ("process.nspid", None),
    ("process.cgroup_names_container", None), ("process.cgroup_names_container", "0" * 64),
    ("process.read_from", "harness plan"), ("container.path", "sh"),
    ("container.args", ["/opt/rg01/guarded_entry.py"]),
    ("container.args", ["/tmp/guarded_entry.py", "ROLE"]),
    ("process.cmdline", None), ("process.cmdline", ["python", "-m", "x"]),
    ("process.environ_posture", None), ("process.environ_posture.HITL_ENABLED", KeyError),
    ("process.environ_posture.AUTH_PROTECT_APP_APIS", "false"),
    ("process.environ_posture.PROCESS_ROLE", "other"),
    ("process.environ_launch", None), ("process.environ_launch.PORT", KeyError),
    ("container.networks", [NET["name"], "bridge"]), ("container.networks", []),
    ("container.published_ports", ["8080/tcp"]), ("container.published_ports", None),
    ("container.privileged", True), ("container.privileged", None),
    ("egress", None), ("egress.1.1.1.1:443", "connected"),
    ("stop_exit", 137), ("stop_signal", KeyError),
]


@pytest.mark.parametrize("which", ["web", "mindmap-worker"])
@pytest.mark.parametrize("path,value", ROLE_BAD, ids=[f"{p}={v!r}"[:60] for p, v in ROLE_BAD])
def test_any_bad_observation_fails_closed_with_liveness_green(which, path, value):
    s = good_candidate()
    rec = s["roles"][which]
    if path == "egress.1.1.1.1:443":
        rec["egress"]["1.1.1.1:443"] = value
    elif path == "container.args" and value == ["/tmp/guarded_entry.py", "ROLE"]:
        rec["container"]["args"] = ["/tmp/guarded_entry.py", which]
    else:
        _set(rec, path, value)
    verdict, checks = cr.evaluate_scenario(s, WRAP, NET)
    assert verdict == "fail"
    assert checks[which]["live"] is True  # liveness never stands in for the observations


def test_role_swap_between_containers_fails():
    s = good_candidate()
    s["roles"]["web"]["container"]["args"] = ["/opt/rg01/guarded_entry.py", "mindmap-worker"]
    assert cr.evaluate_scenario(s, WRAP, NET)[0] == "fail"


def test_same_process_claimed_by_both_containers_fails():
    s = good_candidate()
    # the web container claims the worker's cgroup binding
    s["roles"]["web"]["process"]["cgroup_names_container"] = "f" * 64
    assert cr.evaluate_scenario(s, WRAP, NET)[0] == "fail"


def test_expected_image_missing_fails_everything():
    assert cr.evaluate_scenario(good_candidate(), None, NET)[0] == "fail"
    assert cr.evaluate_scenario(good_candidate(), CAND, NET)[0] == "fail"


def test_network_not_internal_fails_isolation():
    net = dict(NET, internal=False)
    verdict, checks = cr.evaluate_scenario(good_candidate(), WRAP, net)
    assert verdict == "fail" and not checks["web"]["isolated"]


def test_negatives_have_exactly_the_expected_failed_checks():
    for name in ("web_bypass_auth_unset", "web_bypass_posture_set", "worker_absent"):
        _v, checks = cr.evaluate_scenario(good_report()["scenarios"][name], WRAP, NET)
        assert cr.failed_set(checks) == cr.EXPECTED_FAILS[name], name


REPORT_BAD = [
    ("identity.wrapper_image_id", "sha256:" + "0" * 64),
    ("identity.candidate_image_id", None),
    ("identity.postgres_image_id", KeyError),
    ("identity.app_tree", "0" * 40),
    ("identity.wrapper_dockerfile_sha256", "0" * 64),
    ("identity.rehearsal_script_sha256", "0" * 64),
    ("identity.check_script_sha256", KeyError),
    ("identity.wrapper_files.posture.py.sha256", "0" * 64),
    ("network.internal", False), ("network.driver", "host"), ("network.name", "bridge"),
    ("database.published_ports", ["5432/tcp"]), ("database.data_on_tmpfs", False),
    ("database.database", "studymap"), ("database.image_id", CAND),
    ("database.networks", ["bridge"]), ("database.migrated_by_candidate_image", False),
    ("scenarios.candidate", KeyError),
    ("scenarios.worker_absent", KeyError),
    ("scenarios.web_bypass_auth_unset.roles.web.health_status", 503),
    ("scenarios.web_bypass_posture_set.roles.web.unauthenticated_list_indexed", 200),
    ("scenarios.worker_absent.roles.web.health_status", None),
    ("scenarios.candidate.roles.web.container.image_id", CAND),
    ("jobs_rows_at_end", 1), ("jobs_rows_at_end", None),
    ("containers_left", ["abc"]), ("containers_left", None), ("network_removed", False),
]


@pytest.mark.parametrize("path,value", REPORT_BAD, ids=[f"{p}={v!r}"[:60] for p, v in REPORT_BAD])
def test_bad_report_fails(path, value):
    r = good_report()
    if path.startswith("identity.wrapper_files.posture.py"):
        r["identity"]["wrapper_files"]["posture.py"]["sha256"] = value
    else:
        _set(r, path, value)
    assert cr.evaluate(r, EXPECTED)[0] == "fail"


def test_bypass_that_passes_is_not_accepted():
    r = good_report()
    r["scenarios"]["web_bypass_posture_set"] = good_candidate()
    assert cr.evaluate(r, EXPECTED)[0] == "fail"


def test_report_cannot_vouch_for_itself():
    r = good_report()
    assert cr.evaluate(r, r["identity"] | {"wrapper_image_id": None})[0] == "fail"
    assert cr.evaluate(r, None)[0] == "fail"


EXPECTED_BAD = [
    ("wrapper_image_id", "6b05"), ("candidate_image_id", "c" * 64), ("postgres_image_id", None),
    ("app_commit", "1" * 39), ("rehearsal_script_sha256", KeyError), ("extra", "x"),
    ("wrapper_files", {"guarded_entry.py": {"git_blob": "4" * 40, "sha256": "5" * 64}}),
]


@pytest.mark.parametrize("key,value", EXPECTED_BAD, ids=[k for k, _ in EXPECTED_BAD])
def test_malformed_expected_input_fails(key, value):
    e = copy.deepcopy(EXPECTED)
    _set(e, key, value)
    assert not cr.expected_ok(e)
    assert cr.evaluate(good_report(), e)[0] == "fail"


def test_wrapper_dockerfile_is_test_only_and_pinned_by_id():
    text = cr.WRAPPER_DOCKERFILE
    assert "FROM ${CANDIDATE}" in text and "Not a release artifact" in text
    assert 'ENTRYPOINT ["python", "/opt/rg01/guarded_entry.py"]' in text
    assert "EXPOSE" not in text and "curl" not in text


# ---- M1-PD-007: the two rows must be two containers and two processes


def _dup_row(field: str) -> dict:
    """Both rows stay internally consistent; only the cross-row identity is shared."""
    s = good_candidate()
    web, wk = s["roles"]["web"], s["roles"]["mindmap-worker"]
    if field in ("id", "both"):
        wk["container"]["id"] = web["container"]["id"]
        wk["process"]["cgroup_names_container"] = web["container"]["id"]
    if field in ("pid", "both"):
        wk["container"]["host_pid"] = web["container"]["host_pid"]
        wk["process"]["nspid"] = [web["container"]["host_pid"], 1]
    return s


@pytest.mark.parametrize("field", ["id", "pid", "both"])
def test_duplicate_identity_across_rows_fails_with_fixed_outcome(field):
    s = _dup_row(field)
    verdict, checks = cr.evaluate_scenario(s, WRAP, NET)
    assert verdict == "fail"
    assert cr.failed_set(checks) == {"pair": {"distinct_roles"}}  # each row alone still passes


def test_duplicate_identity_fails_the_whole_report():
    r = good_report()
    r["scenarios"]["candidate"] = _dup_row("both")
    assert cr.evaluate(r, EXPECTED)[0] == "fail"


def test_pair_check_does_not_change_single_role_scenarios():
    _v, checks = cr.evaluate_scenario(good_report()["scenarios"]["worker_absent"], WRAP, NET)
    assert checks["pair"] == {"distinct_roles": True}


# ---- M1-PD-008: worker liveness is recomputed from the two raw heartbeat observations

W1, W2 = "mindmap-worker:abc123def456", "mindmap-worker:0123456789ab"
HEARTBEATS = [
    ("same identity advancing", {W1: 10.0}, {W1: 13.5}, True),
    ("same identity unchanged", {W1: 10.0}, {W1: 10.0}, False),
    ("same identity going back", {W1: 10.0}, {W1: 9.0}, False),
    ("disjoint identities", {W1: 10.0}, {W2: 13.5}, False),
    ("second adds a worker", {W1: 10.0}, {W1: 13.5, W2: 13.0}, False),
    ("first had two workers", {W1: 10.0, W2: 10.0}, {W1: 13.5}, False),
    ("no worker seen", {}, {}, False),
    ("first missing", None, {W1: 13.5}, False),
    ("second missing", {W1: 10.0}, None, False),
    ("timestamp as text", {W1: "10"}, {W1: "13"}, False),
    ("timestamp as bool", {W1: False}, {W1: True}, False),
    ("not a worker identity", {"web:1": 10.0}, {"web:1": 13.5}, False),
]


@pytest.mark.parametrize("label,first,second,want", HEARTBEATS, ids=[h[0] for h in HEARTBEATS])
def test_heartbeat_liveness_fixed_outcomes(label, first, second, want):
    assert cr.heartbeat_advanced(first, second) is want
    s = good_candidate()
    wk = s["roles"]["mindmap-worker"]
    wk["heartbeat_first"], wk["heartbeat_second"] = first, second
    verdict, checks = cr.evaluate_scenario(s, WRAP, NET)
    assert checks["mindmap-worker"]["live"] is want
    assert verdict == ("pass" if want else "fail")


def test_recorded_summary_booleans_are_ignored():
    s = good_candidate()
    wk = s["roles"]["mindmap-worker"]
    wk["heartbeat_second"] = {W2: 99.0}
    wk["new_worker_rows"], wk["heartbeat_advanced"] = 1, True  # old-style summary cannot vouch
    assert cr.evaluate_scenario(s, WRAP, NET)[0] == "fail"
