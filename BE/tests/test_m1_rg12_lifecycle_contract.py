"""Contract for the RG-12/RG-13 lifecycle verdict (scripts/m1_rg12_lifecycle_rehearsal.py).

Pure and offline: invented event logs only, no Docker. Each re-entry passes only when the
ingress is seen closed before anything changes, readiness of the intended image per role is
recomputed from raw observations, admission comes after that and is observed through the
ingress, Compose's start order is visible in Docker's own records, and the completion label
says what happened. A failed restore, a data-only restore and the negative controls must
never be admitted or reported as success.
"""
import copy
import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
_spec = importlib.util.spec_from_file_location("m1_rg12_lifecycle_rehearsal",
                                               SCRIPTS / "m1_rg12_lifecycle_rehearsal.py")
lc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lc)
act = lc.act

WRAP = "sha256:" + "a" * 64
TARGET = "sha256:" + "b" * 64
CAND = "sha256:" + "c" * 64
PG = "sha256:" + "e" * 64
PROJ = "rg12-0000aaaa"
APP = {"name": f"{PROJ}_app", "internal": True, "driver": "bridge"}
EDGE = {"name": f"{PROJ}_edge", "internal": True, "driver": "bridge"}
EXPECTED = {
    "app_commit": "1" * 40, "app_tree": "2" * 40, "candidate_image_id": CAND,
    "wrapper_commit": "3" * 40,
    "wrapper_files": {"guarded_entry.py": {"git_blob": "4" * 40, "sha256": "5" * 64},
                      "posture.py": {"git_blob": "6" * 40, "sha256": "7" * 64}},
    "wrapper_dockerfile_sha256": "8" * 64, "wrapper_image_id": WRAP, "postgres_image_id": PG,
    "rehearsal_script_sha256": "9" * 64, "check_script_sha256": "b" * 64,
    "target_dockerfile_sha256": "c" * 64, "target_image_id": TARGET,
    "compose_sha256": "d" * 64, "proxy_sha256": "e" * 64, "lifecycle_script_sha256": "f" * 64,
}
IMAGES = {"candidate": WRAP, "target": TARGET}


def P(url, code, rc, net=EDGE["name"], runner=0, ran=True):
    """A probe as the harness records it: the runner, the in-container sentinel, the network
    and URL it was bound to, then curl's own result."""
    return {"network": net, "url": url, "runner_exit": runner, "client_ran": ran,
            "http_code": code, "curl_exit": rc}


H_URL, A_URL = lc.INGRESS_URLS["health"], lc.INGRESS_URLS["anon"]
CLOSED = P(H_URL, "000", 6)
QUIET = {"stop_exit": 0, "inventory_exit": 0, "running_app_containers": []}
LAUNCH = {"PORT": "8080", "GUNICORN_THREADS": "4", "GUNICORN_TIMEOUT": "120"}
_n = [0]


def role(name, image, marker, beat="mindmap-worker:abc123def456"):
    _n[0] += 1
    pid = 4000 + _n[0]
    cid = f"{_n[0]:02x}" * 32
    rec = {
        "container": {"id": cid, "name": f"x-{name}", "image_id": image, "path": "python",
                      "args": ["/opt/rg01/guarded_entry.py", name], "networks": [APP["name"]],
                      "published_ports": [], "privileged": False, "host_pid": pid},
        "process": {"read_from": "host /proc/<container State.Pid> after exec",
                    "cmdline": act.planned_exec(name, "/opt/venv/bin/python", LAUNCH),
                    "nspid": [pid, 1], "cgroup_names_container": cid,
                    "environ_posture": {"PROCESS_ROLE": name, "AUTH_PROTECT_APP_APIS": "true",
                                        "HITL_ENABLED": "off"},
                    "environ_launch": dict(LAUNCH)},
        "egress": {"1.1.1.1:443": "ENETUNREACH", "8.8.8.8:53": "ENETUNREACH"},
        "data_marker": marker,
    }
    if name == "web":
        rec.update(health_status=200, unauthenticated_list_indexed=401, ready_status=200,
                   started_at="2026-12-15T09:00:00.123456789Z",
                   first_healthy_at="2026-12-15T09:00:30.5Z")
    else:
        rec.update(started_at="2026-12-15T09:00:31.000000001Z",
                   heartbeat_first={beat: 1765789231.25}, heartbeat_second={beat: 1765789234.5})
    return rec


