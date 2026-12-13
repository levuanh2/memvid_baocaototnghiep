"""Measure shadow-route decisions against provisional, non-human labels."""
from __future__ import annotations

import argparse
import json
import math
import platform
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter_ns

from evaluation.round4_shadow import ROUTER_VERSION, EvidenceState, choose_route, extract_features

DEFAULT_CANDIDATES = Path(__file__).parent / "datasets" / "corpus_v2" / "query_candidates.jsonl"
ROUTES = ("A", "B", "D", "G")


@dataclass(frozen=True)
class EvaluationCase:
    query: str
    source_count: int
    provisional_route: str
    group: str
    rewrite: str | None = None
    evidence: EvidenceState = EvidenceState.NOT_ASSESSED


SYNTHETIC_FIXTURES = (
    EvaluationCase("Tóm tắt tài liệu này", 1, "D", "overview"),
    EvaluationCase("Ý chính báo cáo là gì?", 1, "D", "overview"),
    EvaluationCase("AI là gì?", 1, "B", "factual"),
    EvaluationCase("Bao nhiêu giai đoạn?", 1, "B", "factual"),
    EvaluationCase("Vui lòng cho biết mốc thành lập.", 1, "B", "factual"),
    EvaluationCase("?", 1, "A", "ambiguity"),
    EvaluationCase("Không rõ phần nào đó", 1, "A", "ambiguity"),
    EvaluationCase("Tóm tắt và so sánh tài liệu A với tài liệu B", 2, "A", "multi_intent"),
    EvaluationCase("AI là gì? Sau đó giải thích hệ quả.", 1, "A", "multi_intent"),
    EvaluationCase("Còn cái đó thì sao?", 1, "A", "followup"),
    EvaluationCase("Còn cái đó thì sao?", 1, "B", "followup", rewrite="Quang hợp là gì?"),
    EvaluationCase("Lập bảng tính và gửi ra ngoài", 1, "A", "unsupported_intent"),
    EvaluationCase("Tạo sơ đồ quy trình từ tài liệu", 1, "A", "unsupported_intent"),
    EvaluationCase("?", 1, "G", "trusted_empty_retrieval", evidence=EvidenceState.EMPTY),
)


def _development_label(category: str, query_type: str, n_sources: int) -> tuple[str, str]:
    # Use existing category tags as a provisional routing label proxy, not as router features.
    if query_type == "ambiguous":
        return "A", "ambiguity"
    if category == "multi_doc" or n_sources > 1:
        return "A", "multi_document"
    if n_sources != 1:
        return "A", "no_selected_sources"
    if category in {"overview", "main_points"}:
        return "D", "overview"
    if category in {"fact", "detail", "locate"}:
        return "B", "factual"
    if category in {"how", "why"}:
        return "A", "unsupported_intent"
    if category == "compare":
        return "A", "comparison"
    # Scope/unanswerable labels do not constitute retrieval observations.
    return "A", "other"


def load_development_cases(path: Path) -> tuple[EvaluationCase, ...]:
    """Select development by split flag before using any query or annotation."""
    cases = []
    with path.open(encoding="utf-8") as source:
        for line in source:
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("split") != "development":
                continue
            selected = row["selected_doc_ids"]
            if not isinstance(selected, list) or not all(isinstance(item, str) for item in selected):
                raise ValueError("development selected_doc_ids must list source identifiers")
            n_sources = len(set(selected))
            provisional_route, group = _development_label(row["benchmark_category"], row["query_type"], n_sources)
            cases.append(EvaluationCase(row["query"], n_sources, provisional_route, group))
    if not cases:
        raise ValueError("candidate file contains no development cases")
    return tuple(cases)


def _predict(case: EvaluationCase) -> str:
    return choose_route(
        extract_features(case.query, rewritten_query=case.rewrite),
        selected_source_count=case.source_count,
        evidence_state=case.evidence,
    ).pipeline_id


def _percentile(samples_ns: list[int], fraction: float) -> float:
    return sorted(samples_ns)[max(0, math.ceil(len(samples_ns) * fraction) - 1)] / 1000


def summarize(cases: Iterable[EvaluationCase], *, timing_repeats: int) -> dict:
    cases = tuple(cases)
    if not cases or timing_repeats < 1:
        raise ValueError("provide cases and at least one timing repeat")
    confusion = {label: dict.fromkeys(ROUTES, 0) for label in ROUTES}
    groups: dict[str, dict[str, int]] = defaultdict(lambda: {"correct": 0, "total": 0})
    for case in cases:
        result = _predict(case)
        confusion[case.provisional_route][result] += 1
        groups[case.group]["total"] += 1
        groups[case.group]["correct"] += int(result == case.provisional_route)
    # Classification pass above primes regex and interpreter paths.
    samples = []
    for _ in range(timing_repeats):
        for case in cases:
            started = perf_counter_ns()
            _predict(case)
            samples.append(perf_counter_ns() - started)
    return {
        "provisional_label_agreement": sum(confusion[label][label] for label in ROUTES) / len(cases),
        "rows": len(cases),
        "confusion_expected_rows_predicted_columns": confusion,
        "groups": dict(groups),
        "router_microseconds": {
            "p50": _percentile(samples, 0.50),
            "p95": _percentile(samples, 0.95),
            "samples": len(samples),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidates", type=Path, default=DEFAULT_CANDIDATES)
    parser.add_argument("--timing-repeats", type=int, default=30)
    args = parser.parse_args()
    if args.timing_repeats < 1:
        parser.error("--timing-repeats must be positive")
    print(json.dumps({
        "router_version": ROUTER_VERSION,
        "label_status": "provisional_not_human_validated",
        "development": summarize(load_development_cases(args.candidates), timing_repeats=args.timing_repeats),
        "synthetic_fixtures": summarize(SYNTHETIC_FIXTURES, timing_repeats=args.timing_repeats),
        "timing_scope": "warm individual offline route decisions; no retrieval, generation, or serving",
        "python": platform.python_version(),
    }, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
