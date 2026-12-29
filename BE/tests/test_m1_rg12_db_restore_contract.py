"""Contract for the RG-12 restored-database verdict (scripts/m1_rg12_db_restore_rehearsal.py).

Pure and offline, no Docker: the recorded run (docs/release/m1/evidence/
rg12-db-restore-f82f3c6c.json) passes, and each mutation below must fail. A re-entry may be
admitted only when both roles are bound to the freshly restored target (environment and every
PostgreSQL session, by oid), the worker heartbeat advances there, and a normal authenticated
read through the app shows A and not B. Only the admitted restore writes a ledger line; a failed
restore, a data-only restore and the four non-admission controls never do.
"""
import copy
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "BE" / "scripts"
EVIDENCE = ROOT / "docs" / "release" / "m1" / "evidence"
sys.path.insert(0, str(SCRIPTS))
_spec = importlib.util.spec_from_file_location("m1_rg12_db_restore_rehearsal",
                                               SCRIPTS / "m1_rg12_db_restore_rehearsal.py")
db = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(db)

REPORT = json.loads((EVIDENCE / "rg12-db-restore-f82f3c6c.json").read_text())
EXPECTED = json.loads((EVIDENCE / "rg12-db-restore-f82f3c6c-expected.json").read_text())
ADMITTED = [n for n, s in db.SCENARIOS.items() if s["admit"]]
CLOSED_ONES = [n for n, s in db.SCENARIOS.items() if not s["admit"]]
STARTED = [n for n, s in db.SCENARIOS.items() if s["bind"] is not None]


def fresh():
    return copy.deepcopy(REPORT)


def ev(report, name, kind):
    hits = [e for e in report["scenarios"][name]["events"] if e["kind"] == kind]
    assert len(hits) == 1, (name, kind)
    return hits[0]


def verdict(report, expected=EXPECTED):
    return db.evaluate(report, expected)


def failed(report, expected=EXPECTED):
    result, checks = verdict(report, expected)
    bad = {k for k, v in checks["report"].items() if not v}
    return result, bad


# ------------------------------------------------------------------ the recorded run


def test_recorded_run_passes():
    result, checks = verdict(fresh())
    assert result == "pass", {k: v for k, v in checks["report"].items() if not v}


def test_recorded_run_says_what_it_is():
    assert "LOCALLY ADJUSTED CANDIDATE BUILD" in REPORT["label"]
    for item in ("release artifact", "RTO/RPO", "production data", "rollback compatibility"):
        assert item in REPORT["not_claimed"]


def test_recorded_run_keeps_no_token():
    text = json.dumps(REPORT)
    assert "Bearer" not in text and "token" not in REPORT["seed"]


def test_only_the_admitted_restore_is_a_success():
    for name, spec in db.SCENARIOS.items():
        end = REPORT["scenarios"][name]["events"][-1]
        assert end["success"] is (name == "restore_db_activation")
        assert end["ledger_written"] is (name == "restore_db_activation")
    assert [x["scenario"] for x in REPORT["ledger"]] == ["restore_db_activation"]


# ------------------------------------------------------------------ ledger


@pytest.mark.parametrize("mutate", [
    lambda r: r["ledger"].append({**r["ledger"][0], "scenario": "restore_db_recovery"}),
    lambda r: r["ledger"].clear(),
    lambda r: r["ledger"][0]["target"].update(oid=r["ledger"][0]["target"]["oid"] + 1),
    lambda r: r["ledger"][0].update(dump_sha256="0" * 64),
    lambda r: r["ledger"][0].update(label="activated"),
    lambda r: r.pop("ledger"),
])
def test_ledger_holds_only_the_admitted_restore(mutate):
    r = fresh()
    mutate(r)
    assert failed(r)[1] >= {"success_ledger_only_for_admitted_restore"}


@pytest.mark.parametrize("name", CLOSED_ONES + ["restore_db_recovery"])
def test_no_ledger_line_for_anything_but_success(name):
    r = fresh()
    r["scenarios"][name]["events"][-1]["ledger_written"] = True
    assert f"scenario_{name}" in failed(r)[1]


@pytest.mark.parametrize("name", CLOSED_ONES + ["restore_db_recovery"])
def test_never_success_outside_the_admitted_restore(name):
    r = fresh()
    r["scenarios"][name]["events"][-1]["success"] = True
    assert f"scenario_{name}" in failed(r)[1]