def probe(phase, open_=False):
    return {"kind": "ingress_probe", "phase": phase,
            "health": P(H_URL, "200", 0) if open_ else P(H_URL, "000", 6),
            "anon": P(A_URL, "401", 0) if open_ else P(A_URL, "000", 6)}


def scenario(name):
    spec = lc.SCENARIOS[name]
    roles = {r: role(r, IMAGES[img], spec["marker"]) for r, img in spec["run"].items()}
    ev = [{"kind": "ingress_close"}, probe("before_action"),
          {"kind": "action_start", "action": spec["action"]},
          {"kind": "action_done", "ok": True, "swapped": spec["action"] != "restore_recover",
           "started": spec["action"] != "data_swap_only", "host_marker": spec["marker"],
           **({"pre_swap": dict(QUIET)} if spec["action"] in lc.SWAPPING else {})},
          {"kind": "observe", "roles": roles, "inventory_exit": 0,
           "running_app_containers": sorted(lc.SERVICE[r] for r in roles)}]
    if spec["admit"]:
        ev += [{"kind": "admit_request"}, {"kind": "ingress_start"}, probe("after_admit", True)]
    else:
        ev += [probe("final")]
    ev.append({"kind": "complete", "label": spec["label"], "success": spec["success"]})
    for i, e in enumerate(ev, 1):
        e["seq"], e["t"] = i, 100.0 + i
    return {"events": ev}


def good_report():
    return {
        "identity": copy.deepcopy(EXPECTED), "project": PROJ,
        "networks": {"app": dict(APP), "edge": dict(EDGE)},
        "edge_direct_backend_probe": P(lc.EDGE_BACKEND_URL, "000", 6),
        "database": {"image_id": PG, "networks": [APP["name"]], "published_ports": [],
                     "data_on_tmpfs": True, "database": lc.DB, "migrated_by_candidate_image": True},
        "scenarios": {n: scenario(n) for n in lc.SCENARIOS},
        "jobs_rows_at_end": 0, "containers_left": [], "networks_left": [],
    }


def run(report):
    return lc.evaluate(report, EXPECTED)


def ev_of(report, name):
    return report["scenarios"][name]["events"]


def kind_index(events, kind):
    return next(i for i, e in enumerate(events) if e["kind"] == kind)


def obs(report, name):
    return ev_of(report, name)[kind_index(ev_of(report, name), "observe")]


# ------------------------------------------------------------------ positive


def test_good_report_passes():
    result, checks = run(good_report())
    assert result == "pass", checks


def test_every_scenario_has_its_checks():
    _, checks = run(good_report())
    assert set(checks["scenarios"]) == set(lc.SCENARIOS)
    for name, c in checks["scenarios"].items():
        assert all(c.values()), (name, c)
        assert ("composed_start_order" in c) == (lc.SCENARIOS[name]["action"] in lc.ACTIVATING)
        assert ("quiescent_before_swap" in c) == (lc.SCENARIOS[name]["action"] in lc.SWAPPING)


def test_restore_recovery_and_data_only_are_never_success():
    assert lc.SCENARIOS["restore_recovery"]["success"] is False
    assert lc.SCENARIOS["data_only_restore"]["success"] is False
    assert lc.SCENARIOS["data_only_restore"]["admit"] is False
    for n in ("neg_missing_worker", "neg_unexpected_web_image"):
        assert lc.SCENARIOS[n]["admit"] is False and lc.SCENARIOS[n]["label"] == "blocked"


# ------------------------------------------------------------------ ordering


