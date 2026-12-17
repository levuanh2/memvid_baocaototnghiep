"""M1 stock smoke: the public receipt is allowlisted and fails closed.

No Docker and no app. The harness report is the committed thread-mode evidence from fd8ee088;
build metadata is invented in the shape buildx writes. Each negative control must fail its
named check, and nothing from the raw report beyond the allowlist may reach the receipt.
"""
from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "m1_stock_smoke_receipt", _ROOT / "BE" / "scripts" / "m1_stock_smoke_receipt.py")
sr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sr)

REPORT = json.loads((_ROOT / "docs/release/m1/evidence/upload-executor-thread-fd8ee088.json").read_text())
IMAGE = REPORT["candidate_image_id"]
SHA = "fd8ee08820a95d96e0b4d893dbf92d6be34fc80d"
BASE_DIGEST = "a" * 64
DOCKERFILE = "FROM python:3.11-slim AS builder\nRUN true\nFROM python:3.11-slim AS runtime\nCOPY --from=builder /x /x\n"


def meta(materials=None) -> dict:
    if materials is None:
        materials = [{"uri": "pkg:docker/python@3.11-slim?platform=linux%2Famd64",
                      "digest": {"sha256": BASE_DIGEST}}]
    return {"buildx.build.provenance": {"materials": materials}, "containerimage.digest": "sha256:" + "b" * 64}


def receipt(report=None, metadata=None, image=IMAGE, queue="thread", dockerfile=DOCKERFILE):
    return sr.public_receipt(
        REPORT if report is None else report, queue_mode=queue, candidate_sha=SHA,
        candidate_tree="t" * 40, image_id=image, postgres_ref="postgres:16@sha256:" + "c" * 64,
        harness_blob="h" * 40, receipt_blob="r" * 40,
        base_refs=sr.dockerfile_base_refs(dockerfile), build_metadata=meta() if metadata is None else metadata,
        packages={"pip_freeze_sha256": "p" * 64}, authorization={"label": "m1smoke-x"}, run={"id": "1"},
    )


def failed(r) -> set:
    return {k for k, v in r["receipt_checks"].items() if not v}


def test_valid_control_passes():
    r = receipt()
    assert failed(r) == set()
    assert r["verdict"] == "stock smoke passed in thread mode, retrieval not proved"
    assert r["retrieval_proved"] is False
    assert r["base_digests_recorded_by_build"] == {"python:3.11-slim": "sha256:" + BASE_DIGEST}
    assert sorted(r["roles"]) == ["backend", "mindmap-worker"]


def test_receipt_keys_are_the_allowlist():
    assert set(receipt()) == {
        "record", "not_a_claim_about", "authorization", "run", "candidate_sha", "candidate_tree",
        "image_id", "base_refs", "base_digests_recorded_by_build", "base_resolution_problems",
        "packages", "postgres_ref", "postgres_image_id", "harness_blob", "harness_sha256",
        "receipt_blob", "queue_mode", "roles", "harness_checks", "harness_guided_checks",
        "harness_failures", "harness_failures_redacted", "retrieval_proved", "receipt_checks", "verdict",
    }
    assert set(receipt()["roles"]["backend"]) == {"image_id", "running"}


@pytest.mark.parametrize("raw_key", ["executor", "http_calls", "upload", "index_evidence",
                                     "guided_readiness", "role_env_keys", "network", "providers"])
def test_raw_report_sections_never_reach_the_receipt(raw_key):
    text = json.dumps(receipt())
    assert f'"{raw_key}"' not in text
    for line in REPORT["executor"].get("thread_lines_in_web", []):
        assert line not in text
    assert REPORT["upload"]["source_id"] not in text


def test_stopped_exception_text_is_not_published():
    rep = copy.deepcopy(REPORT)
    rep["stopped"] = "RuntimeError: invented log line with /secret/path and token=abc"
    rep["verdict"] = "fail"
    rep["failures"] = ["stopped", "Traceback: invented diagnostic text"]
    r = receipt(rep)
    text = json.dumps(r)
    assert "invented log line" not in text and "invented diagnostic" not in text
    assert r["harness_failures"] == ["stopped"] and r["harness_failures_redacted"] == 1
    assert "harness_verdict_pass" in failed(r)


@pytest.mark.parametrize("drop", ["backend", "mindmap-worker"])
def test_missing_role_fails(drop):
    rep = copy.deepcopy(REPORT)
    del rep["roles"][drop]
    assert {"role_set_exact", "every_required_role_runs_built_image"} <= failed(receipt(rep))


def test_empty_role_map_fails():
    rep = copy.deepcopy(REPORT)
    rep["roles"] = {}
    assert {"role_set_exact", "every_required_role_runs_built_image"} <= failed(receipt(rep))