@pytest.mark.parametrize("name,label", [
    ("restore_db_recovery", "restored_db_active"),
    ("data_only_db_restore", "restored_db_active"),
    ("neg_wrong_target", "restored_db_active"),
    ("restore_db_activation", "restore_failed_previous_db_restored"),
])
def test_label_must_say_what_happened(name, label):
    r = fresh()
    r["scenarios"][name]["events"][-1]["label"] = label
    assert f"scenario_{name}" in failed(r)[1]


# ------------------------------------------------------------------ admission


@pytest.mark.parametrize("name", CLOSED_ONES)
def test_closed_reentries_are_never_admitted(name):
    r = fresh()
    evs = r["scenarios"][name]["events"]
    evs.insert(-2, {"seq": 0, "kind": "admit_request"})
    for i, e in enumerate(evs):
        e["seq"] = i + 1
    assert f"scenario_{name}" in failed(r)[1]


@pytest.mark.parametrize("name", CLOSED_ONES)
def test_closed_reentry_final_probe_must_be_closed(name):
    r = fresh()
    final = [e for e in r["scenarios"][name]["events"] if e.get("phase") == "final"][0]
    final["health"] = {"http_code": "200", "curl_exit": 0}
    assert f"scenario_{name}" in failed(r)[1]


@pytest.mark.parametrize("name", ADMITTED)
def test_admission_comes_after_observation(name):
    r = fresh()
    evs = r["scenarios"][name]["events"]
    i = next(i for i, e in enumerate(evs) if e["kind"] == "observe")
    j = next(i for i, e in enumerate(evs) if e["kind"] == "admit_request")
    evs[i], evs[j] = evs[j], evs[i]
    for k, e in enumerate(evs):
        e["seq"] = k + 1
    assert f"scenario_{name}" in failed(r)[1]


@pytest.mark.parametrize("name", list(db.SCENARIOS))
def test_ingress_closed_before_anything_changes(name):
    r = fresh()
    r["scenarios"][name]["events"][1]["health"] = {"http_code": "200", "curl_exit": 0}
    assert f"scenario_{name}" in failed(r)[1]


@pytest.mark.parametrize("name", list(db.SCENARIOS))
def test_roles_stopped_before_restore(name):
    r = fresh()
    ev(r, name, "roles_stopped")["running_app_containers"] = ["backend"]
    assert f"scenario_{name}" in failed(r)[1]


# ------------------------------------------------------------------ binding to the target


def _set_db(rec, dbname):
    for k in rec["db_env"]:
        rec["db_env"][k] = f"postgresql://postgres@db:5432/{dbname}"


@pytest.mark.parametrize("name", ADMITTED)
@pytest.mark.parametrize("role", ["web", "mindmap-worker"])
@pytest.mark.parametrize("var", ["DATABASE_URL", "JOBS_DATABASE_URL"])
def test_role_environment_must_name_the_bound_target(name, role, var):
    r = fresh()
    rec = ev(r, name, "observe")["roles"][role]
    rec["db_env"][var] = "postgresql://postgres@db:5432/m1_rg12db_source_test"
    assert f"scenario_{name}" in failed(r)[1]


@pytest.mark.parametrize("name", ADMITTED)
@pytest.mark.parametrize("url", ["postgresql://postgres@elsewhere:5432/{t}",
                                 "postgresql://postgres@db:6543/{t}", "sqlite:///{t}", None])
def test_role_environment_host_and_scheme_are_checked(name, url):
    r = fresh()
    obs = ev(r, name, "observe")
    t = db.bound_target(name, r["scenarios"])["name"]
    obs["roles"]["web"]["db_env"]["DATABASE_URL"] = url.format(t=t) if url else None
    assert f"scenario_{name}" in failed(r)[1]


@pytest.mark.parametrize("name", ADMITTED)
@pytest.mark.parametrize("role", ["web", "mindmap-worker"])
def test_every_session_of_a_role_is_on_the_target_oid(name, role):
    r = fresh()
    obs = ev(r, name, "observe")
    ip = obs["roles"][role]["endpoint"]["ip"]
    s = next(x for x in obs["sessions"] if x["client_addr"] == ip)
    obs["sessions"].append({**s, "datid": s["datid"] + 1})
    assert f"scenario_{name}" in failed(r)[1]