ADMITTED = [n for n, s in lc.SCENARIOS.items() if s["admit"]]
CLOSED_ONES = [n for n, s in lc.SCENARIOS.items() if not s["admit"]]
ALL = list(lc.SCENARIOS)


@pytest.mark.parametrize("name", ALL)
def test_missing_close_fails(name):
    r = good_report()
    del ev_of(r, name)[0]
    assert run(r)[0] == "fail"


@pytest.mark.parametrize("name", ALL)
def test_ingress_open_before_action_fails(name):
    r = good_report()
    ev_of(r, name)[1]["health"] = {"http_code": "200", "curl_exit": 0}
    assert run(r)[0] == "fail"


@pytest.mark.parametrize("name", ALL)
def test_anon_probe_answered_before_action_fails(name):
    r = good_report()
    ev_of(r, name)[1]["anon"] = {"http_code": "401", "curl_exit": 0}
    assert run(r)[0] == "fail"


@pytest.mark.parametrize("name", ALL)
def test_closed_probe_needs_a_curl_error(name):
    r = good_report()
    ev_of(r, name)[1]["health"] = {"http_code": "000", "curl_exit": 0}
    assert run(r)[0] == "fail"


@pytest.mark.parametrize("name", ALL)
def test_wrong_action_fails(name):
    r = good_report()
    ev_of(r, name)[2]["action"] = "something_else"
    assert run(r)[0] == "fail"


@pytest.mark.parametrize("name", ALL)
def test_seq_not_increasing_fails(name):
    r = good_report()
    ev = ev_of(r, name)
    ev[3]["seq"] = ev[2]["seq"]
    assert run(r)[0] == "fail"


@pytest.mark.parametrize("name", ALL)
def test_observe_before_action_done_fails(name):
    r = good_report()
    ev = ev_of(r, name)
    i, j = kind_index(ev, "action_done"), kind_index(ev, "observe")
    ev[i], ev[j] = ev[j], ev[i]
    for k, e in enumerate(ev, 1):
        e["seq"] = k
    assert run(r)[0] == "fail"


@pytest.mark.parametrize("name", ALL)
def test_second_completion_fails(name):
    r = good_report()
    ev = ev_of(r, name)
    ev.append(dict(ev[-1], seq=ev[-1]["seq"] + 1))
    assert run(r)[0] == "fail"


@pytest.mark.parametrize("name", ADMITTED)
def test_ingress_started_before_observation_fails(name):
    r = good_report()
    ev = ev_of(r, name)
    st = ev.pop(kind_index(ev, "ingress_start"))
    ev.insert(kind_index(ev, "observe"), st)
    for k, e in enumerate(ev, 1):
        e["seq"] = k
    assert run(r)[0] == "fail"


@pytest.mark.parametrize("name", ADMITTED)
def test_admission_without_request_fails(name):
    r = good_report()
    ev = ev_of(r, name)
    ev.pop(kind_index(ev, "admit_request"))
    assert run(r)[0] == "fail"


@pytest.mark.parametrize("name", ADMITTED)
@pytest.mark.parametrize("field,value", [("health", {"http_code": "502", "curl_exit": 0}),
                                         ("health", dict(CLOSED)),
                                         ("anon", {"http_code": "200", "curl_exit": 0})])
def test_admitted_probe_must_show_service_and_auth(name, field, value):
    r = good_report()
    ev_of(r, name)[-2][field] = value
    assert run(r)[0] == "fail"


@pytest.mark.parametrize("name", ADMITTED)
def test_admitted_without_after_probe_fails(name):
    r = good_report()
    del ev_of(r, name)[-2]
    assert run(r)[0] == "fail"


# ------------------------------------------------------------------ readiness before admission


@pytest.mark.parametrize("name", ADMITTED)
@pytest.mark.parametrize("mutate", [
    "worker_static_heartbeat", "worker_missing", "web_wrong_image", "worker_wrong_image",
    "web_health_502", "web_anon_200", "web_auth_off", "worker_hitl_on", "same_container",
    "web_published_port", "marker_wrong", "marker_missing"])
