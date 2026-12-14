from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from evaluation.publication import Sources, publication
from evaluation.metrics import validate_retrieval_metric_version


def aggregate(reports_root: Path, version: str | None = None) -> Path:
    root = Path(reports_root)
    sources = Sources()
    with publication(root, "aggregate", version, sources) as (stage, final):
        _write_results(root, stage, sources)
    return final


def _write_results(root, result_dir, sources):
    retrieval, qa, ablations, aggregate_metrics = [], [], [], {}
    bo_qua: list[str] = []
    for run_dir in sorted((root / "runs").glob("*")):
        if not run_dir.is_dir() or not (run_dir / "manifest.json").exists():
            continue
        status_path = run_dir / "run_status.json"
        if status_path.exists():
            status = json.loads(sources.read(status_path)).get("status")
            if status != "SUCCESS":
                bo_qua.append(f"{run_dir.name} (status {status})")
                continue
        else:
            # Legacy archives predate run_status. Exclude any trace with an adapter error.
            trace_path = run_dir / "per_query.jsonl"
            if trace_path.exists() and any(row.get("error") for row in sources.rows(trace_path)):
                bo_qua.append(f"{run_dir.name} (legacy adapter error)")
                continue
        # Run DỞ DANG (bị giết giữa chừng, hết pin, Ctrl+C) thiếu retrieval.jsonl/qa.jsonl.
        # Bản cũ ném FileNotFoundError và CHẾT — kéo theo mọi run phía sau không được gộp,
        # nên báo cáo ra thiếu số mà KHÔNG BÁO GÌ. Đã thực sự xảy ra: một thí nghiệm bị
        # dừng tay làm hai thí nghiệm hoàn chỉnh sau nó biến mất khỏi bảng kết quả.
        thieu = [t for t in ("retrieval.jsonl", "qa.jsonl") if not (run_dir / t).exists()]
        if thieu:
            bo_qua.append(f"{run_dir.name} (thiếu {', '.join(thieu)})")
            continue
        manifest = json.loads(sources.read(run_dir / "manifest.json"))
        experiment = manifest["config"]["experiment_id"]
        metric_version = manifest.get("retrieval_metric_version")
        if "retrieval_metric_version" in manifest:
            validate_retrieval_metric_version(metric_version)
        artifacts = {}
        verified = metric_version is not None
        for name in ("aggregate.json", "aggregate_metrics.json"):
            path = run_dir / name
            payload = json.loads(sources.read(path)) if path.exists() else {}
            if "retrieval_metric_version" not in payload:
                verified = False
            elif validate_retrieval_metric_version(payload["retrieval_metric_version"]) != metric_version:
                raise ValueError(f"run {run_dir.name}: aggregate metric version does not match its manifest")
            artifacts[name] = payload
        if not verified:
            bo_qua.append(f"{run_dir.name} (unverified aggregate metric version)")
            continue
        run_rows = sources.rows(run_dir / "retrieval.jsonl")
        if any(row.get("retrieval_metric_version") != metric_version for row in run_rows):
            bo_qua.append(f"{run_dir.name} (unverified retrieval row metric version)")
            continue
        sources.metrics[run_dir.name] = {"recorded": metric_version}
        retrieval.extend({**row, "run_id": run_dir.name, "experiment_id": experiment}
                         for row in run_rows)
        for row in sources.rows(run_dir / "qa.jsonl"):
            qa.append({"run_id": run_dir.name, "experiment_id": experiment, **row})
        aggregate_metrics[run_dir.name] = {"experiment_id": experiment, "retrieval_metric_version": metric_version,
                                           "metrics": artifacts["aggregate_metrics.json"]}
        ablations.append({"run_id": run_dir.name, "experiment_id": experiment,
                          "retrieval_metric_version": metric_version,
                          "representation_id": manifest["config"].get("representation_id")})
    def write_csv(name, rows):
        path = result_dir / name
        fields = sorted({k for row in rows for k in row})
        with path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader(); writer.writerows(rows)
    write_csv("retrieval_results.csv", retrieval)
    write_csv("qa_results.csv", qa)
    write_csv("ablation_results.csv", ablations)
    (result_dir / "aggregate_metrics.json").write_text(json.dumps(aggregate_metrics, indent=2), encoding="utf-8")
    # Kêu ra thay vì bỏ qua im lặng: người đọc bảng phải biết có run nào không được tính.
    if bo_qua:
        print("[aggregate] BỎ QUA %d run dở dang: %s" % (len(bo_qua), "; ".join(bo_qua)))



if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("reports_root", type=Path, nargs="?", default=Path("reports/evaluation"))
    p.add_argument("--version")
    args = p.parse_args()
    print(aggregate(args.reports_root, args.version))