@pytest.mark.parametrize("name", ADMITTED)
@pytest.mark.parametrize("role", ["web", "mindmap-worker"])
def test_a_role_with_no_session_is_not_bound(name, role):
    r = fresh()
    obs = ev(r, name, "observe")
    ip = obs["roles"][role]["endpoint"]["ip"]
    obs["sessions"] = [x for x in obs["sessions"] if x["client_addr"] != ip]
    assert f"scenario_{name}" in failed(r)[1]


@pytest.mark.parametrize("name", ADMITTED)
def test_name_alone_does_not_bind_a_session(name):
    r = fresh()
    obs = ev(r, name, "observe")
    for s in obs["sessions"]:
        s["datid"] += 1000
    assert f"scenario_{name}" in failed(r)[1]


def test_recovery_must_return_to_the_previous_target_not_the_failed_one():
    r = fresh()
    failed_target = ev(r, "restore_db_recovery", "db_restore")["target"]
    obs = ev(r, "restore_db_recovery", "observe")
    for role in obs["roles"].values():
        _set_db(role, failed_target["name"])
    for s in obs["sessions"]:
        s.update(datid=failed_target["oid"], datname=failed_target["name"])
    assert "scenario_restore_db_recovery" in failed(r)[1]


def test_recovery_restore_must_have_failed():
    r = fresh()
    ev(r, "restore_db_recovery", "db_restore").update(restore_exit=0)
    assert "scenario_restore_db_recovery" in failed(r)[1]


@pytest.mark.parametrize("field,value", [("public_tables", 3), ("content", {"a": 0, "b": 0})])
def test_failed_restore_must_leave_the_target_empty(field, value):
    r = fresh()
    ev(r, "restore_db_recovery", "db_restore")[field] = value
    assert "scenario_restore_db_recovery" in failed(r)[1]


def test_worker_heartbeat_must_advance():
    r = fresh()
    rec = ev(r, "restore_db_activation", "observe")["roles"]["mindmap-worker"]
    rec["heartbeat_second"] = dict(rec["heartbeat_first"])
    assert "scenario_restore_db_activation" in failed(r)[1]


# ------------------------------------------------------------------ the application read


@pytest.mark.parametrize("name", ADMITTED)
@pytest.mark.parametrize("mutate", [
    lambda rd, a: rd.update(document_ids=[i for i in rd["document_ids"] if i != db.DOC_A]),
    lambda rd, a: rd.update(document_ids=rd["document_ids"] + [db.DOC_B]),
    lambda rd, a: rd.update(http_code=500),
    lambda rd, a: rd.update(curl_exit=28),
    lambda rd, a: rd.update(document_ids=None),
    lambda rd, a: a.update(http_code=200),
])
def test_admission_needs_the_authenticated_read(name, mutate):
    r = fresh()
    obs = ev(r, name, "observe")
    mutate(obs["read"], obs["anon_read"])
    assert f"scenario_{name}" in failed(r)[1]


@pytest.mark.parametrize("name", ADMITTED)
def test_web_must_still_deny_anonymous_index_listing(name):
    r = fresh()
    ev(r, name, "observe")["roles"]["web"]["unauthenticated_list_indexed"] = 200
    assert f"scenario_{name}" in failed(r)[1]


# ------------------------------------------------------------------ non-admission controls


@pytest.mark.parametrize("name,mutate", [
    # each control fixed so that it would pass readiness is no longer "blocked for its reason"
    ("neg_missing_a", lambda o, r: o["read"]["document_ids"].append(db.DOC_A)),
    ("neg_unexpected_b", lambda o, r: o["read"].update(
        document_ids=[i for i in o["read"]["document_ids"] if i != db.DOC_B])),
    ("neg_failed_read", lambda o, r: o["read"].update(http_code=200, document_ids=[db.DOC_A])),
    # or blocked for another reason as well
    ("neg_missing_a", lambda o, r: o["anon_read"].update(http_code=200)),
    ("neg_unexpected_b", lambda o, r: o["roles"]["web"].update(health_status=503)),
    ("neg_failed_read", lambda o, r: o["sessions"].clear()),
])
def test_controls_are_blocked_for_their_own_reason_only(name, mutate):
    r = fresh()
    mutate(ev(r, name, "observe"), r)
    assert f"scenario_{name}" in failed(r)[1]


