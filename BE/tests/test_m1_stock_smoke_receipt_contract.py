"""M1 stock smoke: the public receipt is schema-allowlisted and fails closed.

No Docker and no app. The harness report is the committed thread-mode evidence from fd8ee088;
build metadata, package lists and diagnostics are invented. Each negative control must fail its
named check, and invented private text must never reach stdout or stderr.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = _ROOT / "BE" / "scripts" / "m1_stock_smoke_receipt.py"
_spec = importlib.util.spec_from_file_location("m1_stock_smoke_receipt", _SCRIPT)
sr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sr)

EVIDENCE = _ROOT / "docs/release/m1/evidence"
REPORT = json.loads((EVIDENCE / "upload-executor-thread-fd8ee088.json").read_text())
REVIEWED = (EVIDENCE / "ci-stock-build-fd8ee088-installed.txt").read_text()
REVIEWED_LINES = [l for l in REVIEWED.splitlines() if l and not l.startswith("#")]
FREEZE = "\n".join(REVIEWED_LINES + ["pip==25.3", "setuptools==79.0.1", "wheel==0.45.1"]) + "\n"
IMAGE = REPORT["candidate_image_id"]
HARNESS_SHA = REPORT["harness_sha256"]
SHA = "fd8ee08820a95d96e0b4d893dbf92d6be34fc80d"
HEAD = "1" * 40
BASE_DIGEST = "a" * 64
DOCKERFILE = "FROM python:3.11-slim AS builder\nRUN true\nFROM python:3.11-slim AS runtime\nCOPY --from=builder /x /x\n"
AUTH = {"pr": 330, "repository": "levuanh2/memvid_baocaototnghiep", "head_ref": "claude/m1-release-safety",
        "head_sha": HEAD, "label": f"m1smoke-{HEAD}", "workflow_blob": "2" * 40, "labeled_by": "someone", "triggered_by": "someone"}
CLEAN_OBS = {"containers_rc": 0, "containers_count": 0, "networks_rc": 0, "networks_count": 0}
PRIVATE = "INVENTED-PRIVATE-DIAGNOSTIC owner@example.invalid token=abc /srv/secret"


def meta(materials=None) -> dict:
    if materials is None:
        materials = [{"uri": "pkg:docker/python@3.11-slim?platform=linux%2Famd64",
                      "digest": {"sha256": BASE_DIGEST}}]
    return {"buildx.build.provenance": {"materials": materials}}


def receipt(report=None, metadata=None, image=IMAGE, queue="thread", freeze=FREEZE,
            reviewed=REVIEWED, auth=None, harness_sha=HARNESS_SHA, dpkg="libc6\t2.41\n",
            harness_exit=0, obs=CLEAN_OBS, frontend=None):
    return sr.public_receipt(
        REPORT if report is None else report, queue_mode=queue, candidate_sha=SHA,
        candidate_tree="3" * 40, image_id=image, postgres_ref="postgres:16@sha256:" + "c" * 64,
        harness_blob="4" * 40, harness_sha256=harness_sha, receipt_blob="5" * 40,
        base_refs=sr.dockerfile_base_refs(DOCKERFILE), build_metadata=meta() if metadata is None else metadata,
        reviewed_inventory=reviewed, pip_freeze=freeze, dpkg=dpkg,
        authorization=AUTH if auth is None else auth, run={"id": "7", "attempt": "1"},
        harness_exit=harness_exit, teardown_observation=obs, frontend_ref=frontend,
    )


def smoke_failed(r) -> set:
    return {k for k, v in r["smoke_checks"].items() if not v}


def stock_failed(r) -> set:
    return {k for k, v in r["stock_checks"].items() if not v}


# ---------------------------------------------------------------- valid control

def test_valid_control_passes_both():
    r = receipt()
    assert smoke_failed(r) == set() and stock_failed(r) == set()
    assert r["smoke_verdict"] == sr.SMOKE_PASS and r["stock_verdict"] == sr.STOCK_PASS
    assert r["retrieval_proved"] is False
    assert sr.exit_code(r) == 0
    assert r["stock_inputs"]["base_identity"]["digests"] == {"python:3.11-slim": "sha256:" + BASE_DIGEST}
    assert r["stock_inputs"]["python_packages"]["result"] == "equivalent"
    assert r["stock_inputs"]["python_packages"]["excluded_base_tooling"] == [
        "pip==25.3", "setuptools==79.0.1", "wheel==0.45.1"]
    assert sorted(r["roles"]) == ["backend", "mindmap-worker"]


def test_stock_wording_does_not_claim_base_equivalence():
    r = receipt()
    assert "equivalen" not in sr.STOCK_PASS.replace("equivalence not assessed", "")
    assert "not assessed" in sr.STOCK_PASS
    assert r["stock_inputs"]["base_identity"]["compared_with_reviewed_base"] is False
    assert any(c.startswith("base image equivalence") for c in r["not_a_claim_about"])


def test_receipt_keys_are_the_schema():
    r = receipt()
    assert set(r) == {
        "record", "not_a_claim_about", "authorization", "run", "candidate_sha", "candidate_tree",
        "image_id", "postgres_ref", "postgres_image_id", "harness_blob", "harness_sha256",
        "receipt_blob", "queue_mode", "roles", "unexpected_roles", "harness_checks",
        "harness_guided_checks", "harness_failures", "harness_failures_redacted", "retrieval_proved",
        "smoke_checks", "smoke_verdict", "stock_inputs", "stock_checks", "stock_verdict",
        "harness_exit", "teardown",
    }
    assert set(r["roles"]["backend"]) == {"image_id", "running"}
    assert set(r["harness_checks"]) == set(sr.THREAD_CHECKS)
    assert set(r["stock_inputs"]) == {"base_identity", "python_packages", "os_packages"}


# ---------------------------------------------------------------- roles

@pytest.mark.parametrize("drop", ["backend", "mindmap-worker"])
def test_missing_role_fails(drop):
    rep = copy.deepcopy(REPORT)
    del rep["roles"][drop]
    assert {"role_set_exact", "every_required_role_runs_built_image"} <= smoke_failed(receipt(rep))


def test_empty_and_absent_role_map_fail():
    for value in ({}, None, "x"):
        rep = copy.deepcopy(REPORT)
        rep["roles"] = value
        assert {"role_set_exact", "every_required_role_runs_built_image"} <= smoke_failed(receipt(rep))


def test_extra_role_fails_and_its_name_is_not_shown():
    rep = copy.deepcopy(REPORT)
    rep["roles"][PRIVATE] = copy.deepcopy(rep["roles"]["backend"])
    r = receipt(rep)
    assert smoke_failed(r) == {"role_set_exact"}
    assert r["unexpected_roles"] == 1 and PRIVATE not in json.dumps(r)


def test_role_on_other_image_fails():
    rep = copy.deepcopy(REPORT)
    rep["roles"]["mindmap-worker"]["image_id"] = "sha256:" + "d" * 64
    assert smoke_failed(receipt(rep)) == {"every_required_role_runs_built_image"}


def test_stopped_role_fails():
    rep = copy.deepcopy(REPORT)
    rep["roles"]["backend"]["running"] = False
    assert smoke_failed(receipt(rep)) == {"every_required_role_runs_built_image"}


# ---------------------------------------------------------------- teardown

@pytest.mark.parametrize("change", [
    {"network_left": True}, {"containers_left": ["abc"]}, {"network_left": None}, {"containers_left": None},
])
def test_leftover_resources_fail(change):
    rep = copy.deepcopy(REPORT)
    rep.update(change)
    assert smoke_failed(receipt(rep)) == {"teardown_observed_clean"}


@pytest.mark.parametrize("field", ["containers_left", "network_left"])
def test_omitted_cleanup_observation_fails(field):
    rep = copy.deepcopy(REPORT)
    del rep[field]
    assert smoke_failed(receipt(rep)) == {"teardown_observed_clean"}


@pytest.mark.parametrize("obs", [
    dict(CLEAN_OBS, containers_rc=1),
    dict(CLEAN_OBS, networks_rc=125),
    dict(CLEAN_OBS, containers_count=None),
    {k: v for k, v in CLEAN_OBS.items() if k != "networks_rc"},
    {},
    None,
    dict(CLEAN_OBS, containers_rc=True),
])
def test_failed_or_missing_independent_observation_is_unknown(obs):
    r = receipt(obs=obs)
    assert r["teardown"]["status"] == "unknown"
    assert smoke_failed(r) == {"teardown_observed_clean"}


def test_failed_container_observation_with_harness_reporting_clean_is_not_clean():
    # The harness's own cleanup readout looks clean, but its docker command failed silently;
    # the independent observation's nonzero status keeps the receipt from reading clean.
    r = receipt(obs=dict(CLEAN_OBS, containers_rc=1))
    assert r["teardown"]["harness_reported_clean"] is True and r["teardown"]["status"] == "unknown"


def test_failed_network_observation_is_not_clean():
    r = receipt(obs=dict(CLEAN_OBS, networks_rc=1))
    assert r["teardown"]["status"] == "unknown" and "teardown_observed_clean" in smoke_failed(r)


@pytest.mark.parametrize("obs", [dict(CLEAN_OBS, containers_count=1), dict(CLEAN_OBS, networks_count=2)])
def test_independent_observation_finding_resources_is_leftover(obs):
    r = receipt(obs=obs)
    assert r["teardown"]["status"] == "leftover" and smoke_failed(r) == {"teardown_observed_clean"}


@pytest.mark.parametrize("code", [1, 2, None])
def test_nonzero_or_missing_harness_exit_fails(code):
    r = receipt(harness_exit=code)
    assert smoke_failed(r) == {"harness_exited_zero"}


# ---------------------------------------------------------------- harness fields

def test_harness_fail_verdict_fails():
    rep = copy.deepcopy(REPORT)
    rep["verdict"] = "fail"
    assert smoke_failed(receipt(rep)) == {"harness_verdict_pass"}


def test_harness_failure_list_fails_even_with_pass_verdict():
    rep = copy.deepcopy(REPORT)
    rep["failures"] = ["web_not_healthy"]
    r = receipt(rep)
    assert smoke_failed(r) == {"no_harness_failures"} and r["harness_failures"] == ["web_not_healthy"]


def test_other_harness_script_fails():
    assert smoke_failed(receipt(harness_sha="9" * 64)) == {"harness_is_the_pinned_script"}


def test_other_app_commit_fails():
    rep = copy.deepcopy(REPORT)
    rep["app_commit"] = "0" * 40
    assert smoke_failed(receipt(rep)) == {"harness_app_commit_is_candidate"}


def test_harness_saw_other_image_fails():
    assert {"harness_saw_built_image", "every_required_role_runs_built_image"} <= smoke_failed(
        receipt(image="sha256:" + "e" * 64))


def test_unknown_queue_mode_fails():
    assert "queue_mode_known" in smoke_failed(receipt(queue="rq"))


@pytest.mark.parametrize("mutate", [
    lambda c: c.pop("register_201"),
    lambda c: c.update({"register_201": False}),
    lambda c: c.update({"register_201": "true"}),
    lambda c: c.update({"invented_extra_check": True}),
])
def test_harness_checks_must_be_complete_known_and_true(mutate):
    rep = copy.deepcopy(REPORT)
    mutate(rep["checks"])
    assert smoke_failed(receipt(rep)) == {"harness_checks_complete_and_true"}


def test_guided_checks_must_be_complete():
    rep = copy.deepcopy(REPORT)
    del rep["guided_checks"]["heartbeat_advanced"]
    assert smoke_failed(receipt(rep)) == {"guided_checks_complete_and_true"}


# ---------------------------------------------------------------- stock inputs

def test_version_drift_is_a_distinct_stock_result():
    drifted = FREEZE.replace("aiohttp==3.14.5", "aiohttp==3.14.6")
    r = receipt(freeze=drifted)
    assert smoke_failed(r) == set() and r["smoke_verdict"] == sr.SMOKE_PASS
    assert stock_failed(r) == {"python_packages_equal_reviewed_inventory"}
    py = r["stock_inputs"]["python_packages"]
    assert py["result"] == "drift"
    assert py["changed"] == [{"name": "aiohttp", "reviewed": "3.14.5", "built": "3.14.6"}]
    assert sr.exit_code(r) == 2


def test_added_and_removed_packages_are_drift():
    r = receipt(freeze=FREEZE.replace("aiohttp==3.14.5\n", "") + "newpkg==1.0\n")
    py = r["stock_inputs"]["python_packages"]
    assert py["result"] == "drift" and py["added"] == ["newpkg==1.0"] and py["removed"] == ["aiohttp==3.14.5"]


def test_unparseable_freeze_is_not_compared_and_not_echoed():
    r = receipt(freeze=FREEZE + f"{PRIVATE} @ file:///srv/x\n")
    py = r["stock_inputs"]["python_packages"]
    assert py["result"] == "not_compared" and py["unparsed_built_lines"] == 1
    assert PRIVATE not in json.dumps(r) and sr.exit_code(r) == 2


def test_missing_provenance_marks_base_unverified():
    r = receipt(metadata={"containerimage.digest": "sha256:" + "b" * 64})
    base = r["stock_inputs"]["base_identity"]
    assert base["status"] == "unverified" and "build_provenance_missing" in base["problems"]
    assert smoke_failed(r) == set() and stock_failed(r) == {"base_identity_recorded_by_build"}


def test_base_not_in_materials_or_two_digests_unverified():
    assert receipt(metadata=meta([]))["stock_inputs"]["base_identity"]["status"] == "unverified"
    m = meta()
    m["buildx.build.provenance"]["materials"].append(
        {"uri": "pkg:docker/python@3.11-slim?platform=linux%2Farm64", "digest": {"sha256": "f" * 64}})
    assert receipt(metadata=m)["stock_inputs"]["base_identity"]["problems"] == ["base_not_resolved_once"]


def test_unexpected_image_material_counted_not_named():
    m = meta()
    m["buildx.build.provenance"]["materials"].append(
        {"uri": f"pkg:docker/{PRIVATE}@1?platform=x", "digest": {"sha256": "1" * 64}})
    r = receipt(metadata=m)
    base = r["stock_inputs"]["base_identity"]
    assert base["status"] == "unverified" and base["unexpected_image_materials"] == 1
    assert PRIVATE not in json.dumps(r)


def test_dpkg_is_hashed_not_shown():
    r = receipt(dpkg=f"libc6\t2.41\n{PRIVATE}\t1\n")
    os_pkgs = r["stock_inputs"]["os_packages"]
    assert os_pkgs["result"] == "not_compared" and os_pkgs["lines"] == 2
    assert PRIVATE not in json.dumps(r)


def test_dockerfile_base_refs_skip_stage_aliases():
    assert sr.dockerfile_base_refs(DOCKERFILE) == ["python:3.11-slim"]
    assert sr.dockerfile_base_refs("FROM a:1 AS x\nFROM x\nFROM --platform=linux/amd64 b:2\n") == ["a:1", "b:2"]
    assert sr.dockerfile_base_refs((_ROOT / "BE" / "Dockerfile").read_text()) == ["python:3.11-slim"]


def test_reviewed_inventory_parses_cleanly():
    parsed, bad = sr.parse_inventory(REVIEWED)
    assert bad == 0 and len(parsed) == 150


# ---------------------------------------------------------------- authorization record

def test_authorization_values_are_validated():
    bad = dict(AUTH, label="m1-stock-smoke", labeled_by=PRIVATE, repository="other/repo")
    a = receipt(auth=bad)["authorization"]
    assert a["label"] == a["labeled_by"] == a["repository"] == sr.INVALID
    assert PRIVATE not in json.dumps(a)


# ---------------------------------------------------------------- stdout / stderr boundary

def _run_cli(tmp_path, report, freeze=FREEZE, metadata=None, dpkg="libc6\t2.41\n", auth=AUTH,
             harness_exit="0", obs=CLEAN_OBS):
    files = {"obs.json": json.dumps(obs), "report.json": json.dumps(report), "meta.json": json.dumps(metadata or meta()),
             "Dockerfile": DOCKERFILE, "reviewed.txt": REVIEWED, "freeze.txt": freeze, "dpkg.txt": dpkg}
    for name, body in files.items():
        (tmp_path / name).write_text(body)
    args = [sys.executable, "-I", str(_SCRIPT),
            "--report", str(tmp_path / "report.json"), "--build-metadata", str(tmp_path / "meta.json"),
            "--dockerfile", str(tmp_path / "Dockerfile"), "--reviewed-inventory", str(tmp_path / "reviewed.txt"),
            "--pip-freeze", str(tmp_path / "freeze.txt"), "--dpkg", str(tmp_path / "dpkg.txt"),
            "--candidate-sha", SHA, "--candidate-tree", "3" * 40, "--image-id", IMAGE,
            "--postgres-ref", "postgres:16@sha256:" + "c" * 64, "--harness-blob", "4" * 40,
            "--harness-sha256", HARNESS_SHA, "--receipt-blob", "5" * 40,
            "--authorization", json.dumps(auth), "--run", '{"id":"7","attempt":"1"}',
            "--harness-exit", harness_exit, "--teardown-observation", str(tmp_path / "obs.json")]
    return subprocess.run(args, capture_output=True, text=True)


def _poisoned(report: dict, keep_pass: bool) -> dict:
    rep = copy.deepcopy(report)
    rep["stopped"] = f"RuntimeError: {PRIVATE}"
    rep["invented_top_level"] = PRIVATE
    rep["executor"]["thread_lines_in_web"] = [PRIVATE]
    if not keep_pass:
        rep["verdict"] = "fail"
        rep["failures"] = ["stopped", f"Traceback: {PRIVATE}"]
        rep["roles"]["backend"]["image_id"] = PRIVATE
        rep["checks"]["register_201"] = PRIVATE
        rep["postgres_image_id"] = PRIVATE
        rep["queue_mode"] = {"chosen": PRIVATE}
    return rep


@pytest.mark.parametrize("keep_pass", [True, False])
def test_private_text_never_reaches_stdout_or_stderr(tmp_path, keep_pass):
    p = _run_cli(tmp_path, _poisoned(REPORT, keep_pass), dpkg=f"{PRIVATE}\t1\n",
                 auth=dict(AUTH, labeled_by=PRIVATE))
    assert PRIVATE not in p.stdout and PRIVATE not in p.stderr
    assert "owner@example.invalid" not in p.stdout + p.stderr
    out = json.loads(p.stdout)
    assert out["retrieval_proved"] is False
    assert p.returncode == (0 if keep_pass else 1)
    assert REPORT["upload"]["source_id"] not in p.stdout


def test_cli_exit_codes(tmp_path):
    assert _run_cli(tmp_path, REPORT).returncode == 0
    assert _run_cli(tmp_path, REPORT, freeze=FREEZE.replace("aiohttp==3.14.5", "aiohttp==9.9")).returncode == 2
    rep = copy.deepcopy(REPORT); del rep["roles"]["mindmap-worker"]
    assert _run_cli(tmp_path, rep).returncode == 1
    assert _run_cli(tmp_path, REPORT, harness_exit="1").returncode == 1
    assert _run_cli(tmp_path, REPORT, harness_exit="x").returncode == 1
    assert _run_cli(tmp_path, REPORT, obs={"containers_rc": 1}).returncode == 1


def test_cli_unreadable_input_prints_only_a_fixed_code(tmp_path):
    p = _run_cli(tmp_path, REPORT)
    (tmp_path / "Dockerfile").unlink()
    args = p.args
    q = subprocess.run(args, capture_output=True, text=True)
    assert q.returncode == 1 and q.stdout == "" and q.stderr == "m1_stock_smoke_receipt: inputs_unreadable\n"


# ---------------------------------------------------------------- declared syntax frontend

FE_URI = "pkg:docker/docker/dockerfile@1"  # as buildx records it (checked with buildx v0.39.1)
FE_DIGEST = "e" * 64


def meta_with_frontend(extra=None) -> dict:
    m = meta()
    m["buildx.build.provenance"]["materials"].insert(0, {"uri": FE_URI, "digest": {"sha256": FE_DIGEST}})
    m["buildx.build.provenance"]["materials"].extend(extra or [])
    return m


def test_syntax_directive_read_only_where_buildkit_reads_it():
    assert sr.dockerfile_syntax_frontend("# syntax=docker/dockerfile:1\nFROM a\n") == "docker/dockerfile:1"
    assert sr.dockerfile_syntax_frontend("#SYNTAX = docker/dockerfile:1.7\n") == "docker/dockerfile:1.7"
    assert sr.dockerfile_syntax_frontend("# check=skip=all\n# syntax=docker/dockerfile:1\n") == "docker/dockerfile:1"
    assert sr.dockerfile_syntax_frontend("\n# syntax=docker/dockerfile:1\n") is None
    assert sr.dockerfile_syntax_frontend("# a comment\n# syntax=docker/dockerfile:1\n") is None
    assert sr.dockerfile_syntax_frontend("FROM a\n# syntax=docker/dockerfile:1\n") is None
    assert sr.dockerfile_syntax_frontend(f"# syntax={PRIVATE}\n") is None
    assert sr.dockerfile_syntax_frontend(DOCKERFILE) is None
    assert sr.dockerfile_syntax_frontend((_ROOT / "BE" / "Dockerfile").read_text()) == "docker/dockerfile:1"


def test_declared_frontend_recorded_apart_from_base():
    r = receipt(metadata=meta_with_frontend(), frontend="docker/dockerfile:1")
    base = r["stock_inputs"]["base_identity"]
    assert base["status"] == "verified" and base["unexpected_image_materials"] == 0
    assert base["digests"] == {"python:3.11-slim": "sha256:" + BASE_DIGEST}
    assert base["syntax_frontend"] == {"declared": "docker/dockerfile:1", "status": "recorded",
                                       "digests": ["sha256:" + FE_DIGEST], "problems": []}
    assert stock_failed(r) == set() and sr.exit_code(r) == 0


def test_frontend_material_without_declaration_is_still_unexpected():
    r = receipt(metadata=meta_with_frontend())
    base = r["stock_inputs"]["base_identity"]
    assert base["status"] == "unverified" and base["unexpected_image_materials"] == 1
    assert base["syntax_frontend"]["status"] == "none_declared"
    assert stock_failed(r) == {"base_identity_recorded_by_build"}


def test_other_material_still_unexpected_with_declared_frontend():
    extra = [{"uri": f"pkg:docker/{PRIVATE}@1?platform=x", "digest": {"sha256": "1" * 64}}]
    r = receipt(metadata=meta_with_frontend(extra), frontend="docker/dockerfile:1")
    base = r["stock_inputs"]["base_identity"]
    assert base["status"] == "unverified" and base["unexpected_image_materials"] == 1
    assert PRIVATE not in json.dumps(r)


def test_frontend_problems_do_not_pass_as_recorded_and_do_not_touch_base():
    no_digest = meta()
    no_digest["buildx.build.provenance"]["materials"].insert(0, {"uri": FE_URI})
    f = receipt(metadata=no_digest, frontend="docker/dockerfile:1")["stock_inputs"]["base_identity"]
    assert f["syntax_frontend"]["status"] == "unverified" and f["status"] == "verified"
    two = meta_with_frontend([{"uri": FE_URI, "digest": {"sha256": "d" * 64}}])
    f = receipt(metadata=two, frontend="docker/dockerfile:1")["stock_inputs"]["base_identity"]["syntax_frontend"]
    assert f["status"] == "unverified" and f["problems"] == ["frontend_not_resolved_once"]
    pinned = receipt(metadata=meta_with_frontend(), frontend="docker/dockerfile:1@sha256:" + "9" * 64)
    f = pinned["stock_inputs"]["base_identity"]["syntax_frontend"]
    assert f["status"] == "unverified" and f["problems"] == ["frontend_digest_differs_from_pin"]
    absent = receipt(frontend="docker/dockerfile:1")["stock_inputs"]["base_identity"]["syntax_frontend"]
    assert absent["status"] == "not_recorded"


def test_cli_reads_the_directive_from_the_dockerfile(tmp_path):
    (tmp_path / "Dockerfile").write_text("# syntax=docker/dockerfile:1\n" + DOCKERFILE)
    files = {"report.json": json.dumps(REPORT), "meta.json": json.dumps(meta_with_frontend()),
             "reviewed.txt": REVIEWED, "freeze.txt": FREEZE, "dpkg.txt": "libc6\t2.41\n",
             "obs.json": json.dumps(CLEAN_OBS)}
    for k, v in files.items():
        (tmp_path / k).write_text(v)
    out = subprocess.run(
        [sys.executable, "-I", str(_SCRIPT), "--report", str(tmp_path / "report.json"),
         "--build-metadata", str(tmp_path / "meta.json"), "--dockerfile", str(tmp_path / "Dockerfile"),
         "--reviewed-inventory", str(tmp_path / "reviewed.txt"), "--pip-freeze", str(tmp_path / "freeze.txt"),
         "--dpkg", str(tmp_path / "dpkg.txt"), "--candidate-sha", SHA, "--candidate-tree", "3" * 40,
         "--image-id", IMAGE, "--postgres-ref", "postgres:16@sha256:" + "c" * 64, "--harness-blob", "4" * 40,
         "--harness-sha256", HARNESS_SHA, "--receipt-blob", "5" * 40, "--authorization", json.dumps(AUTH),
         "--run", json.dumps({"id": "7", "attempt": "1"}), "--harness-exit", "0",
         "--teardown-observation", str(tmp_path / "obs.json")],
        capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    base = json.loads(out.stdout)["stock_inputs"]["base_identity"]
    assert base["status"] == "verified" and base["syntax_frontend"]["status"] == "recorded"
