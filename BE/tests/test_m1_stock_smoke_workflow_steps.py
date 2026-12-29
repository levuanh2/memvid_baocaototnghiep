"""M1 stock smoke: the workflow's own step bodies keep failure evidence under `bash -e`.

GitHub runs a Linux `run:` step as `bash --noprofile --norc -eo pipefail {0}`. These tests take
the exact step bodies from .github/workflows/m1-stock-smoke.yml and run them that way, with an
invented failing harness and a stub `docker` whose probes fail. The nonzero or unknown values
must reach the receipt, and the invented text the stubs print must not reach any output.
No Docker, no network, no real harness.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

_ROOT = Path(__file__).resolve().parents[2]
_WF = yaml.safe_load((_ROOT / ".github/workflows/m1-stock-smoke.yml").read_text())
_STEPS = {s["name"]: s for s in _WF["jobs"]["stock-smoke"]["steps"]}
HARNESS_STEP = "Run the existing harness (thread mode, fake providers)"
TEARDOWN_STEP = "Observe teardown independently (exit statuses recorded)"
RECEIPT_STEP = "Public receipt and verdict"
PRIVATE = "INVENTED-PRIVATE-STEP-OUTPUT owner@example.invalid /srv/secret"
REPORT = json.loads((_ROOT / "docs/release/m1/evidence/upload-executor-thread-fd8ee088.json").read_text())
SHELL = ["bash", "--noprofile", "--norc", "-eo", "pipefail"]


def _run_step(name: str, cwd: Path, env: dict) -> subprocess.CompletedProcess:
    script = cwd / f"step-{abs(hash(name))}.sh"
    script.write_text(_STEPS[name]["run"])
    full = dict(os.environ)
    full.update({k: str(v) for k, v in _WF["env"].items()})
    full.update(env)
    return subprocess.run([*SHELL, str(script)], cwd=cwd, env=full, capture_output=True, text=True)


def _fake_docker(bindir: Path, ps: tuple[int, str], net: tuple[int, str]) -> None:
    bindir.mkdir(parents=True, exist_ok=True)
    body = f"""#!/bin/sh
case "$1" in
  ps) printf '%b' {json.dumps(ps[1])}; echo {json.dumps(PRIVATE)} >&2; exit {ps[0]} ;;
  network) printf '%b' {json.dumps(net[1])}; echo {json.dumps(PRIVATE)} >&2; exit {net[0]} ;;
