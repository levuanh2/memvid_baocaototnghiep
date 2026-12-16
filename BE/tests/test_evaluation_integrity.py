"""Regression gates for evaluation run validity and reproducible F1@K."""
from __future__ import annotations

import csv
import json
import sys
import types
from pathlib import Path

import pytest


def _fixture(tmp_path: Path, monkeypatch, *, fail: bool, no_gold: bool = False, version="unique-credit-original-ranks-v2"):
    from evaluation import runner
    from evaluation import reproducibility

    dataset = tmp_path / "dataset"
    dataset.mkdir()
    (dataset / "dataset_manifest.json").write_text(json.dumps({"status": "frozen"}), encoding="utf-8")
    q = {"query_id": "q1", "query": "safe question", "split": "test",
         "gold_evidence_chunk_ids": [] if no_gold else [1]}
    (dataset / "queries.jsonl").write_text(json.dumps(q) + "\n", encoding="utf-8")
    index = tmp_path / "index"
    index.mkdir()
    config = tmp_path / "config.yaml"
    config.write_text("\n".join([
        "schema_version: memvid-evaluation-config-v1", "experiment_id: E0_bm25_R1",
        "split: test", f"index_dir: {index.as_posix()}", "representation_id: R1",
        "retrieval: {mode: bm25, candidate_k: 2, top_k: 2}",
        "rerank: {enabled: false, top_n: 1}", "nli: {enabled: false}",
        "crag: {enabled: false}", "memory_tree: {enabled: false}",
        "cache: {semantic_answer: false, retrieval: false}", "hitl: {enabled: false}",
    ]), encoding="utf-8")

    class Adapter:
        def __init__(self, index_dir):
            self.index_dir = index_dir

    class Pipeline:
        def __init__(self, adapter):
            pass

        def run(self, query, cfg, trace):
            if fail:
                raise RuntimeError("adapter exploded; document text must not be logged")
            trace.final_evidence_ids = [1, 1]
            trace.system_answer = "no evidence"
            return trace

    monkeypatch.setitem(sys.modules, "evaluation.adapters", types.SimpleNamespace(
        EvaluationPipeline=Pipeline, ProductionEvaluationAdapter=Adapter))
    monkeypatch.setattr(runner, "run", runner._run_worker)  # injected in-process worker fixture
    monkeypatch.setattr(runner, "check_preflight", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(reproducibility, "run_manifest", lambda **k: {"config": k["config"], "retrieval_metric_version": version})
    return runner, config, dataset, tmp_path / "reports"


def test_adapter_exception_invalid_no_official_aggregate(tmp_path, monkeypatch):
    runner, config, dataset, reports = _fixture(tmp_path, monkeypatch, fail=True)
    assert runner.main(["run", "--config", str(config), "--dataset", str(dataset),
                        "--reports-root", str(reports), "--run-id", "bad"]) != 0
    run = reports / "runs" / "bad"
    assert json.loads((run / "run_status.json").read_text())["status"] == "INVALID"
    summary = json.loads((run / "error_summary.json").read_text())
    assert summary["n_errors"] == 1 and summary["errors"][0]["question_id"] == "q1"
    assert "document text" not in json.dumps(summary)
    assert not (run / "aggregate.json").exists()
    assert not (run / "aggregate_metrics.json").exists()
    assert not (run / "retrieval.jsonl").exists()


def test_unanswerable_is_not_system_error(tmp_path, monkeypatch):
    runner, config, dataset, reports = _fixture(tmp_path, monkeypatch, fail=False, no_gold=True)
    assert runner.main(["run", "--config", str(config), "--dataset", str(dataset),
                        "--reports-root", str(reports), "--run-id", "good"]) == 0
    run = reports / "runs" / "good"
    assert json.loads((run / "run_status.json").read_text())["status"] == "SUCCESS"
    assert json.loads((run / "aggregate.json").read_text())["n_no_gold"] == 1
    assert not (run / "error_summary.json").exists()


@pytest.mark.parametrize("version,recall", [
    ("occurrence-credit-v1", 2), ("unique-credit-original-ranks-v2", 1),
])
def test_cli_records_executed_metric(tmp_path, monkeypatch, version, recall):
    runner, config, dataset, reports = _fixture(tmp_path, monkeypatch, fail=False, version=version)
    assert runner.main(["run", "--config", str(config), "--dataset", str(dataset),
                        "--reports-root", str(reports), "--run-id", "fixture"]) == 0
    run = reports / "runs" / "fixture"
    aggregate = json.loads((run / "aggregate.json").read_text())
    assert aggregate == json.loads((run / "aggregate_metrics.json").read_text())
    from evaluation.aggregate import aggregate as export
    published = export(reports)
    assert set(json.loads((published / "aggregate_metrics.json").read_bytes())) == {"fixture"}
    assert aggregate["retrieval_metric_version"] == version
    row = json.loads((run / "retrieval.jsonl").read_text())
    assert row["retrieval_metric_version"] == version
    assert row["recall@2"] == recall


def test_missing_module_stops_before_question_one(tmp_path):
    from evaluation.preflight import PreflightError, check_dependencies

    with pytest.raises(PreflightError) as exc:
        check_dependencies(probe=lambda name: name != "langchain_classic")
    assert exc.value.status == "NOT_RUN"
    assert "langchain_classic" in str(exc.value)


def test_runner_preflight_failure_never_starts_adapter(tmp_path, monkeypatch):
    from evaluation.preflight import PreflightError

    runner, config, dataset, reports = _fixture(tmp_path, monkeypatch, fail=False)
    monkeypatch.setattr(runner, "check_preflight", lambda *a, **k: (_ for _ in ()).throw(
        PreflightError("NOT_RUN", "missing langchain_classic")))
    assert runner.main(["run", "--config", str(config), "--dataset", str(dataset),
                        "--reports-root", str(reports), "--run-id", "preflight"]) != 0
    run = reports / "runs" / "preflight"
    assert json.loads((run / "run_status.json").read_text())["status"] == "NOT_RUN"
    assert not (run / "per_query.jsonl").exists()
    assert not (run / "aggregate.json").exists()


def test_paid_provider_refused_by_default():
    from evaluation.preflight import PreflightError, check_provider

    with pytest.raises(PreflightError) as exc:
        check_provider({"FPT_AI_API_KEY": "dummy", "FPT_AI_CHAT_MODEL": "gpt-oss-120b"},
                       generator_model="gpt-oss-120b", allow_paid_provider=False)
    assert exc.value.status == "NOT_RUN"


def test_dataset_hash_mismatch_is_invalid(tmp_path):
    from evaluation.preflight import PreflightError, check_dataset_hashes

    (tmp_path / "queries.jsonl").write_text('{"query_id":"q1","split":"test"}\n', encoding="utf-8")
    (tmp_path / "dataset_manifest.json").write_text(json.dumps({
        "status": "frozen", "dataset_hash": "wrong", "split_hash": "wrong",
        "annotation_hash": "wrong", "corpus_hash": "corpus"}), encoding="utf-8")
    with pytest.raises(PreflightError) as exc:
        check_dataset_hashes(tmp_path)
    assert exc.value.status == "INVALID"


def test_f1_macro_and_aggregate_harmonic_are_distinct(tmp_path):
    from evaluation.scripts.f1_at_k import summarize_csv

    csv_path = tmp_path / "retrieval.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["experiment_id", "run_id", "query_id",
                                                        "n_relevant", "precision@6", "recall@6"])
        writer.writeheader()
        writer.writerows([
            {"experiment_id": "E0_bm25_R1", "run_id": "one", "query_id": "a",
             "n_relevant": 1, "precision@6": 1, "recall@6": 0},
            {"experiment_id": "E0_bm25_R1", "run_id": "one", "query_id": "b",
             "n_relevant": 1, "precision@6": 1, "recall@6": 1},
            {"experiment_id": "E0_bm25_R2", "run_id": "skip", "query_id": "c",
             "n_relevant": 1, "precision@6": 0, "recall@6": 0},
        ])
    out = summarize_csv(csv_path, samples=2000)
    row = out[0]
    assert row["n_scored"] == 2
    assert row["macro_f1@6"] == pytest.approx(0.5)
    assert row["harmonic_of_means@6"] == pytest.approx(2 / 3)