def test_wrong_target_control_needs_a_real_decoy():
    r = fresh()
    rest = ev(r, "neg_wrong_target", "db_restore")
    rest["decoy"] = dict(rest["target"])
    assert "scenario_neg_wrong_target" in failed(r)[1]


def test_wrong_target_control_with_roles_on_the_target_is_not_blocked_as_expected():
    r = fresh()
    t = ev(r, "neg_wrong_target", "db_restore")["target"]
    obs = ev(r, "neg_wrong_target", "observe")
    for role in obs["roles"].values():
        _set_db(role, t["name"])
    for s in obs["sessions"]:
        s.update(datid=t["oid"], datname=t["name"])
    assert "scenario_neg_wrong_target" in failed(r)[1]


def test_failed_read_control_must_have_broken_the_read():
    r = fresh()
    ev(r, "neg_failed_read", "db_restore")["read_broken"] = False
    assert "scenario_neg_failed_read" in failed(r)[1]


@pytest.mark.parametrize("name,dump", [("neg_missing_a", "snapshot"),
                                       ("neg_unexpected_b", "snapshot"),
                                       ("restore_db_activation", "after_b"),
                                       ("restore_db_activation", "pre_a")])
def test_each_reentry_restores_its_own_archive(name, dump):
    r = fresh()
    rest = ev(r, name, "db_restore")
    rest["dump"] = dump
    rest["dump_sha256"] = r["capture"][dump]["sha256"]
    assert f"scenario_{name}" in failed(r)[1]


# ------------------------------------------------------------------ data-only


@pytest.mark.parametrize("mutate", [
    lambda r: ev(r, "data_only_db_restore", "observe").update(
        running_app_containers=["backend"]),
    lambda r: ev(r, "data_only_db_restore", "observe").update(
        roles=copy.deepcopy(ev(r, "restore_db_activation", "observe")["roles"])),
    lambda r: ev(r, "data_only_db_restore", "action_done").update(started=True),
    lambda r: ev(r, "data_only_db_restore", "db_restore").update(content={"a": 1, "b": 1}),
])
def test_data_only_restore_starts_nothing(mutate):
    r = fresh()
    mutate(r)
    assert "scenario_data_only_db_restore" in failed(r)[1]


# ------------------------------------------------------------------ restore records and capture


@pytest.mark.parametrize("name", list(db.SCENARIOS))
@pytest.mark.parametrize("mutate", [
    lambda x: x.update(dump_sha256="0" * 64),
    lambda x: x.update(fresh_target=False),
    lambda x: x["target"].update(name="m1_rg12db_source_test"),
    lambda x: x["target"].update(oid=0),
    lambda x: x.pop("target"),
])
def test_restore_record_must_match_the_capture(name, mutate):
    r = fresh()
    mutate(ev(r, name, "db_restore"))
    assert f"scenario_{name}" in failed(r)[1]


@pytest.mark.parametrize("name", ["restore_db_activation", "neg_missing_a", "neg_unexpected_b",
                                  "data_only_db_restore"])
def test_restored_content_must_match_its_archive(name):
    r = fresh()
    c = ev(r, name, "db_restore")["content"]
    c["b"] = 1 - c["b"]
    assert f"scenario_{name}" in failed(r)[1]


def test_targets_are_never_reused():
    r = fresh()
    a = ev(r, "restore_db_activation", "db_restore")["target"]
    ev(r, "neg_missing_a", "db_restore")["target"] = dict(a)
    assert "targets_fresh_and_distinct" in failed(r)[1]


@pytest.mark.parametrize("path,value", [
    (("snapshot", "b_at_snapshot"), 1),
    (("snapshot", "a_at_snapshot"), 0),
    (("snapshot", "b_committed_after_snapshot"), False),
    (("snapshot", "snapshot_id"), None),
    (("snapshot", "dump_exit"), 1),
    (("after_b", "snapshot_id"), "00000003-00000037-1"),
    (("pre_a", "a_at_dump"), 1),
    (("corrupt", "bytes"), 10 ** 9),
    (("corrupt", "derived_from"), "after_b"),
    (("source_at_end",), {"a": 1, "b": 0}),
])
def test_capture_cutoff_is_checked(path, value):
    r = fresh()
    node = r["capture"]
    for k in path[:-1]:
        node = node[k]
    node[path[-1]] = value
    assert any(k.startswith("capture_") for k in failed(r)[1])


