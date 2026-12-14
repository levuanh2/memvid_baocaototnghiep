"""The production CLI supervisor launches a clean worker and owns the final verdict."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from evaluation import process_isolation, runner


@pytest.fixture
def config(tmp_path):
    cfg = tmp_path / "evaluation.yaml"
    cfg.write_text("schema_version: memvid-evaluation-config-v1\nseed: 233\nindex_dir: missing\n")
    return cfg


@pytest.fixture
def synthetic_worker(tmp_path, monkeypatch):
    """Use the real launcher and env, swapping only the worker module for a small fixture."""
    modules = tmp_path / "modules"
    package = modules / "evaluation"
    package.mkdir(parents=True)
    (package / "__init__.py").touch()
    (package / "_worker.py").write_text(
        """import json, os, sys, time
from pathlib import Path

request = json.load(sys.stdin)
rid = request["run_id"]
root = Path(request["reports_root"])
out = root / "runs" / rid
staged = Path(os.environ["EVAL_WORKER_OUTPUT"])
keys = ("DATA_DIR", "SKIP_DOTENV", "HF_HUB_OFFLINE", "PYTHONHASHSEED")
record = {k: os.environ[k] for k in keys}
record["pid"] = os.getpid()
record["host_keys"] = sorted(k for k in os.environ if k in (
    "AUTH_PROTECT_APP_APIS", "GEMINI_API_KEY", "COHERE_API_KEY", "DATABASE_URL",
    "SUPABASE_URL", "REDIS_URL", "HTTP_PROXY", "SLM_MODEL",
))
payload = json.dumps({"retrieval_metric_version": "unique-credit-original-ranks-v2"})
(out / "manifest.json").write_text(payload)
rows = [payload, payload]
if rid == "short":
    rows.pop()
elif rid == "extra":
    rows.append(payload)
elif rid == "late-absent":
    rows[-1] = "{}"
elif rid in ("late-unknown", "late-conflict"):
    label = "bogus" if rid == "late-unknown" else "occurrence-credit-v1"
    rows[-1] = json.dumps({"retrieval_metric_version": label})
elif rid == "bad-json":
    rows[-1] = "{"
elif rid == "bad-shape":
    rows[-1] = "[]"
if rid != "missing-file":
    (out / "retrieval.jsonl").write_text(chr(10).join(rows) + chr(10))
for name in ("aggregate.json", "aggregate_metrics.json"):
    (staged / name).write_text(json.dumps({**json.loads(payload), "n_queries": 2}))
(out / "started.json").write_text(json.dumps(record))
if rid.startswith("simultaneous") or rid == "terminate":
    deadline = time.monotonic() + 5
    while not (root / "release").exists() and time.monotonic() < deadline:
        time.sleep(0.01)
    if not (root / "release").exists():
        sys.exit(3)
if rid == "timeout":
    time.sleep(30)
if rid == "crash":
    os._exit(7)
if rid != "incomplete":
    (staged / ".worker-completion.json").write_text(json.dumps({"n_questions": 2, "n_completed": 2}))
