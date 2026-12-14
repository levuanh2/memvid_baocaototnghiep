from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from evaluation.dataset import load_jsonl
from evaluation.metrics import validate_retrieval_metric_version


def aggregate(reports_root: Path) -> Path:
    root = Path(reports_root)
    result_dir = root / "results"
    result_dir.mkdir(parents=True, exist_ok=True)
    retrieval, qa, ablations, aggregate_metrics = [], [], [], {}
    bo_qua: list[str] = []
    for run_dir in sorted((root / "runs").glob("*")):
        if not run_dir.is_dir() or not (run_dir / "manifest.json").exists():
            continue
        status_path = run_dir / "run_status.json"
        if status_path.exists():
            status = json.loads(status_path.read_text(encoding="utf-8")).get("status")
            if status != "SUCCESS":
                bo_qua.append(f"{run_dir.name} (status {status})")
                continue
        else:
            # Legacy archives predate run_status. Exclude any trace with an adapter error.
            trace_path = run_dir / "per_query.jsonl"
            if trace_path.exists() and any(row.get("error") for row in load_jsonl(trace_path)):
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
        manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
        experiment = manifest["config"]["experiment_id"]
        metric_version = manifest.get("retrieval_metric_version")
        if "retrieval_metric_version" in manifest:
            validate_retrieval_metric_version(metric_version)
        artifacts = {}
        verified = metric_version is not None
        for name in ("aggregate.json", "aggregate_metrics.json"):
            path = run_dir / name
            payload = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
            if "retrieval_metric_version" not in payload:
                verified = False
            elif validate_retrieval_metric_version(payload["retrieval_metric_version"]) != metric_version:
                raise ValueError(f"run {run_dir.name}: aggregate metric version does not match its manifest")
            artifacts[name] = payload
        for row in load_jsonl(run_dir / "retrieval.jsonl"):
            if row.get("retrieval_metric_version", metric_version) != metric_version:
                raise ValueError(
                    f"run {run_dir.name}: retrieval row metric version does not match its manifest"
                )
            if not verified:
                continue
            retrieval.append({
                **row, "run_id": run_dir.name, "experiment_id": experiment,
                "retrieval_metric_version": metric_version,
            })
        if not verified:
            bo_qua.append(f"{run_dir.name} (unverified aggregate metric version)")
            continue
        for row in load_jsonl(run_dir / "qa.jsonl"):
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
    return result_dir


if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("reports_root", type=Path, nargs="?", default=Path("reports/evaluation"))
    print(aggregate(p.parse_args().reports_root))
