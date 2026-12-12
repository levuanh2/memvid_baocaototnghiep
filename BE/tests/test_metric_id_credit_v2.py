import csv
import json
import math

import pytest

from evaluation.metrics import (LEGACY_RETRIEVAL_METRIC_VERSION, RETRIEVAL_METRIC_VERSION,
                                retrieval_metrics)


def test_duplicate_ids_get_one_document_credit_in_every_metric():
    result = retrieval_metrics([7, 7, 7], {7}, 3)
    assert result == {"precision@3": 1 / 3, "recall@3": 1., "mrr": 1., "ndcg@3": 1., "n_relevant": 1}
    p, r = result["precision@3"], result["recall@3"]
    assert 2 * p * r / (p + r) == .5


def test_duplicate_slots_do_not_compact_rank_positions():
    result = retrieval_metrics([9, 7, 7, 8], {7, 8}, 4)
    assert result["precision@4"] == .5 and result["recall@4"] == 1.
    assert result["mrr"] == .5
    assert result["ndcg@4"] == pytest.approx((1 / math.log2(3) + 1 / math.log2(5)) / (1 + 1 / math.log2(3)))


@pytest.mark.parametrize("ranked,gold,k", [([9, 7, 8], {7, 8}, 3), ([], set(), 0), ([1], {1, 2}, 6)])
def test_unique_result_lists_preserve_legacy_values(ranked, gold, k):
    assert retrieval_metrics(ranked, gold, k) == retrieval_metrics(ranked, gold, k, metric_version=LEGACY_RETRIEVAL_METRIC_VERSION)


def test_legacy_mode_reproduces_historical_duplicate_scores():
    old = retrieval_metrics([7, 7, 7], {7}, 3, metric_version=LEGACY_RETRIEVAL_METRIC_VERSION)
    assert old["recall@3"] == 3 and old["precision@3"] == 1
    assert old["ndcg@3"] > 1


def test_unknown_version_is_refused():
    with pytest.raises(ValueError, match="version"):
        retrieval_metrics([1], {1}, 1, metric_version="unknown")


def test_f1_csv_reflects_corrected_per_query_precision_recall(tmp_path):
    from evaluation.scripts.f1_at_k import summarize_csv
    path = tmp_path / "fixture.csv"
    with path.open("w", newline="") as handle:
        row = {"experiment_id": "fixture_R1", "run_id": "one", "n_relevant": 1,
               "precision@6": 1 / 6, "recall@6": 1}
        writer = csv.DictWriter(handle, fieldnames=list(row))
        writer.writeheader(); writer.writerow(row)
    result, = summarize_csv(path, samples=10)
    assert result["macro_f1@6"] == pytest.approx(2 / 7)


def test_export_marks_old_and_new_versions_without_rewriting_runs(tmp_path):
    from evaluation.aggregate import aggregate
    originals = {}
    for name, version in [("legacy", None), ("v2", RETRIEVAL_METRIC_VERSION)]:
        root = tmp_path / "runs" / name
        root.mkdir(parents=True)
        manifest = {"config": {"experiment_id": "same_R1"}}
        if version:
            manifest["retrieval_metric_version"] = version
        (root / "manifest.json").write_text(json.dumps(manifest))
        (root / "run_status.json").write_text(json.dumps({"status": "SUCCESS"}))
        (root / "retrieval.jsonl").write_text(json.dumps({"query_id": "q1", "recall@3": 3 if name == "legacy" else 1}) + "\n")
        (root / "qa.jsonl").write_text('{}\n')
        for path in root.iterdir():
            originals[path] = path.read_bytes()
    result = aggregate(tmp_path)
    with (result / "retrieval_results.csv").open() as handle:
        rows = list(csv.DictReader(handle))
    assert {r["retrieval_metric_version"] for r in rows} == {LEGACY_RETRIEVAL_METRIC_VERSION, RETRIEVAL_METRIC_VERSION}
    assert all(path.read_bytes() == value for path, value in originals.items())


def test_manifest_records_default_metric_version(tmp_path):
    from evaluation.reproducibility import run_manifest
    dataset = tmp_path / "dataset"
    index = tmp_path / "index"
    dataset.mkdir(); index.mkdir()
    (dataset / "dataset_manifest.json").write_text('{}')
    assert run_manifest(config={}, dataset_dir=dataset, index_dir=index)["retrieval_metric_version"] == RETRIEVAL_METRIC_VERSION


def test_f1_preserves_version_and_refuses_mixed_versions_within_run(tmp_path):
    from evaluation.scripts.f1_at_k import summarize_csv
    path = tmp_path / "mixed.csv"
    fields = ["experiment_id", "run_id", "n_relevant", "precision@6", "recall@6", "retrieval_metric_version"]
    rows = [{"experiment_id": "fixture_R1", "run_id": "same", "n_relevant": 1,
             "precision@6": 1 / 6, "recall@6": 1, "retrieval_metric_version": v}
            for v in (RETRIEVAL_METRIC_VERSION, LEGACY_RETRIEVAL_METRIC_VERSION)]
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader(); writer.writerows(rows[:1])
    assert summarize_csv(path, samples=10)[0]["retrieval_metric_version"] == RETRIEVAL_METRIC_VERSION
    with path.open("a", newline="") as handle:
        csv.DictWriter(handle, fieldnames=fields).writerow(rows[1])
    with pytest.raises(ValueError, match="mix"):
        summarize_csv(path, samples=10)
