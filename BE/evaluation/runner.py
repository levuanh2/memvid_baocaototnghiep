"""Controlled evaluation runner with an integrity gate before question one."""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import signal
import sys
import uuid
from pathlib import Path

import yaml

from evaluation.dataset import load_jsonl, validate_dataset
from evaluation.metrics import retrieval_metrics, summarize, bootstrap_ci, validate_retrieval_metric_version
from evaluation.preflight import PreflightError, check_preflight
from evaluation.process_isolation import DEFAULT_TIMEOUT, WORKER_COMPLETION, InvalidRunError, run_isolated
from evaluation.runtime import EvaluationControls, UNCONTROLLED_SOURCES
from evaluation.status import RunStatus, write_status


def load_config(path: Path) -> dict:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if data.get("schema_version") != "memvid-evaluation-config-v1":
        raise ValueError("unsupported evaluation config")
    return data


def _set_yaml_environment(cfg: dict) -> EvaluationControls:
    """Force flags before production imports; the host .env cannot select an arm."""
    controls = EvaluationControls(
        seed=int(cfg.get("seed", 20260811)),
        semantic_cache=bool(cfg["cache"]["semantic_answer"]),
        retrieval_cache=bool(cfg["cache"].get("retrieval", False)),
        hitl=bool(cfg.get("hitl", {}).get("enabled", False)),
    )
    controls.apply_before_production_imports()
    index_dir = Path(cfg["index_dir"])
    os.environ["INDEX_DIR"] = str(index_dir.resolve())
    os.environ["MEMORY_DIR"] = str((index_dir / "memory").resolve())
    index_manifest_path = index_dir / "evaluation_index_manifest.json"
    if index_manifest_path.is_file():
        try:
            rep = json.loads(index_manifest_path.read_text(encoding="utf-8")).get("representation") or {}
        except (OSError, ValueError, KeyError) as exc:
            raise PreflightError("INVALID", f"index manifest unreadable: {type(exc).__name__}") from exc
        if rep.get("embedding_model"):
            os.environ["EMBEDDING_MODEL_NAME"] = str(rep["embedding_model"])
        os.environ["LATE_CHUNKING"] = "1" if rep.get("late_chunking") else "0"
    os.environ["NLI_ENABLED"] = "1" if cfg.get("nli", {}).get("enabled") else "0"
    os.environ["RERANK_ENABLED"] = "1" if cfg.get("rerank", {}).get("enabled") else "0"
    if cfg.get("rerank", {}).get("enabled"):
        # The research arm is the local cross-encoder; a host RERANK_BACKEND must not
        # swap it for a paid API or silently disable it (review agy P2-1a).
        os.environ["RERANK_BACKEND"] = "cross_encoder"
    if cfg.get("nli", {}).get("model"):
        os.environ["NLI_MODEL"] = str(cfg["nli"]["model"])
    if cfg.get("rerank", {}).get("model"):
        os.environ["RERANK_MODEL"] = str(cfg["rerank"]["model"])
    if cfg.get("generator_model"):
        for key in ("SLM_MODEL", "SLM_MODEL_CHAT", "SLM_MODEL_SUMMARY", "MINDMAP_MODEL", "QUIZ_MODEL"):
            os.environ[key] = str(cfg["generator_model"])
    return controls


def run(config_path: Path, dataset_dir: Path, reports_root: Path, *, run_id: str | None = None,
        index_dir_override: Path | None = None, experiment_id_override: str | None = None,
        representation_id_override: str | None = None,
        allow_paid_provider: bool = False, pipeline: str = "legacy",
        timeout: float = DEFAULT_TIMEOUT) -> Path:
    """Start one isolated benchmark process; never change the caller's runtime flags."""
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("evaluation timeout must be a positive finite number")
    rid = run_id or uuid.uuid4().hex[:12]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", rid):
        raise ValueError("run ID must be a single safe filename component")
    reports_root = Path(reports_root)
    run_dir = reports_root.resolve() / "runs" / rid
    run_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
    write_status(run_dir, RunStatus.NOT_RUN, reason="worker pending")
    if allow_paid_provider:
        reason = "isolated evaluation supports local providers only"
        write_status(run_dir, RunStatus.NOT_RUN, reason=reason)
        raise PreflightError("NOT_RUN", reason)
    try:
        seed = int(load_config(config_path).get("seed", 20260811))
        if not 0 <= seed < 2 ** 32:
            raise ValueError("seed is out of bounds")
    except (OSError, TypeError, ValueError, AttributeError, yaml.YAMLError) as exc:
        write_status(run_dir, RunStatus.INVALID, reason="unreadable or invalid evaluation config")
        raise PreflightError("INVALID", "unreadable or invalid evaluation config") from exc
    request = {
        "config_path": str(Path(config_path).resolve()), "dataset_dir": str(Path(dataset_dir).resolve()),
        "reports_root": str(reports_root.resolve()), "run_id": rid,
        "index_dir_override": str(Path(index_dir_override).resolve()) if index_dir_override is not None else None,
        "experiment_id_override": experiment_id_override,
        "representation_id_override": representation_id_override,
        "pipeline": pipeline,
    }
    run_isolated(run_dir, request, seed=seed, timeout=timeout)
    return reports_root / "runs" / rid


