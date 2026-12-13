"""Measure shadow-route decisions against provisional, non-human labels."""
from __future__ import annotations

import argparse
import json
import math
import platform
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import StrEnum
from itertools import islice
from pathlib import Path
from time import perf_counter_ns

from evaluation.round4_shadow import ROUTER_VERSION, EvidenceState, choose_route, extract_features

DEFAULT_CANDIDATES = Path(__file__).parent / "datasets" / "corpus_v2" / "query_candidates.jsonl"
ROUTES = ("A", "B", "D", "G")
SCOPE_POLICY = "declared_primary_or_unknown_v1"
# Corpus v2 task construction permits cross-document evidence only for multi_doc.
_SINGLE_DOCUMENT_TASKS = frozenset({
    "overview", "main_points", "fact", "detail", "compare", "why", "how", "locate",
    "unanswerable", "out_of_scope_topic_summary",
})


class ScopeOrigin(StrEnum):
    SYNTHETIC = "synthetic_fixture"
    PRIMARY = "declared_primary_document"
    UNKNOWN_MULTI_DOC = "unknown_historical_multi_document"
    UNKNOWN_OTHER = "unknown_missing_primary_or_task_contract"


@dataclass(frozen=True)
class EvaluationCase:
    query: str
    source_count: int
    provisional_route: str
    group: str
    rewrite: str | None = None
    evidence: EvidenceState = EvidenceState.NOT_ASSESSED
    scope_origin: ScopeOrigin = ScopeOrigin.SYNTHETIC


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


def _development_label(category: str, query_type: str) -> tuple[str, str]:
    # Use existing category tags as a provisional routing label proxy, not as router features.
    if query_type == "ambiguous":
        return "A", "ambiguity"
    if category == "multi_doc":
        return "A", "multi_document"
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


def _bundled_development_prefix(path: Path) -> tuple[int, frozenset[str]]:
    manifest = json.loads((path.parent / "dataset_manifest.json").read_text(encoding="utf-8"))
    count = manifest["candidate_split_distribution"]["development"]
    documents = manifest["split_policy"]["development_documents"]
    if type(count) is not int or count <= 0 or not isinstance(documents, list) or not documents or not all(
        isinstance(document, str) and document.strip() for document in documents
    ):
        raise ValueError("invalid bundled corpus development manifest")
    return count, frozenset(documents)


def _routing_scope(
    category: str, primary: object, development_documents: frozenset[str] | None,
) -> tuple[int, ScopeOrigin]:
    # A historical cross-document task does not have a separately declared scope.
    # Neither this row's evidence fields nor document lists may supply that scope.
    if category == "multi_doc":
        return 0, ScopeOrigin.UNKNOWN_MULTI_DOC
    if (
        category in _SINGLE_DOCUMENT_TASKS
        and isinstance(primary, str)
        and primary.strip()
        and (development_documents is None or primary in development_documents)
    ):
        return 1, ScopeOrigin.PRIMARY
    return 0, ScopeOrigin.UNKNOWN_OTHER


def load_development_cases(path: Path) -> tuple[EvaluationCase, ...]:
    """Read the bundled development prefix, or a development-only custom JSONL."""
    limit, development_documents = (
        _bundled_development_prefix(path) if path.resolve() == DEFAULT_CANDIDATES.resolve() else (None, None)
    )
    cases = []
    with path.open(encoding="utf-8") as source:
        # The bundled v2 builder writes development cluster A first. Stop at its
        # manifest boundary instead of scanning through held-out rows for a split flag.
        for line in islice(source, limit):
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("split") != "development":
                raise ValueError("non-development row inside declared development input")
            category = row["benchmark_category"]
            count, origin = _routing_scope(category, row.get("document_id"), development_documents)
            provisional_route, group = _development_label(category, row["query_type"])
            cases.append(EvaluationCase(row["query"], count, provisional_route, group, scope_origin=origin))
    if not cases or (limit is not None and len(cases) != limit):
        raise ValueError("candidate file does not contain the declared development rows")
    return tuple(cases)


def development_scope_report(
    cases: tuple[EvaluationCase, ...], summarize_cases: Callable[[tuple[EvaluationCase, ...]], dict],
) -> dict:
    primary = tuple(case for case in cases if case.scope_origin is ScopeOrigin.PRIMARY)
    quarantined = tuple(case for case in cases if case.scope_origin is not ScopeOrigin.PRIMARY)
    # Unknown scope is encoded as the router's conservative zero-source sentinel.
    # No scope is guessed in the all-row stress diagnostic.
    if any(case.source_count != 1 for case in primary) or any(case.source_count != 0 for case in quarantined):
        raise ValueError("invalid declared or quarantined development scope")
    return {
        "scope_policy": SCOPE_POLICY,
        "scope_origin_counts": Counter(case.scope_origin for case in cases),
        "quarantined_rows": len(quarantined),
        "declared_primary_only": summarize_cases(primary) if primary else None,
        "all_rows_with_unknown_scope_fallback": summarize_cases(cases),
    }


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
    parser.add_argument("--candidates", type=Path, default=DEFAULT_CANDIDATES, help="custom input must be development-only")
    parser.add_argument("--timing-repeats", type=int, default=30)
    args = parser.parse_args()
    if args.timing_repeats < 1:
        parser.error("--timing-repeats must be positive")
    print(json.dumps({
        "router_version": ROUTER_VERSION,
        "label_status": "provisional_not_human_validated",
        "development": development_scope_report(
            load_development_cases(args.candidates),
            lambda cases: summarize(cases, timing_repeats=args.timing_repeats),
        ),
        "synthetic_fixtures": summarize(SYNTHETIC_FIXTURES, timing_repeats=args.timing_repeats),
        "timing_scope": "warm individual offline route decisions; no retrieval, generation, or serving",
        "python": platform.python_version(),
    }, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