esac
exit 99
"""
    p = bindir / "docker"
    p.write_text(body)
    p.chmod(p.stat().st_mode | stat.S_IEXEC)


@pytest.fixture()
def ws(tmp_path):
    (tmp_path / "temp" / "m1").mkdir(parents=True)
    return tmp_path


def _harness_stub(ws: Path, code: int) -> None:
    d = ws / "harness/BE/scripts"
    d.mkdir(parents=True, exist_ok=True)
    (d / "m1_upload_executor_rehearsal.py").write_text(
        f"import sys\nprint({PRIVATE!r})\nprint({PRIVATE!r}, file=sys.stderr)\nsys.exit({code})\n")


@pytest.mark.parametrize("code", [0, 3])
def test_harness_status_survives_bash_e(ws, code):
    _harness_stub(ws, code)
    p = _run_step(HARNESS_STEP, ws, {"RUNNER_TEMP": str(ws / "temp"), "IMAGE_ID": "x", "POSTGRES_REF": "x",
                                     "CANDIDATE_SHA": "x", "QUEUE_MODE": "thread"})
    assert p.returncode == 0
    assert (ws / "temp/m1/harness-exit").read_text().strip() == str(code)
    assert PRIVATE not in p.stdout + p.stderr


@pytest.mark.parametrize("ps,net,want", [
    ((0, ""), (0, ""), {"containers_rc": 0, "containers_count": 0, "networks_rc": 0, "networks_count": 0}),
    ((1, ""), (0, ""), {"containers_rc": 1, "containers_count": 0, "networks_rc": 0, "networks_count": 0}),
    ((0, ""), (125, ""), {"containers_rc": 0, "containers_count": 0, "networks_rc": 125, "networks_count": 0}),
    ((1, "abc\n"), (1, "def\n"), {"containers_rc": 1, "containers_count": 0, "networks_rc": 1, "networks_count": 0}),
    ((0, "abc\ndef\n"), (0, "n1\n"), {"containers_rc": 0, "containers_count": 2, "networks_rc": 0, "networks_count": 1}),
])
def test_teardown_probe_statuses_survive_bash_e(ws, ps, net, want):
    _fake_docker(ws / "bin", ps, net)
    p = _run_step(TEARDOWN_STEP, ws, {"RUNNER_TEMP": str(ws / "temp"),
                                      "PATH": f"{ws / 'bin'}:{os.environ['PATH']}"})
    assert p.returncode == 0, p.stderr
    assert json.loads((ws / "temp/m1/teardown.json").read_text()) == want
    assert PRIVATE not in p.stdout + p.stderr


def _receipt_inputs(ws: Path) -> dict:
    t = ws / "temp/m1"
    for f in ("BE/scripts/m1_stock_smoke_receipt.py", "docs/release/m1/evidence/ci-stock-build-fd8ee088-installed.txt"):
        (ws / "harness" / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(_ROOT / f, ws / "harness" / f)
    (ws / "candidate/BE").mkdir(parents=True, exist_ok=True)
    shutil.copy(_ROOT / "BE/Dockerfile", ws / "candidate/BE/Dockerfile")
    (t / "report.json").write_text(json.dumps(REPORT))
    (t / "build-metadata.json").write_text(json.dumps({"buildx.build.provenance": {"materials": [
        {"uri": "pkg:docker/python@3.11-slim?platform=linux%2Famd64", "digest": {"sha256": "a" * 64}}]}}))
    reviewed = (_ROOT / "docs/release/m1/evidence/ci-stock-build-fd8ee088-installed.txt").read_text()
    (t / "pip-freeze.txt").write_text("\n".join(l for l in reviewed.splitlines() if l and not l.startswith("#")) + "\n")
    (t / "dpkg.txt").write_text("libc6\t2.41\n")
    head = "1" * 40
    return {"RUNNER_TEMP": str(ws / "temp"), "PR_NUMBER": "330", "HEAD_REPO": "levuanh2/memvid_baocaototnghiep",
            "HEAD_REF": "claude/m1-release-safety", "HEAD_SHA": head, "LABEL": f"m1smoke-{head}",
            "WORKFLOW_BLOB": "2" * 40, "LABELED_BY": "someone", "TRIGGERED_BY": "someone",
            "IMAGE_ID": REPORT["candidate_image_id"], "HARNESS_SHA256": REPORT["harness_sha256"],
            "GITHUB_RUN_ID": "1", "GITHUB_RUN_ATTEMPT": "1"}


def test_failing_harness_and_probe_reach_the_receipt_end_to_end(ws):
    env = _receipt_inputs(ws)
    _harness_stub(ws, 3)
    _fake_docker(ws / "bin", (1, ""), (0, ""))
    path = {"PATH": f"{ws / 'bin'}:{os.environ['PATH']}"}
    outs = []
    for step in (HARNESS_STEP, TEARDOWN_STEP):
        p = _run_step(step, ws, {**env, **path, "POSTGRES_REF": "x", "CANDIDATE_SHA": "x", "QUEUE_MODE": "thread"})
        assert p.returncode == 0
        outs.append(p.stdout + p.stderr)
    p = _run_step(RECEIPT_STEP, ws, env)
    outs.append(p.stdout + p.stderr)
    assert p.returncode == 1
    r = json.loads(p.stdout)
    assert r["harness_exit"] == 3 and r["smoke_checks"]["harness_exited_zero"] is False
    assert r["teardown"]["status"] == "unknown" and r["teardown"]["independent_observation"]["containers_rc"] == 1
    assert r["smoke_verdict"] == "stock smoke failed"
    assert all(PRIVATE not in o for o in outs)


def test_clean_run_receipt_end_to_end(ws):
    env = _receipt_inputs(ws)
    _harness_stub(ws, 0)
    _fake_docker(ws / "bin", (0, ""), (0, ""))
    path = {"PATH": f"{ws / 'bin'}:{os.environ['PATH']}"}
    for step in (HARNESS_STEP, TEARDOWN_STEP):
        assert _run_step(step, ws, {**env, **path, "POSTGRES_REF": "x", "CANDIDATE_SHA": "x",
                                    "QUEUE_MODE": "thread"}).returncode == 0
    p = _run_step(RECEIPT_STEP, ws, env)
    r = json.loads(p.stdout)
    assert p.returncode == 0 and r["teardown"]["status"] == "clean" and r["harness_exit"] == 0