def test_archives_must_differ():
    r = fresh()
    r["capture"]["after_b"]["sha256"] = r["capture"]["snapshot"]["sha256"]
    assert "capture_archives_distinct" in failed(r)[1]


@pytest.mark.parametrize("mutate", [
    lambda s: s.update(token="x"),
    lambda s: s.update(documents=[db.DOC_A]),
    lambda s: s.update(by_candidate_image=False),
    lambda s: s.update(token_minted=False),
    lambda s: s.update(user_id="u1"),
])
def test_seed_goes_through_app_code_and_keeps_no_token(mutate):
    r = fresh()
    mutate(r["seed"])
    assert "capture_seeded_by_app_code" in failed(r)[1]


# ------------------------------------------------------------------ report level


@pytest.mark.parametrize("key,value,check", [
    ("containers_left", ["abc"], "cleaned_up"),
    ("networks_left", ["abc"], "cleaned_up"),
    ("edge_direct_backend_probe", {"http_code": "200", "curl_exit": 0}, "edge_cannot_reach_backend"),
    ("project", "rg12-0000", "networks_internal"),
])
def test_report_level_mutation_fails(key, value, check):
    r = fresh()
    r[key] = value
    assert check in failed(r)[1]


@pytest.mark.parametrize("field,value", [("data_on_tmpfs", False), ("published_ports", ["5432/tcp"]),
                                         ("source_migrated_by_candidate", False),
                                         ("source_database", "postgres")])
def test_database_must_be_disposable(field, value):
    r = fresh()
    r["database"][field] = value
    assert "database_disposable" in failed(r)[1]


def test_scenarios_out_of_order_fail():
    r = fresh()
    items = list(r["scenarios"].items())
    r["scenarios"] = dict([items[1], items[0], *items[2:]])
    assert "scenario_order" in failed(r)[1]


@pytest.mark.parametrize("mutate", [
    lambda e: e.pop("seed_sha256"),
    lambda e: e.update(db_restore_script_sha256="x"),
    lambda e: e.update(extra="1"),
    lambda e: e.update(wrapper_image_id="sha256:" + "0" * 64),
])
def test_identity_must_match_a_well_formed_expected_file(mutate):
    exp = copy.deepcopy(EXPECTED)
    mutate(exp)
    result, bad = failed(fresh(), exp)
    assert result == "fail" and "identity_matches_expected" in bad


def test_compose_binds_both_roles_to_one_interpolated_target_and_keeps_order():
    doc = db.compose_doc()
    for svc in ("backend", "mindmap-worker"):
        env = doc["services"][svc]["environment"]
        assert env["DATABASE_URL"] == env["JOBS_DATABASE_URL"] == db.APP_DB_URL
        assert "ports" not in doc["services"][svc]
    assert doc["services"]["mindmap-worker"]["depends_on"] == {
        "backend": {"condition": "service_healthy"}}
    assert all(n["internal"] is True for n in doc["networks"].values())
    assert db.compose_text() == db.compose_text()
    assert db._sha(db.compose_text()) == EXPECTED["compose_sha256"]


# ------------------------------------------------------------------ M1-PD-009 / M1-PD-010


@pytest.mark.parametrize("name", list(db.SCENARIOS))
@pytest.mark.parametrize("mutate", [
    lambda e: e.update(stop_exit=1),
    lambda e: e.update(inventory_exit=1, running_app_containers=None),
    lambda e: e.update(running_app_containers=None),
    lambda e: e.update(running_app_containers=["backend"]),
    lambda e: e.pop("stop_exit"),
])
def test_restore_needs_confirmed_quiescent_roles(name, mutate):
    r = fresh()
    mutate(ev(r, name, "roles_stopped"))
    result, checks = verdict(r)
    assert checks["scenarios"][name]["roles_stopped_before_restore"] is False


def test_data_only_with_failed_inventory_fails():
    r = fresh()
    ev(r, "data_only_db_restore", "observe")["inventory_exit"] = 1
    assert "scenario_data_only_db_restore" in failed(r)[1]


BAD_NO_PATH = [
    {"runner_exit": 125, "client_ran": False, "curl_exit": None, "http_code": None},
    {"runner_exit": 125},
    {"client_ran": False},
    {"curl_exit": 28},
    {"http_code": None},
    {"network": "rg12db-00000000_app"},
]