def test_archived_r1_f1_frequency_fixture(tmp_path):
    """Compact P/R frequencies copied from the 25 scored rows per archived arm."""
    from evaluation.scripts.f1_at_k import summarize_csv

    a, b, c, d, e, f = (1 / 6, 1 / 3, 1 / 2, 2 / 3, 3 / 7, 4 / 7)
    frequencies = {
        "E0_bm25_R1": [(a, 1, 16), (0, 0, 2), (a, .5, 3), (b, 1, 3), (c, e, 1)],
        "E1_faiss_R1": [(a, 1, 13), (a, .5, 4), (0, 0, 5), (b, 1, 2), (c, e, 1)],
        "E2_hybrid_R1": [(a, 1, 15), (a, .5, 4), (0, 0, 3), (b, 1, 2), (d, f, 1)],
        "E3_rerank_R1": [(a, 1, 17), (a, .5, 2), (b, 1, 4), (d, f, 1), (0, 0, 1)],
    }
    expected = {"E0_bm25_R1": 0.291319, "E1_faiss_R1": 0.247033,
                "E2_hybrid_R1": 0.276044, "E3_rerank_R1": 0.318901}
    csv_path = tmp_path / "r1.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["experiment_id", "run_id", "query_id",
                                                       "n_relevant", "precision@6", "recall@6"])
        writer.writeheader()
        for experiment, groups in frequencies.items():
            for p, r, count in groups:
                for _ in range(count):
                    writer.writerow({"experiment_id": experiment, "run_id": "fixture",
                                     "query_id": f"q{handle.tell()}", "n_relevant": 1,
                                     "precision@6": p, "recall@6": r})
    actual = {row["experiment_id"]: row for row in summarize_csv(csv_path)}
    for experiment, value in expected.items():
        assert actual[experiment]["n_scored"] == 25
        assert actual[experiment]["macro_f1@6"] == pytest.approx(value, abs=5e-7)