def test_extra_role_fails():
    rep = copy.deepcopy(REPORT)
    rep["roles"]["rq-worker"] = copy.deepcopy(rep["roles"]["backend"])
    assert failed(receipt(rep)) == {"role_set_exact"}


def test_role_on_other_image_fails():
    rep = copy.deepcopy(REPORT)
    rep["roles"]["mindmap-worker"]["image_id"] = "sha256:" + "d" * 64
    assert failed(receipt(rep)) == {"every_required_role_runs_built_image"}


def test_stopped_role_fails():
    rep = copy.deepcopy(REPORT)
    rep["roles"]["backend"]["running"] = False
    assert failed(receipt(rep)) == {"every_required_role_runs_built_image"}


def test_harness_saw_other_image_fails():
    assert {"harness_saw_built_image", "every_required_role_runs_built_image"} <= failed(
        receipt(image="sha256:" + "e" * 64))


def test_harness_fail_verdict_fails():
    rep = copy.deepcopy(REPORT)
    rep["verdict"] = "fail"
    assert failed(receipt(rep)) == {"harness_verdict_pass"}


def test_other_app_commit_fails():
    rep = copy.deepcopy(REPORT)
    rep["app_commit"] = "0" * 40
    assert failed(receipt(rep)) == {"harness_app_commit_is_candidate"}


def test_unknown_queue_mode_fails():
    assert "queue_mode_known" in failed(receipt(queue="rq"))


def test_leftover_container_fails():
    rep = copy.deepcopy(REPORT)
    rep["containers_left"] = ["abc"]
    assert failed(receipt(rep)) == {"nothing_left_running"}


def test_missing_provenance_fails():
    r = receipt(metadata={"containerimage.digest": "sha256:" + "b" * 64})
    assert failed(r) == {"base_resolved_by_build"}
    assert r["base_resolution_problems"] == ["build_provenance_missing"]


def test_base_not_in_materials_fails():
    r = receipt(metadata=meta([]))
    assert failed(r) == {"base_resolved_by_build"}
    assert r["base_resolution_problems"] == ["base_not_resolved_once:python:3.11-slim"]


def test_base_with_two_digests_fails():
    m = meta()
    m["buildx.build.provenance"]["materials"].append(
        {"uri": "pkg:docker/python@3.11-slim?platform=linux%2Farm64", "digest": {"sha256": "f" * 64}})
    assert failed(receipt(metadata=m)) == {"base_resolved_by_build"}


def test_unexpected_image_material_fails():
    m = meta()
    m["buildx.build.provenance"]["materials"].append(
        {"uri": "pkg:docker/busybox@1.36?platform=linux%2Famd64", "digest": {"sha256": "1" * 64}})
    r = receipt(metadata=m)
    assert failed(r) == {"base_resolved_by_build"}
    assert "unexpected_image_material:busybox:1.36" in r["base_resolution_problems"]


def test_non_image_materials_are_ignored():
    m = meta()
    m["buildx.build.provenance"]["materials"].append({"uri": "https://example.invalid/x.tar", "digest": {"sha256": "2" * 64}})
    assert failed(receipt(metadata=m)) == set()


def test_dockerfile_base_refs_skip_stage_aliases():
    assert sr.dockerfile_base_refs(DOCKERFILE) == ["python:3.11-slim"]
    assert sr.dockerfile_base_refs("FROM a:1 AS x\nFROM x\nFROM --platform=linux/amd64 b:2\n") == ["a:1", "b:2"]


def test_candidate_dockerfile_base_is_python_slim():
    text = (_ROOT / "BE" / "Dockerfile").read_text()
    assert sr.dockerfile_base_refs(text) == ["python:3.11-slim"]


def test_main_exit_codes(tmp_path, capsys):
    rp, mp, dp = tmp_path / "r.json", tmp_path / "m.json", tmp_path / "Dockerfile"
    rp.write_text(json.dumps(REPORT)); mp.write_text(json.dumps(meta())); dp.write_text(DOCKERFILE)
    args = ["--report", str(rp), "--build-metadata", str(mp), "--dockerfile", str(dp),
            "--candidate-sha", SHA, "--candidate-tree", "t" * 40, "--image-id", IMAGE,
            "--postgres-ref", "postgres:16@sha256:" + "c" * 64, "--harness-blob", "h" * 40,
            "--receipt-blob", "r" * 40, "--packages", "{}", "--authorization", "{}", "--run", "{}"]
    assert sr.main(args) == 0
    assert json.loads(capsys.readouterr().out)["retrieval_proved"] is False
    rep = copy.deepcopy(REPORT); del rep["roles"]["mindmap-worker"]; rp.write_text(json.dumps(rep))
    assert sr.main(args) == 1
    capsys.readouterr()
    rp.write_text("not json")
    assert sr.main(args) == 1
