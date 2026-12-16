import csv
import json
import math
from itertools import combinations, product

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
    assert result["retrieval_metric_version"] is None
    assert result["macro_f1@6"] == pytest.approx(2 / 7)


def test_export_marks_old_and_new_versions_without_rewriting_runs(tmp_path):
    from evaluation.aggregate import aggregate
    originals = {}
    for name, version in [("legacy", None), ("v1", LEGACY_RETRIEVAL_METRIC_VERSION), ("v2", RETRIEVAL_METRIC_VERSION)]:
        root = tmp_path / "runs" / name
        root.mkdir(parents=True)
        manifest = {"config": {"experiment_id": "same_R1"}}
        if version:
            manifest["retrieval_metric_version"] = version
        (root / "manifest.json").write_text(json.dumps(manifest))
        (root / "run_status.json").write_text(json.dumps({"status": "SUCCESS", "n_questions": 1, "n_completed": 1, "n_errors": 0}))
        (root / "retrieval.jsonl").write_text(json.dumps({"query_id": "q1", "recall@3": 3 if name == "legacy" else 1,
                                                         **({"retrieval_metric_version": version} if version else {})}) + "\n")
        (root / "qa.jsonl").write_text('{"query_id":"q1"}\n')
        for artifact in ("aggregate.json", "aggregate_metrics.json"):
            (root / artifact).write_text(json.dumps({"n_queries": 1, "retrieval_metric_version": version} if version else {}))
        for path in root.iterdir():
            originals[path] = path.read_bytes()
    result = aggregate(tmp_path)
    with (result / "retrieval_results.csv").open() as handle:
        rows = list(csv.DictReader(handle))
    expected = {"v1": LEGACY_RETRIEVAL_METRIC_VERSION, "v2": RETRIEVAL_METRIC_VERSION}
    assert {r["run_id"]: r["retrieval_metric_version"] for r in rows} == expected
    with (result / "ablation_results.csv").open() as handle:
        assert {r["run_id"]: r["retrieval_metric_version"] for r in csv.DictReader(handle)} == expected
    aggregates = json.loads((result / "aggregate_metrics.json").read_text())
    assert {run_id: row["retrieval_metric_version"] for run_id, row in aggregates.items()} == expected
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



def test_v2_metrics_match_rank_oracle_over_small_rankings():
    ids = range(3)
    gold_sets = [set(gold) for n in range(4) for gold in combinations(ids, n)]
    for size in range(5):
        for ranking in product(ids, repeat=size):
            for gold in gold_sets:
                for k in range(6):
                    top = ranking[:k]
                    positions = sorted(top.index(doc) + 1 for doc in gold if doc in top)
                    dcg = math.fsum(1 / math.log2(rank + 1) for rank in positions)
                    idcg = math.fsum(1 / math.log2(rank + 1)
                                     for rank in range(1, min(k, len(gold)) + 1))
                    result = retrieval_metrics(list(ranking), gold, k)
                    assert result[f"precision@{k}"] == (len(positions) / k if k else 0)
                    assert result[f"recall@{k}"] == (len(positions) / len(gold) if gold else 0)
                    assert result["mrr"] == (1 / positions[0] if positions else 0)
                    assert result[f"ndcg@{k}"] == pytest.approx(dcg / idcg if idcg else 0)
                    assert result["n_relevant"] == len(gold)
                    assert all(0 <= score <= 1 for name, score in result.items()
                               if name != "n_relevant")


@pytest.mark.parametrize("manifest_version,row_version", [
    (RETRIEVAL_METRIC_VERSION, LEGACY_RETRIEVAL_METRIC_VERSION),
    (None, RETRIEVAL_METRIC_VERSION),
    ("unknown", "unknown"),
])
def test_aggregate_refuses_conflicting_run_versions(tmp_path, manifest_version, row_version):
    from evaluation.aggregate import aggregate

    root = tmp_path / "runs" / "mixed"
    root.mkdir(parents=True)
    manifest = {"config": {"experiment_id": "fixture_R1"}}
    if manifest_version is not None:
        manifest["retrieval_metric_version"] = manifest_version
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (root / "run_status.json").write_text('{"status":"SUCCESS","n_questions":1,"n_completed":1,"n_errors":0}', encoding="utf-8")
    (root / "retrieval.jsonl").write_text(
        json.dumps({"query_id": "q1", "retrieval_metric_version": row_version}) + "\n",
        encoding="utf-8",
    )
    (root / "qa.jsonl").write_text('{"query_id":"q1","answer":"fixture"}\n', encoding="utf-8")
    for name in ("aggregate.json", "aggregate_metrics.json"):
        (root / name).write_text(json.dumps({"n_queries": 1, "retrieval_metric_version": manifest_version}))
    out = aggregate(tmp_path)
    assert not list(csv.DictReader((out / "retrieval_results.csv").read_text().splitlines()))


def test_f1_checks_no_gold_row_version_without_scoring_it(tmp_path):
    from evaluation.scripts.f1_at_k import summarize_csv

    path = tmp_path / "fixture.csv"
    path.write_text(
        "experiment_id,run_id,n_relevant,precision@6,recall@6,retrieval_metric_version\n"
        f"fixture_R1,run,1,0.5,1,{RETRIEVAL_METRIC_VERSION}\n"
        f"fixture_R1,run,0,,,{RETRIEVAL_METRIC_VERSION}\n",
        encoding="utf-8",
    )
    result, = summarize_csv(path, samples=10)
    assert result["n_scored"] == 1
    assert result["macro_f1@6"] == pytest.approx(2 / 3)
    path.write_text(path.read_text(encoding="utf-8")
                    + f"fixture_R1,run,0,,,{LEGACY_RETRIEVAL_METRIC_VERSION}\n",
                    encoding="utf-8")
    with pytest.raises(ValueError, match="mix"):
        summarize_csv(path, samples=10)


def test_f1_rejects_unknown_csv_label(tmp_path):
    from evaluation.scripts.f1_at_k import summarize_csv

    path = tmp_path / "unknown.csv"
    path.write_text("experiment_id,run_id,n_relevant,precision@6,recall@6,retrieval_metric_version\n"
                    "fixture_R1,run,1,0.5,1,bogus\n")
    with pytest.raises(ValueError, match="unknown retrieval metric version"):
        summarize_csv(path)