@pytest.mark.parametrize("change", BAD_NO_PATH)
def test_direct_edge_probe_must_be_an_executed_no_path(change):
    r = fresh()
    r["edge_direct_backend_probe"].update(change)
    assert "edge_cannot_reach_backend" in failed(r)[1]


@pytest.mark.parametrize("name", list(db.SCENARIOS))
@pytest.mark.parametrize("change", BAD_NO_PATH + [{"url": "http://ingress:8080/other"}])
def test_first_closed_probe_must_be_an_executed_no_path(name, change):
    r = fresh()
    r["scenarios"][name]["events"][1]["anon"].update(change)
    assert f"scenario_{name}" in failed(r)[1]


@pytest.mark.parametrize("name", CLOSED_ONES)
@pytest.mark.parametrize("change", BAD_NO_PATH)
def test_final_closed_probe_must_be_an_executed_no_path(name, change):
    r = fresh()
    final = [e for e in r["scenarios"][name]["events"] if e.get("phase") == "final"][0]
    final["health"].update(change)
    assert f"scenario_{name}" in failed(r)[1]


@pytest.mark.parametrize("name", ADMITTED)
@pytest.mark.parametrize("change", [{"runner_exit": 125}, {"client_ran": False},
                                    {"network": "rg12db-00000000_app"}])
def test_admitted_probe_must_be_executed_on_edge(name, change):
    r = fresh()
    after = [e for e in r["scenarios"][name]["events"] if e.get("phase") == "after_admit"][0]
    after["health"].update(change)
    assert f"scenario_{name}" in failed(r)[1]


# ------------------------------------------------------------------ M1-PD-011: endpoints


def _obs_endpoints(r, name):
    obs = ev(r, name, "observe")
    return obs, obs["roles"]["web"]["endpoint"], obs["roles"]["mindmap-worker"]["endpoint"]


@pytest.mark.parametrize("name", STARTED)
def test_recorded_endpoints_are_bound_and_distinct(name):
    r = fresh()
    obs, web, worker = _obs_endpoints(r, name)
    want = db.bound_target(name, r["scenarios"]) if db.SCENARIOS[name]["bind"] != "decoy" \
        else ev(r, name, "db_restore")["target"]
    ready = db.readiness(obs, want, EXPECTED["wrapper_image_id"], r["networks"]["app"])
    assert ready["pair"]["distinct_endpoints"] is True
    assert ready["web"]["endpoint_bound"] and ready["mindmap-worker"]["endpoint_bound"]
    assert web["ip"] != worker["ip"]


@pytest.mark.parametrize("name", STARTED)
def test_worker_cannot_borrow_web_address(name):
    """Personal Dot's control: only the worker's reported address is replaced with web's."""
    r = fresh()
    _, web, worker = _obs_endpoints(r, name)
    worker["ip"] = web["ip"]
    assert f"scenario_{name}" in failed(r)[1]


@pytest.mark.parametrize("name", STARTED)
@pytest.mark.parametrize("role", ["web", "mindmap-worker"])
@pytest.mark.parametrize("field", ["ip", "endpoint_id", "container_id", "network", "network_id"])
def test_endpoint_fields_are_required(name, role, field):
    r = fresh()
    ev(r, name, "observe")["roles"][role]["endpoint"].pop(field)
    assert f"scenario_{name}" in failed(r)[1]


@pytest.mark.parametrize("name", STARTED)
@pytest.mark.parametrize("role", ["web", "mindmap-worker"])
@pytest.mark.parametrize("field,value", [
    ("container_id", "f" * 64), ("network_id", "e" * 64), ("network", "rg12db-other_app"),
    ("endpoint_id", "d" * 64), ("ip", "10.255.255.254"), ("ip", "not-an-ip")])
def test_endpoint_must_match_its_own_container_and_network(name, role, field, value):
    r = fresh()
    ev(r, name, "observe")["roles"][role]["endpoint"][field] = value
    assert f"scenario_{name}" in failed(r)[1]


@pytest.mark.parametrize("name", STARTED)
@pytest.mark.parametrize("role", ["web", "mindmap-worker"])
def test_role_without_endpoint_is_rejected(name, role):
    r = fresh()
    ev(r, name, "observe")["roles"][role].pop("endpoint")
    assert f"scenario_{name}" in failed(r)[1]