def test_run_manifest_labels_frozen_hash_separately(tmp_path, monkeypatch):
    from evaluation import reproducibility

    dataset = tmp_path / "dataset"
    dataset.mkdir()
    (dataset / "dataset_manifest.json").write_text(json.dumps({"dataset_hash": "frozen123"}), encoding="utf-8")
    (dataset / "queries.jsonl").write_text('{"query_id":"q1"}\n', encoding="utf-8")
    monkeypatch.setattr(reproducibility, "git_snapshot", lambda: {})
    manifest = reproducibility.run_manifest(config={}, dataset_dir=dataset, index_dir=tmp_path)
    assert manifest["dataset_hash"] == "frozen123"
    assert manifest["dataset_content_hash"] != "frozen123"
    assert manifest["dataset_hash_algorithm"] == "freeze_dataset_jsonl_v1"


def test_results_aggregator_excludes_invalid_run(tmp_path, monkeypatch):
    from evaluation.aggregate import aggregate

    runner, config, dataset, reports = _fixture(tmp_path, monkeypatch, fail=True)
    assert runner.main(["run", "--config", str(config), "--dataset", str(dataset),
                        "--reports-root", str(reports), "--run-id", "invalid"]) != 0
    results = aggregate(reports)
    assert "invalid" not in json.loads((results / "aggregate_metrics.json").read_text())
    assert "q1" not in (results / "retrieval_results.csv").read_text()


# ---- review agy (97787042) -----------------------------------------------------

