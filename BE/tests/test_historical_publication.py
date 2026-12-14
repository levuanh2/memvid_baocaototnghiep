"""Exercise both offline publication CLIs using only invented data."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from evaluation.metrics import LEGACY_RETRIEVAL_METRIC_VERSION, RETRIEVAL_METRIC_VERSION
from evaluation.publication import verify

BE = Path(__file__).resolve().parents[1]


def hashes(folder):
    return {p.relative_to(folder): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in folder.rglob("*") if p.is_file()}


@pytest.fixture
def archive(tmp_path):
    for name, version in [("old", None), ("new", RETRIEVAL_METRIC_VERSION)]:
        run = tmp_path / "runs" / name
        run.mkdir(parents=True)
        metadata = {"retrieval_metric_version": version} if version else {}
        for file, data in {
            "manifest.json": {"config": {"experiment_id": name}, **metadata},
            "retrieval.jsonl": {"query_id": "q", "recall@2": 0.5, **metadata},
            "qa.jsonl": {"query_id": "q"},
            "aggregate_metrics.json": {"recall@2": {"mean": 0.25}},
        }.items():
            (run / file).write_text(json.dumps(data) + "\n")
    (tmp_path / "queries.jsonl").write_text('{"query_id":"q","gold_evidence_chunk_ids":[1]}\n')
    results = tmp_path / "results"
    results.mkdir()
    (results / "aggregate_metrics.json").write_bytes(b"historical\r\n")
    return tmp_path


def command(root, kind, version):
    if kind == "recalculate":
        args = ["scripts.tinh_lai_aggregate", "--ghi", "--reports-root", str(root),
                "--dataset", str(root)]
    else:
        args = ["evaluation.aggregate", str(root)]
    return [sys.executable, "-m", *args, "--version", version]


@pytest.mark.parametrize("kind", ["aggregate", "recalculate"])
def test_cli_publication(archive, kind):
    before = hashes(archive)
    cmd = command(archive, kind, "v1")
    workers = [subprocess.Popen(cmd, cwd=BE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True) for _ in range(2)]
    outputs = [worker.communicate(timeout=20) for worker in workers]
    assert sorted(w.returncode for w in workers) == [0, 1], outputs
    winner = next(out for worker, (out, _) in zip(workers, outputs) if worker.returncode == 0)
    assert any("FileExistsError" in err for _, err in outputs)
    receipt = winner.split("sha256=")[1].split()[0]
    final = archive / "publications" / kind / "v1"
    verify(final, receipt)
    manifest = json.loads((final / "publication.json").read_bytes())
    assert manifest["metric_identity"]["old"] == {"effective": LEGACY_RETRIEVAL_METRIC_VERSION,
                                                   "recorded": None}
    assert manifest["metric_identity"]["new"]["recorded"] == RETRIEVAL_METRIC_VERSION
    for path, digest in before.items():
        if path.parts[0] == "runs" and path.name != "qa.jsonl":
            assert manifest["sources"][str(archive / path)] == digest
    if kind == "recalculate":
        agg = json.loads((final / "new/aggregate_metrics.json").read_bytes())
        assert agg["recall@2"]["mean"] == 0.5 and "retrieval_metric_version" not in agg
        assert "retrieval_metric_version" not in (final / "old/retrieval.jsonl").read_text()
    published = hashes(final)
    retry = subprocess.run(command(archive, kind, "v2"), cwd=BE, capture_output=True)
    assert retry.returncode == 0, retry.stderr
    assert hashes(final) == published
    now = hashes(archive)
    assert {p: now[p] for p in before} == before
    artifact = final / next(iter(manifest["outputs"]))
    artifact.write_bytes(b"changed")
    with pytest.raises(ValueError, match="artifact digest"):
        verify(final, receipt)
    (final / "publication.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="manifest digest"):
        verify(final, receipt)


def test_abrupt_exit_and_retry(archive):
    code = """
import os, sys
from pathlib import Path
from evaluation.publication import Sources, publication
with publication(Path(sys.argv[1]), "aggregate", "killed", Sources()) as (stage, _):
    (stage / "partial").write_bytes(b"incomplete")
    os._exit(19)
"""
    killed = subprocess.run([sys.executable, "-c", code, str(archive)], cwd=BE)
    assert killed.returncode == 19
    parent = archive / "publications/aggregate"
    assert not (parent / "killed").exists()
    assert subprocess.run(command(archive, "aggregate", "killed"), cwd=BE).returncode != 0
    assert subprocess.run(command(archive, "aggregate", "fresh"), cwd=BE).returncode == 0


def test_invalid_input_after_first_run(archive):
    (archive / "runs/old/retrieval.jsonl").write_bytes(b"invalid")
    before = hashes(archive / "runs")
    result = subprocess.run(command(archive, "recalculate", "broken"), cwd=BE)
    assert result.returncode != 0
    assert not (archive / "publications/recalculate/broken").exists()
    assert hashes(archive / "runs") == before