"""
    )
    original = process_isolation.worker_environment

    def env(workdir, seed):
        return {**original(workdir, seed), "PYTHONPATH": str(modules)}

    monkeypatch.setattr(process_isolation, "worker_environment", env)


def _wait_for_records(root, names):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            return [json.loads((root / "runs" / name / "started.json").read_text()) for name in names]
        except (FileNotFoundError, json.JSONDecodeError):
            time.sleep(0.01)
    pytest.fail("did not observe both distinct workers")


def test_parent_serving_config_and_two_evaluations_remain_independent(
    tmp_path, config, synthetic_worker, monkeypatch,
):
    second = tmp_path / "second.yaml"
    second.write_text(config.read_text().replace("233", "234"))
    values = {
        "AUTH_PROTECT_APP_APIS": "true", "GEMINI_API_KEY": "synthetic",
        "COHERE_API_KEY": "synthetic", "DATABASE_URL": "synthetic",
        "SUPABASE_URL": "synthetic", "REDIS_URL": "synthetic",
        "HTTP_PROXY": "synthetic", "SLM_MODEL": "synthetic",
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    root = tmp_path / "reports"
    names = ["simultaneous-one", "simultaneous-two"]
    before = {key: os.environ[key] for key in values}
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(runner.run, cfg, tmp_path, root, run_id=rid)
                   for cfg, rid in zip((config, second), names)]
        try:
            records = _wait_for_records(root, names)
            # Both workers are waiting: the serving-side fixture still sees its own config.
            assert {key: os.environ[key] for key in values} == before
            assert all(not list((root / "runs" / rid).glob("aggregate*.json")) for rid in names)
        finally:
            (root / "release").touch()
        paths = [future.result(timeout=5) for future in futures]
    assert {key: os.environ[key] for key in values} == before
    assert len({record["pid"] for record in records} | {os.getpid()}) == 3
    assert len({record["DATA_DIR"] for record in records}) == 2
    assert [record["PYTHONHASHSEED"] for record in records] == ["233", "234"]
    assert all(record["host_keys"] == [] and record["SKIP_DOTENV"] == "1" for record in records)
    assert all(record["HF_HUB_OFFLINE"] == "1" and not Path(record["DATA_DIR"]).exists()
               for record in records)
    for path in paths:
        status = json.loads((path / "run_status.json").read_text())
        assert status["status"] == "SUCCESS" and status["n_completed"] == 2
        for name in ("aggregate.json", "aggregate_metrics.json"):
            assert json.loads((path / name).read_text())["n_queries"] == 2


@pytest.mark.parametrize("rid", ["crash", "timeout", "incomplete", "short", "extra",
                                 "late-absent", "late-unknown", "late-conflict", "bad-json",
                                 "bad-shape", "missing-file"])
def test_abnormal_worker_exit_never_leaves_official_metrics(tmp_path, config, synthetic_worker, rid):
    root = tmp_path / "reports"
    expected = "timed out" if rid == "timeout" else "worker"
    with pytest.raises(process_isolation.EvaluationWorkerError, match=expected):
        runner.run(config, tmp_path, root, run_id=rid, timeout=0.5 if rid == "timeout" else 5)
    out = root / "runs" / rid
    assert json.loads((out / "run_status.json").read_text())["status"] == "FAILED"
    assert not list(out.glob("aggregate*.json"))
    assert not list(out.glob(".runtime-*"))
    if os.name == "posix":
        pid = json.loads((out / "started.json").read_text())["pid"]
        with pytest.raises(ProcessLookupError):
            os.kill(pid, 0)


@pytest.mark.skipif(os.name != "posix", reason="POSIX signal and PID assertions")
def test_cli_sigterm_reaps_worker_and_does_not_publish(tmp_path, config, synthetic_worker):
    root = tmp_path / "reports"
    fixture_path = tmp_path / "modules"
    script = """