@pytest.mark.parametrize("name", STARTED)
@pytest.mark.parametrize("change", ["missing", "failed", "wrong_id", "wrong_name", "no_list"])
def test_network_inspect_is_required(name, change):
    r = fresh()
    obs = ev(r, name, "observe")
    if change == "missing":
        obs.pop("app_network")
    elif change == "failed":
        obs["app_network"] = {"inspect_exit": 1}
    elif change == "wrong_id":
        obs["app_network"]["id"] = "c" * 64
    elif change == "wrong_name":
        obs["app_network"]["name"] = "rg12db-other_app"
    else:
        obs["app_network"].pop("containers")
    assert f"scenario_{name}" in failed(r)[1]


@pytest.mark.parametrize("name", STARTED)
@pytest.mark.parametrize("role", ["web", "mindmap-worker"])
def test_address_held_by_another_container_is_rejected(name, role):
    r = fresh()
    obs = ev(r, name, "observe")
    ip = obs["roles"][role]["endpoint"]["ip"]
    obs["app_network"]["containers"].append({"container_id": "a" * 64, "name": "intruder",
                                             "endpoint_id": "b" * 64, "ip": ip})
    assert f"scenario_{name}" in failed(r)[1]


@pytest.mark.parametrize("name", STARTED)
@pytest.mark.parametrize("role", ["web", "mindmap-worker"])
def test_network_listing_must_name_the_same_container_and_endpoint(name, role):
    r = fresh()
    obs = ev(r, name, "observe")
    ip = obs["roles"][role]["endpoint"]["ip"]
    holder = next(x for x in obs["app_network"]["containers"] if x["ip"] == ip)
    holder["container_id"] = "a" * 64
    assert f"scenario_{name}" in failed(r)[1]


@pytest.mark.parametrize("name", STARTED)
def test_roles_reusing_one_endpoint_are_rejected(name):
    r = fresh()
    obs, web, worker = _obs_endpoints(r, name)
    obs["roles"]["mindmap-worker"]["endpoint"] = dict(web)
    assert f"scenario_{name}" in failed(r)[1]


def test_app_network_id_is_required():
    r = fresh()
    r["networks"]["app"].pop("id")
    assert "networks_internal" in failed(r)[1]


def test_candidate_worker_stalls_after_valid_restore(tmp_path):
    """Drive the admission path offline with one synthetic candidate liveness fault."""
    from unittest.mock import Mock

    name = "restore_db_activation"
    report = fresh()
    restore = ev(report, name, "db_restore")
    obs = ev(report, name, "observe")
    run = Mock(spec=db.Run)
    run.seq = 0
    run.ev.side_effect = lambda kind, **data: db.Run.ev(run, kind, **data)
    run.compose.return_value.returncode = 0
    run.inventory.side_effect = [{"exit": 0, "running": []},
                                 {"exit": 0, "running": obs["running_app_containers"]}]
    run.restore_into.return_value = (restore["target"], 0, restore["public_tables"], "")
    run.capture = {"snapshot": {"sha256": restore["dump_sha256"]}}
    run.content.return_value = restore["content"]
    run.env = {}
    run.token = "synthetic"
    run.first_healthy = obs["roles"]["web"]["first_healthy_at"]
    run.observe_role.side_effect = lambda role, *_: obs["roles"][role]
    run.read.side_effect = [obs["read"], obs["anon_read"]]
    run.sessions.return_value = obs["sessions"]
    run.app_network.return_value = obs["app_network"]
    run.image = EXPECTED["wrapper_image_id"]
    run.net_app = report["networks"]["app"]
    run.ledger = tmp_path / "success.jsonl"

    worker = obs["roles"]["mindmap-worker"]
    worker["heartbeat_second"] = worker["heartbeat_first"]
    checks = db.readiness(obs, restore["target"], run.image, run.net_app)
    assert db._failed(checks) == {"mindmap-worker": {"live"}}

    result, active = db.Run.scenario(run, name, previous=None)
    assert active is None
    assert [c.args for c in run.ingress_probe.call_args_list] == [("before_action",), ("final",)]
    assert all(e["kind"] not in {"admit_request", "ingress_start"} for e in result["events"])
    assert not any(c.args[0] == "up" and "ingress" in c.args for c in run.compose.call_args_list)
    complete = result["events"][-1]
    assert complete["kind"] == "complete" and complete["label"] == "blocked"
    assert complete["success"] is False and complete["ledger_written"] is False
    assert not run.ledger.exists()