def _copy_frozen_index(source: Path, target: Path) -> None:
    """Copy only manifest-listed local artifacts into the worker's disposable data dir."""
    try:
        manifest_path = source / "evaluation_index_manifest.json"
        if manifest_path.is_symlink():
            raise ValueError("symlinked manifest")
        manifest_bytes = manifest_path.read_bytes()
        manifest = json.loads(manifest_bytes)
        files = manifest["files"]
        memory = manifest.get("memory_tree_files", [])
        if not isinstance(files, dict) or not isinstance(memory, list):
            raise ValueError("invalid files manifest")
        target.mkdir()
        (target / manifest_path.name).write_bytes(manifest_bytes)
        groups = ((source, target, files), (source / "memory", target / "memory", memory))
        for src_dir, dst_dir, names in groups:
            if not names:
                continue
            if src_dir.is_symlink():
                raise ValueError("symlinked index directory")
            dst_dir.mkdir(exist_ok=True)
            for name in names:
                if (not isinstance(name, str) or Path(name).name != name or name in ("", ".", "..")
                        or any(char in name for char in ("/", "\\", ":"))
                        or name == manifest_path.name):
                    raise ValueError("invalid index artifact name")
                item = src_dir / name
                if item.is_symlink() or not item.is_file():
                    raise ValueError("index artifact is not a regular local file")
                shutil.copyfile(item, dst_dir / name)
    except (OSError, AttributeError, KeyError, TypeError, ValueError) as exc:
        raise PreflightError("INVALID", "frozen representation index cannot be copied") from exc