def test_admitted_without_readiness_fails(name, mutate):
    r = good_report()
    roles = obs(r, name)["roles"]
    web, wk = roles["web"], roles["mindmap-worker"]
    other = CAND if web["container"]["image_id"] != CAND else TARGET
    if mutate == "worker_static_heartbeat":
        wk["heartbeat_second"] = dict(wk["heartbeat_first"])
    elif mutate == "worker_missing":
        del roles["mindmap-worker"]
    elif mutate == "web_wrong_image":
        web["container"]["image_id"] = other
    elif mutate == "worker_wrong_image":
        wk["container"]["image_id"] = other
    elif mutate == "web_health_502":
        web["health_status"] = 502
    elif mutate == "web_anon_200":
        web["unauthenticated_list_indexed"] = 200
    elif mutate == "web_auth_off":
        web["process"]["environ_posture"]["AUTH_PROTECT_APP_APIS"] = "false"
    elif mutate == "worker_hitl_on":
        wk["process"]["environ_posture"]["HITL_ENABLED"] = "1"
    elif mutate == "same_container":
        wk["container"]["id"] = web["container"]["id"]
        wk["process"]["cgroup_names_container"] = web["container"]["id"]
    elif mutate == "web_published_port":
        web["container"]["published_ports"] = ["8080/tcp"]
    elif mutate == "marker_wrong":
        web["data_marker"] = "m1-marker-Z"
    elif mutate == "marker_missing":
        wk["data_marker"] = None
    assert run(r)[0] == "fail"


@pytest.mark.parametrize("name,img", [("activation", TARGET), ("code_rollback", WRAP),
                                      ("restore_activation", WRAP), ("restore_recovery", WRAP)])
def test_both_roles_on_the_other_image_fail(name, img):
    r = good_report()
    for rec in obs(r, name)["roles"].values():
        rec["container"]["image_id"] = img
    assert run(r)[0] == "fail"


@pytest.mark.parametrize("name,marker", [("restore_activation", "m1-marker-A"),
                                         ("restore_recovery", "m1-marker-C"),
                                         ("code_rollback", "m1-marker-B")])
def test_restored_state_must_match_this_reentry(name, marker):
    r = good_report()
    for rec in obs(r, name)["roles"].values():
        rec["data_marker"] = marker
    assert run(r)[0] == "fail"


# ------------------------------------------------------------------ composed order (RG-13)


@pytest.mark.parametrize("name", [n for n, s in lc.SCENARIOS.items() if s["action"] in lc.ACTIVATING])
@pytest.mark.parametrize("mutate", ["worker_before_healthy", "healthy_before_web_start",
                                    "no_first_healthy", "bad_time", "no_worker_start"])
def test_composed_start_order(name, mutate):
    r = good_report()
    roles = obs(r, name)["roles"]
    web, wk = roles["web"], roles["mindmap-worker"]
    if mutate == "worker_before_healthy":
        wk["started_at"] = "2026-12-15T09:00:20Z"
    elif mutate == "healthy_before_web_start":
        web["first_healthy_at"] = "2026-12-15T08:59:59Z"
    elif mutate == "no_first_healthy":
        web["first_healthy_at"] = None
    elif mutate == "bad_time":
        web["first_healthy_at"] = "2026-12-15 09:00:30"
    elif mutate == "no_worker_start":
        del wk["started_at"]
    assert run(r)[0] == "fail"


def test_time_parse_handles_nanoseconds():
    assert lc._ts("2026-12-15T09:00:00.123456789Z") == pytest.approx(lc._ts("2026-12-15T09:00:00.123456Z"))
    assert lc._ts("2026-12-15T09:00:00Z") < lc._ts("2026-12-15T09:00:00.000001Z")
    for bad in (None, 5, "2026-12-15T09:00:00", "2026-12-15T09:00:00.x1Z", "yesterday"):
        assert lc._ts(bad) is None


# ------------------------------------------------------------------ never admitted, labels