from evaluation import process_isolation, runner
import os
original = process_isolation.worker_environment
process_isolation.worker_environment = lambda tmp, seed: {
    **original(tmp, seed), "PYTHONPATH": os.environ["WORKER_FIXTURES"],
}
raise SystemExit(runner._cli())
"""
    with subprocess.Popen(
        [sys.executable, "-c", script, "run", "--config", str(config), "--dataset", str(tmp_path),
         "--reports-root", str(root), "--run-id", "terminate"],
        env={**os.environ, "WORKER_FIXTURES": str(fixture_path)},
    ) as supervisor:
        try:
            pid = _wait_for_records(root, ["terminate"])[0]["pid"]
            supervisor.send_signal(signal.SIGTERM)
            assert supervisor.wait(timeout=5) == 143
        finally:
            if supervisor.poll() is None:
                supervisor.kill()
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    out = root / "runs" / "terminate"
    assert not list(out.glob("aggregate*.json"))
    assert not list(out.glob(".runtime-*"))
    assert json.loads((out / "run_status.json").read_text())["status"] == "FAILED"


def test_actual_cli_loads_real_worker_and_rejects_missing_index(tmp_path, config, monkeypatch):
    source = Path(runner.__file__).resolve().parents[1]
    env = {**os.environ, "PYTHONPATH": str(source), "OLLAMA_HOST": "http://127.0.0.1:11434"}
    reports = tmp_path / "reports"
    result = subprocess.run(
        [sys.executable, "-m", "evaluation.runner", "run", "--config", str(config),
         "--dataset", str(tmp_path), "--reports-root", str(reports), "--run-id", "real-worker",
         "--index-dir", str(tmp_path / "missing-index")],
        env=env, capture_output=True, text=True, timeout=15,
    )
    assert result.returncode == 2, result.stderr
    root = reports / "runs" / "real-worker"
    outcome = json.loads((root / "run_status.json").read_text())
    assert outcome["status"] == "INVALID"
    assert outcome["reason"] == "frozen representation index cannot be copied"
    assert not list(root.glob(".runtime-*"))


def test_hosted_provider_and_paid_flag_refused_without_a_worker(tmp_path, config, monkeypatch):
    monkeypatch.setenv("OLLAMA_HOST", "http://example.invalid:11434")
    root = tmp_path / "reports"
    called = []
    monkeypatch.setattr(process_isolation, "_wait_worker", lambda *a: called.append(True))
    with pytest.raises(runner.PreflightError, match="loopback"):
        runner.run(config, tmp_path, root, run_id="hosted")
    with pytest.raises(runner.PreflightError, match="local providers only"):
        runner.run(config, tmp_path, root, run_id="paid", allow_paid_provider=True)
    assert called == []


def test_worker_copies_manifested_index_without_touching_input(tmp_path):
    source = tmp_path / "frozen"
    target = tmp_path / "private"
    source.mkdir()
    (source / "index.json").write_text("frozen")
    (source / "unrelated.txt").write_text("do not copy")
    (source / "evaluation_index_manifest.json").write_text(
        json.dumps({"files": {"index.json": "fixture-digest"}}),
    )
    runner._copy_frozen_index(source, target)
    assert not (target / "unrelated.txt").exists()
    assert (target / "index.json").read_text() == "frozen"
    (target / "index.json").write_text("only the worker sees this")
    assert (source / "index.json").read_text() == "frozen"


def test_run_status_is_replaced_as_a_complete_commit_marker(tmp_path, monkeypatch):
    from evaluation.status import RunStatus, write_status

    marker = tmp_path / "run_status.json"
    write_status(tmp_path, RunStatus.NOT_RUN, reason="worker pending")
    replace = Path.replace
    observed = []

    def observe_swap(stage, target):
        if target == marker:
            assert stage.parent == marker.parent and stage != marker
            observed.append((
                json.loads(marker.read_text())["status"],
                json.loads(stage.read_text())["status"],
            ))
        return replace(stage, target)

    monkeypatch.setattr(Path, "replace", observe_swap)
    write_status(tmp_path, RunStatus.SUCCESS, n_questions=1, n_completed=1)
    assert observed == [("NOT_RUN", "SUCCESS")]
    assert list(tmp_path.iterdir()) == [marker]


@pytest.mark.skipif(os.name != "posix", reason="POSIX process-group cleanup")
@pytest.mark.parametrize("exit_code", [0, 7])
def test_worker_self_exit_terminates_owned_descendant(tmp_path, exit_code):
    import fcntl

    package = tmp_path / "evaluation"
    package.mkdir()
    (package / "__init__.py").touch()
    (package / "_worker.py").write_text(
        '''import json, subprocess, sys, time
from pathlib import Path

request = json.load(sys.stdin)
lease = Path(request["lease"])
ready = Path(request["ready"])
idle = """
import fcntl, sys, time
from pathlib import Path
with open(sys.argv[1], "r+") as lease:
    fcntl.flock(lease, fcntl.LOCK_EX)
    Path(sys.argv[2]).touch()
    time.sleep(2)
"""
subprocess.Popen([sys.executable, "-c", idle, str(lease), str(ready)])
deadline = time.monotonic() + 2
while not ready.exists() and time.monotonic() < deadline:
    time.sleep(0.01)
if not ready.exists():
    sys.exit(11)
sys.exit(request["exit_code"])
''',
        encoding="utf-8",
    )
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    lease, ready = tmp_path / "lease", tmp_path / "ready"
    lease.touch()
    env = {**process_isolation.worker_environment(runtime, 233), "PYTHONPATH": str(tmp_path)}

    rc = process_isolation._wait_worker(
        {"lease": str(lease), "ready": str(ready), "exit_code": exit_code}, env, timeout=3
    )

    assert rc == exit_code
    assert ready.exists(), "the harmless descendant acquired the lease"
    deadline = time.monotonic() + 1
    with lease.open("r+") as handle:
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break  # OS released the descendant's lease; no reusable PID assertion.
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    pytest.fail("owned descendant did not stop after its worker exited")
                time.sleep(0.01)


@pytest.mark.parametrize("label", [None, "unknown", "occurrence-credit-v1"])
def test_promotion_rejects_unverified_second_aggregate(tmp_path, label):
    stage = tmp_path / "stage"
    stage.mkdir()
    version = {"retrieval_metric_version": "unique-credit-original-ranks-v2"}
    (tmp_path / "manifest.json").write_text(json.dumps(version))
    (tmp_path / "retrieval.jsonl").write_text(json.dumps(version) + "\n")
    (stage / "aggregate.json").write_text(json.dumps({**version, "n_queries": 1}))
    (stage / "aggregate_metrics.json").write_text(json.dumps(
        {"n_queries": 1, **({"retrieval_metric_version": label} if label else {})}))
    (stage / process_isolation.WORKER_COMPLETION).write_text('{"n_questions":1,"n_completed":1}')
    with pytest.raises(process_isolation.EvaluationWorkerError):
        process_isolation._promote_outputs(tmp_path, stage)
    assert not list(tmp_path.glob("aggregate*.json"))
    assert json.loads((tmp_path / "run_status.json").read_text())["status"] != "SUCCESS"