@pytest.mark.parametrize("env", [
    {"COHERE_API_KEY": "dummy"},
    {"RERANK_BACKEND": "fpt"},
    {"RERANK_BACKEND": "cohere"},
    {"LLM_GATEWAY_ADDR": "localhost:50051"},
])
def test_paid_rerank_and_gateway_refused(env):
    """P2-1a: no chat key, but production code would still call a paid reranker or
    route through the gateway."""
    from evaluation.preflight import PreflightError, check_provider

    with pytest.raises(PreflightError) as exc:
        check_provider(env, generator_model="qwen2.5:7b", allow_paid_provider=False)
    assert exc.value.status == "NOT_RUN"


def test_rerank_backend_pinned_to_local_cross_encoder(monkeypatch):
    from evaluation import runner

    monkeypatch.setenv("RERANK_BACKEND", "cohere")
    cfg = {"cache": {"semantic_answer": False}, "index_dir": ".", "rerank": {"enabled": True}}
    monkeypatch.setattr(runner.EvaluationControls, "apply_before_production_imports", lambda self: None)
    runner._set_yaml_environment(cfg)
    import os
    assert os.environ["RERANK_BACKEND"] == "cross_encoder"


def test_provider_checked_before_index_identity(tmp_path, monkeypatch):
    """P2-1b: a paid key must surface as NOT_RUN before the identity check imports
    production code (which would report a misleading INVALID)."""
    from evaluation import preflight

    order = []
    monkeypatch.setattr(preflight, "check_dependencies", lambda: None)
    monkeypatch.setattr(preflight, "check_python_version", lambda: None)
    monkeypatch.setattr(preflight, "check_dataset_hashes", lambda d: {})
    monkeypatch.setattr(preflight, "validate_dataset", lambda d: None)
    monkeypatch.setattr(preflight, "check_local_models", lambda c, i: None)
    monkeypatch.setattr(preflight, "check_index_identity", lambda *a: order.append("identity"))
    def provider(*a, **k):
        order.append("provider")
        raise preflight.PreflightError("NOT_RUN", "paid")
    monkeypatch.setattr(preflight, "check_provider", provider)
    (tmp_path / "evaluation_index_manifest.json").write_text('{"representation": {}}', encoding="utf-8")
    with pytest.raises(preflight.PreflightError) as exc:
        preflight.check_preflight({}, tmp_path, tmp_path)
    assert exc.value.status == "NOT_RUN" and order == ["provider"]


def test_interruption_keeps_earlier_error_count(tmp_path, monkeypatch):
    """P2-2: q1 errors, q2 completes, q3 is interrupted: status must not say 0 errors."""
    runner, config, dataset, reports = _fixture(tmp_path, monkeypatch, fail=False)
    qs = [{"query_id": f"q{i}", "query": "safe question", "split": "test",
           "gold_evidence_chunk_ids": [1]} for i in (1, 2, 3)]
    (dataset / "queries.jsonl").write_text("".join(json.dumps(q) + "\n" for q in qs), encoding="utf-8")

    class Pipeline:
        def __init__(self, adapter):
            pass

        def run(self, query, cfg, trace):
            if trace.query_id == "q1":
                raise RuntimeError("boom")
            if trace.query_id == "q3":
                raise KeyboardInterrupt
            trace.final_evidence_ids = []
            trace.system_answer = "ok"
            return trace

    sys.modules["evaluation.adapters"].EvaluationPipeline = Pipeline
    try:
        runner.main(["run", "--config", str(config), "--dataset", str(dataset),
                     "--reports-root", str(reports), "--run-id", "intr"])
    except KeyboardInterrupt:
        pass
    run = reports / "runs" / "intr"
    status = json.loads((run / "run_status.json").read_text())
    assert status["status"] in ("PARTIAL", "INVALID") and status["n_errors"] == 1
    assert json.loads((run / "error_summary.json").read_text())["n_errors"] == 1
    assert not (run / "aggregate.json").exists()