@pytest.mark.parametrize("name", CLOSED_ONES)
def test_closed_scenario_admitted_fails(name):
    r = good_report()
    ev = ev_of(r, name)
    ev[-2:-1] = [{"kind": "admit_request"}, {"kind": "ingress_start"}, probe("after_admit", True)]
    for k, e in enumerate(ev, 1):
        e["seq"] = k
    assert run(r)[0] == "fail"


@pytest.mark.parametrize("name", CLOSED_ONES)
def test_closed_scenario_final_probe_open_fails(name):
    r = good_report()
    ev_of(r, name)[-2]["health"] = {"http_code": "200", "curl_exit": 0}
    assert run(r)[0] == "fail"


@pytest.mark.parametrize("name", CLOSED_ONES)
def test_closed_scenario_without_final_probe_fails(name):
    r = good_report()
    del ev_of(r, name)[-2]
    assert run(r)[0] == "fail"


@pytest.mark.parametrize("name", ALL)
@pytest.mark.parametrize("label", ["activated", "rolled_back", "restored_active", "blocked",
                                   "data_only_not_activated", "restore_failed_previous_data_restored",
                                   "admitted"])
def test_label_must_match(name, label):
    r = good_report()
    if label == lc.SCENARIOS[name]["label"]:
        pytest.skip("the right label")
    ev_of(r, name)[-1]["label"] = label
    assert run(r)[0] == "fail"


@pytest.mark.parametrize("name", ALL)
@pytest.mark.parametrize("value", [True, False, 1, 0, None, "true"])
def test_success_flag_must_be_the_exact_bool(name, value):
    r = good_report()
    if value is lc.SCENARIOS[name]["success"]:
        pytest.skip("the right flag")
    ev_of(r, name)[-1]["success"] = value
    assert run(r)[0] == "fail"


def test_missing_worker_with_a_worker_present_fails():
    r = good_report()
    obs(r, "neg_missing_worker")["roles"]["mindmap-worker"] = role("mindmap-worker", TARGET, None)
    assert run(r)[0] == "fail"  # it would be ready, so it is no longer blocked for the reason


def test_unexpected_web_image_matching_intended_fails():
    r = good_report()
    obs(r, "neg_unexpected_web_image")["roles"]["web"]["container"]["image_id"] = TARGET
    assert run(r)[0] == "fail"


def test_unexpected_web_image_blocked_for_another_reason_fails():
    r = good_report()
    o = obs(r, "neg_unexpected_web_image")["roles"]
    o["mindmap-worker"]["heartbeat_second"] = dict(o["mindmap-worker"]["heartbeat_first"])
    assert run(r)[0] == "fail"


@pytest.mark.parametrize("mutate", ["running", "marker", "roles", "no_action_done"])
def test_data_only_must_leave_nothing_running(mutate):
    r = good_report()
    ev = ev_of(r, "data_only_restore")
    o = ev[kind_index(ev, "observe")]
    if mutate == "running":
        o["running_app_containers"] = ["backend"]
    elif mutate == "marker":
        ev[kind_index(ev, "action_done")]["host_marker"] = "m1-marker-B"
    elif mutate == "roles":
        o["roles"] = {"web": role("web", TARGET, "m1-marker-C")}
    elif mutate == "no_action_done":
        ev.pop(kind_index(ev, "action_done"))
    assert run(r)[0] == "fail"


@pytest.mark.parametrize("name", ALL)
def test_missing_scenario_fails(name):
    r = good_report()
    del r["scenarios"][name]
    assert run(r)[0] == "fail"


def test_scenarios_out_of_order_fail():
    r = good_report()
    items = list(r["scenarios"].items())
    items[2], items[3] = items[3], items[2]
    r["scenarios"] = dict(items)
    assert run(r)[0] == "fail"