def _run_worker(config_path: Path, dataset_dir: Path, reports_root: Path, *, run_id: str | None = None,
                index_dir_override: Path | None = None, experiment_id_override: str | None = None,
                representation_id_override: str | None = None, allow_paid_provider: bool = False,
                pipeline: str = "legacy", _supervised: bool = False) -> Path:
    """In-process worker body; integration fixtures enter here to inject test doubles."""
    cfg = load_config(config_path)
    if index_dir_override is not None:
        cfg["index_dir"] = str(index_dir_override)
    if experiment_id_override:
        cfg["experiment_id"] = experiment_id_override
    if representation_id_override:
        cfg["representation_id"] = representation_id_override
    rid = run_id or uuid.uuid4().hex[:12]
    run_dir = Path(reports_root) / "runs" / rid
    if not _supervised:
        run_dir.mkdir(parents=True, exist_ok=False)
    write_status(run_dir, RunStatus.NOT_RUN, reason="preflight pending")
    rows: list[dict] = []
    questions: list[dict] = []
    errors: list[dict] = []
    try:
        frozen_index = Path(cfg["index_dir"])
        if _supervised:
            index_copy = Path(os.environ["DATA_DIR"]) / "index"
            _copy_frozen_index(frozen_index, index_copy)
            controls = _set_yaml_environment({**cfg, "index_dir": str(index_copy)})
        else:
            index_copy = frozen_index
            controls = _set_yaml_environment(cfg)
        # Keep the evaluated flags explicit in the worker for the existing source-order gate.
        os.environ["NLI_ENABLED"] = "1" if cfg.get("nli", {}).get("enabled") else "0"
        os.environ["RERANK_ENABLED"] = "1" if cfg.get("rerank", {}).get("enabled") else "0"
        preflight = check_preflight(cfg, Path(dataset_dir), index_copy,
                                    allow_paid_provider=allow_paid_provider)
        # Production imports occur only after flags and integrity checks.
        from evaluation.adapters import EvaluationPipeline, ProductionEvaluationAdapter
        from evaluation.reproducibility import run_manifest
        from evaluation.trace import QueryTrace, append_jsonl

        index_dir = Path(cfg["index_dir"])
        manifest = run_manifest(config=cfg, dataset_dir=dataset_dir, index_dir=index_dir)
        metric_version = validate_retrieval_metric_version(manifest.get("retrieval_metric_version"))
        manifest.update({"run_id": rid, "uncontrolled_determinism": UNCONTROLLED_SOURCES,
                         "preflight": preflight})
        (run_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        if pipeline == "graph":
            from evaluation.graph_adapter import GraphEvaluationAdapter
            # A supervised worker's scratch path is removed after exit, even on timeout.
            scratch = Path(os.environ["DATA_DIR"]) if _supervised else run_dir
            pipeline_impl = GraphEvaluationAdapter(index_copy, scratch)
        elif pipeline == "legacy":
            pipeline_impl = EvaluationPipeline(ProductionEvaluationAdapter(index_copy))
        else:
            raise ValueError(f"unsupported evaluation pipeline: {pipeline}")
        index_manifest_path = index_copy / "evaluation_index_manifest.json"
        index_manifest = json.loads(index_manifest_path.read_text(encoding="utf-8")) if index_manifest_path.is_file() else {}
        late_by_doc = {str(d.get("doc_id")): bool(d.get("late_chunking_applied"))
                       for d in index_manifest.get("per_document", [])}
        qrel_path = Path(dataset_dir) / "representation_qrels.jsonl"
        representation_qrels = load_jsonl(qrel_path) if qrel_path.exists() else []
        qrels_by_query: dict[str, set[int]] = {}
        for qrel in representation_qrels:
            if qrel.get("representation_id") == cfg.get("representation_id"):
                qrels_by_query.setdefault(qrel["query_id"], set()).add(int(qrel["chunk_id"]))
        questions = [q for q in load_jsonl(Path(dataset_dir) / "queries.jsonl")
                     if q.get("split") == cfg.get("split", "test")]
        if not questions:
            (run_dir / "retrieval.jsonl").touch(exist_ok=False)
        for q in questions:
            trace = QueryTrace(cfg["experiment_id"], rid, q["query_id"], q["query"],
                               chunking_mode=cfg.get("representation_id", "canonical"))
            selected = q.get("selected_sources") or []
            applicable = [late_by_doc[str(doc_id)] for doc_id in selected if str(doc_id) in late_by_doc]
            trace.late_chunking_applied = any(applicable) if applicable else None
            try:
                trace = pipeline_impl.run(q, cfg, trace)
            except Exception as exc:
                # Exception text can contain a retrieved document. Only the type is safe.
                error = {"question_id": q["query_id"], "type": type(exc).__name__,
                         "message": "adapter exception; details omitted"}
                errors.append(error)
                trace.error = {"type": error["type"], "message": error["message"]}
                append_jsonl(run_dir / "per_query.jsonl", trace.as_dict())
                continue
            append_jsonl(run_dir / "per_query.jsonl", trace.as_dict())
            metric_k = int(cfg.get("rerank", {}).get("top_n", 0)) if cfg.get("rerank", {}).get("enabled") else int(cfg["retrieval"]["top_k"])
            relevant = qrels_by_query.get(q["query_id"], set(map(int, q.get("gold_evidence_chunk_ids") or [])))
            row = {"query_id": q["query_id"], **retrieval_metrics(trace.final_evidence_ids, relevant, metric_k,
                                                                   metric_version=metric_version)}
            rows.append(row)
            append_jsonl(run_dir / "retrieval.jsonl", {**row, "retrieval_metric_version": metric_version})
            append_jsonl(run_dir / "timing.jsonl", {"query_id": q["query_id"], **trace.timing_ms})
            append_jsonl(run_dir / "qa.jsonl", {"query_id": q["query_id"], "answer": trace.system_answer,
                                             "human_labels": None, "judge_raw": None})
        if errors:
            (run_dir / "error_summary.json").write_text(json.dumps({
                "n_questions": len(questions), "n_errors": len(errors), "errors": errors,
            }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            write_status(run_dir, RunStatus.INVALID, n_questions=len(questions),
                         n_completed=len(rows), n_errors=len(errors), reason="adapter errors")
            raise InvalidRunError(f"{len(errors)} adapter error(s); see {run_dir / 'error_summary.json'}")
        scored = [r for r in rows if int(r.get("n_relevant") or 0) > 0]
        aggregate = {"retrieval_metric_version": metric_version, "n_queries": len(rows), "n_scored": len(scored),
                     "n_no_gold": len(rows) - len(scored),
                     "no_gold_query_ids": [r["query_id"] for r in rows if int(r.get("n_relevant") or 0) == 0]}
        for key in (scored[0].keys() - {"query_id", "n_relevant"}) if scored else []:
            values = [r[key] for r in scored]
            aggregate[key] = {**summarize(values), "ci95_bootstrap": bootstrap_ci(values, seed=controls.seed)}
        output_dir = Path(os.environ["EVAL_WORKER_OUTPUT"]) if _supervised else run_dir
        for name in ("aggregate.json", "aggregate_metrics.json"):
            (output_dir / name).write_text(json.dumps(aggregate, indent=2), encoding="utf-8")
        if _supervised:
            (output_dir / WORKER_COMPLETION).write_text(json.dumps({
                "n_questions": len(questions), "n_completed": len(rows),
            }), encoding="utf-8")
        else:
            write_status(run_dir, RunStatus.SUCCESS, n_questions=len(questions), n_completed=len(rows))
        return run_dir
    except PreflightError as exc:
        write_status(run_dir, RunStatus(exc.status), reason=str(exc))
        raise
    except InvalidRunError:
        raise
    except BaseException as exc:
        status = RunStatus.PARTIAL if rows else RunStatus.FAILED
        n_errors = len(errors)
        if n_errors:
            # Errors recorded before the interruption must not vanish (review agy P2-2).
            (run_dir / "error_summary.json").write_text(json.dumps({
                "n_questions": len(questions), "n_errors": n_errors, "errors": errors,
            }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        write_status(run_dir, status, n_questions=len(questions), n_completed=len(rows),
                     n_errors=n_errors, reason=f"runner interruption: {type(exc).__name__}")
        raise


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="MemVid controlled research evaluation")
    sub = parser.add_subparsers(dest="command", required=True)
    val = sub.add_parser("validate-dataset")
    val.add_argument("dataset_dir", type=Path)
    exe = sub.add_parser("run")
    exe.add_argument("--config", required=True, type=Path)
    exe.add_argument("--dataset", required=True, type=Path)
    exe.add_argument("--reports-root", type=Path, default=Path("reports/evaluation"))
    exe.add_argument("--run-id")
    exe.add_argument("--index-dir", type=Path)
    exe.add_argument("--experiment-id")
    exe.add_argument("--representation-id")
    exe.add_argument("--allow-paid-provider", action="store_true",
                     help="legacy option; isolated evaluation refuses paid providers")
    exe.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="worker time limit in seconds")
    exe.add_argument("--pipeline", choices=("legacy", "graph"), default="legacy")
    args = parser.parse_args(argv)
    if args.command == "validate-dataset":
        print(json.dumps(validate_dataset(args.dataset_dir), indent=2))
        return 0
    try:
        print(run(args.config, args.dataset, args.reports_root, run_id=args.run_id,
                  index_dir_override=args.index_dir, experiment_id_override=args.experiment_id,
                  representation_id_override=args.representation_id,
                  allow_paid_provider=args.allow_paid_provider, pipeline=args.pipeline,
                  **({"timeout": args.timeout} if args.timeout != DEFAULT_TIMEOUT else {})))
        return 0
    except (PreflightError, InvalidRunError) as exc:
        print(f"evaluation stopped: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"evaluation failed: {type(exc).__name__}", file=sys.stderr)
        return 3


class _Terminated(KeyboardInterrupt):
    """The CLI supervisor received an orderly termination request."""


def _handle_termination(_signum, _frame) -> None:
    raise _Terminated


def _cli() -> int:
    # Install a process-wide handler only for the actual command, never for API callers.
    signal.signal(signal.SIGTERM, _handle_termination)
    try:
        return main()
    except _Terminated:
        return 143
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(_cli())