@pytest.mark.parametrize("name,field,value", [
    ("restore_activation", "swapped", False), ("restore_activation", "started", False),
    ("restore_activation", "host_marker", "m1-marker-A"), ("restore_activation", "ok", False),
    ("restore_recovery", "swapped", True), ("restore_recovery", "started", False),
    ("restore_recovery", "host_marker", "m1-marker-C"), ("restore_recovery", "ok", None),
    ("data_only_restore", "swapped", False), ("data_only_restore", "started", True),
    ("activation", "ok", False), ("code_rollback", "ok", "true"),
    ("neg_missing_worker", "ok", KeyError), ("neg_unexpected_web_image", "ok", 0)])
def test_action_outcome_must_say_what_happened(name, field, value):
    r = good_report()
    d = ev_of(r, name)[kind_index(ev_of(r, name), "action_done")]
    if value is KeyError:
        d.pop(field)
    else:
        d[field] = value
    assert run(r)[0] == "fail"


# ------------------------------------------------------------------ report level


REPORT_BAD = [
    ("identity.target_image_id", "sha256:" + "0" * 64), ("identity.compose_sha256", "0" * 64),
    ("identity.proxy_sha256", None), ("identity.lifecycle_script_sha256", KeyError),
    ("identity.wrapper_image_id", TARGET), ("project", "rg01-0000aaaa"),
    ("networks.app.internal", False), ("networks.edge.internal", False),
    ("networks.edge.name", "rg12-other_edge"), ("networks.app.driver", "host"),
    ("edge_direct_backend_probe", {"http_code": "200", "curl_exit": 0}),
    ("edge_direct_backend_probe", KeyError), ("database.data_on_tmpfs", False),
    ("database.published_ports", ["5432/tcp"]), ("database.image_id", CAND),
    ("database.networks", [EDGE["name"]]), ("database.migrated_by_candidate_image", False),
    ("jobs_rows_at_end", 1), ("containers_left", ["x"]), ("networks_left", ["y"]),
    ("networks_left", KeyError), ("scenarios", KeyError),
]


def _set(d, path, value):
    keys = path.split(".")
    for k in keys[:-1]:
        d = d[k]
    if value is KeyError:
        d.pop(keys[-1], None)
    else:
        d[keys[-1]] = value


@pytest.mark.parametrize("path,value", REPORT_BAD, ids=[f"{p}={v!r}"[:50] for p, v in REPORT_BAD])
def test_report_level_mutation_fails(path, value):
    r = good_report()
    _set(r, path, value)
    assert run(r)[0] == "fail"


@pytest.mark.parametrize("mutate", ["target_same_as_wrapper", "missing_key", "extra_key", "bad_hex"])
def test_malformed_expected_fails(mutate):
    exp = copy.deepcopy(EXPECTED)
    if mutate == "target_same_as_wrapper":
        exp["target_image_id"] = exp["wrapper_image_id"]
    elif mutate == "missing_key":
        del exp["proxy_sha256"]
    elif mutate == "extra_key":
        exp["note"] = "x"
    elif mutate == "bad_hex":
        exp["compose_sha256"] = "z" * 64
    r = good_report()
    r["identity"] = copy.deepcopy(exp)
    assert lc.evaluate(r, exp)[0] == "fail"


def test_compose_text_is_stable_and_keeps_production_order():
    doc = lc.compose_doc()
    assert lc.compose_text() == lc.compose_text()
    s = doc["services"]
    assert s["mindmap-worker"]["depends_on"] == {"backend": {"condition": "service_healthy"}}
    assert "mindmap-worker" not in s["backend"].get("depends_on", {})  # no worker in web liveness
    assert all("ports" not in v for v in s.values())
    assert doc["networks"] == {"app": {"internal": True}, "edge": {"internal": True}}
    assert s["ingress"]["profiles"] == ["ingress"] and "edge" in s["ingress"]["networks"]
    assert all("edge" not in v["networks"] for k, v in s.items() if k != "ingress")
    assert s["backend"]["environment"]["AUTH_PROTECT_APP_APIS"] == "true"
    assert s["backend"]["environment"]["PROCESS_ROLE"] == "web"
    assert s["mindmap-worker"]["environment"]["PROCESS_ROLE"] == "mindmap-worker"


# ------------------------------------------------------------------ M1-PD-009 / M1-PD-010


SWAPPERS = [n for n, s in lc.SCENARIOS.items() if s["action"] in lc.SWAPPING]


@pytest.mark.parametrize("name", SWAPPERS)
@pytest.mark.parametrize("mutate", [
    lambda pre: pre.update(stop_exit=1),            # Personal Dot's control: failed stop
    lambda pre: pre.update(inventory_exit=1, running_app_containers=None),
    lambda pre: pre.update(running_app_containers=None),
    lambda pre: pre.update(running_app_containers=["mindmap-worker"]),
    lambda pre: pre.pop("stop_exit"),
    lambda pre: pre.clear(),
])
def test_swap_needs_confirmed_quiescent_roles(name, mutate):
    r = good_report()
    d = ev_of(r, name)[kind_index(ev_of(r, name), "action_done")]
    mutate(d["pre_swap"])
    result, checks = run(r)
    assert result == "fail" and checks["scenarios"][name]["quiescent_before_swap"] is False


@pytest.mark.parametrize("name", SWAPPERS)
def test_swap_without_pre_swap_evidence_fails(name):
    r = good_report()
    ev_of(r, name)[kind_index(ev_of(r, name), "action_done")].pop("pre_swap")
    assert run(r)[0] == "fail"


def test_data_only_with_failed_inventory_fails():
    r = good_report()
    obs(r, "data_only_restore")["inventory_exit"] = 1
    assert run(r)[0] == "fail"


BAD_NO_PATH = [
    dict(runner=125, ran=False, rc=None, code="000"),   # Personal Dot's control: runner error
    dict(runner=125, ran=True, rc=6, code="000"),
    dict(runner=0, ran=False, rc=6, code="000"),
    dict(runner=0, ran=True, rc=28, code="000"),        # a timeout is not a proven no-path
    dict(runner=0, ran=True, rc=6, code=None),
    dict(runner=0, ran=True, rc=6, code="000", net="rg12-0000aaaa_app"),
]


def _bad(url, b):
    return P(url, b["code"], b["rc"], net=b.get("net", EDGE["name"]), runner=b["runner"],
             ran=b["ran"])


@pytest.mark.parametrize("b", BAD_NO_PATH)
def test_direct_edge_probe_must_be_an_executed_no_path(b):
    r = good_report()
    r["edge_direct_backend_probe"] = _bad(lc.EDGE_BACKEND_URL, b)
    result, checks = run(r)
    assert result == "fail" and checks["report"]["edge_cannot_reach_backend"] is False


def test_direct_edge_probe_bound_to_its_url():
    r = good_report()
    r["edge_direct_backend_probe"] = P(H_URL, "000", 6)
    assert run(r)[0] == "fail"


@pytest.mark.parametrize("name", ALL)
@pytest.mark.parametrize("b", BAD_NO_PATH)
@pytest.mark.parametrize("field,url", [("health", H_URL), ("anon", A_URL)])
def test_first_closed_probe_must_be_an_executed_no_path(name, b, field, url):
    r = good_report()
    ev_of(r, name)[1][field] = _bad(url, b)
    assert run(r)[0] == "fail"


@pytest.mark.parametrize("name", CLOSED_ONES)
@pytest.mark.parametrize("b", BAD_NO_PATH)
def test_final_closed_probe_must_be_an_executed_no_path(name, b):
    r = good_report()
    ev_of(r, name)[-2]["health"] = _bad(H_URL, b)
    assert run(r)[0] == "fail"


@pytest.mark.parametrize("name", ADMITTED)
@pytest.mark.parametrize("mutate", [
    lambda p: p.update(runner_exit=125), lambda p: p.update(client_ran=False),
    lambda p: p.update(network="rg12-0000aaaa_app"), lambda p: p.update(url=A_URL)])
def test_admitted_probe_must_be_executed_on_edge(name, mutate):
    r = good_report()
    evs = ev_of(r, name)
    mutate([e for e in evs if e.get("phase") == "after_admit"][0]["health"])
    assert run(r)[0] == "fail"
