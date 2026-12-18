"""Evaluate legacy-only shadow execution on offline development and synthetic fixtures."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from collections.abc import Iterable
from math import ceil
from pathlib import Path

from evaluation.round4_pipeline_fixture import FixtureRequest, LegacyPlan
from evaluation.round4_router_eval import (
    DEFAULT_CANDIDATES,
    SYNTHETIC_FIXTURES,
    EvaluationCase,
    development_scope_report,
    load_development_cases,
)
from evaluation.round4_shadow import ROUTER_VERSION
from evaluation.round4_shadow_execution import ShadowRoute, run_legacy_with_shadow


def summarize(cases: Iterable[EvaluationCase]) -> dict:
    # Keep the former G column for reporting compatibility; it is never a route.
    would = dict.fromkeys((*ShadowRoute, "G"), 0)
    actual = dict.fromkeys((*ShadowRoute, "G"), 0)
    reasons: Counter[str] = Counter()
    overhead = []
    rows = 0
    legacy_calls = 0
    for case in cases:
        before = legacy_calls
        expected = "unchanged fixture answer"
        request = FixtureRequest(
            query=case.query,
            source_ids=frozenset(f"fixture-source-{i}" for i in range(case.source_count)),
        )

        def legacy_fixture(passed_request: FixtureRequest) -> str:
            nonlocal legacy_calls
            if passed_request is not request:
                raise RuntimeError("legacy fixture request changed")
            legacy_calls += 1
            return expected

        legacy_plan = LegacyPlan(legacy_fixture)
        result, observation = run_legacy_with_shadow(
            lambda: legacy_plan.run(request),
            query=case.query,
            selected_source_count=case.source_count,
            rewritten_query=case.rewrite,
            evidence_state=case.evidence,
        )
        if (
            result.answer != expected
            or legacy_calls != before + 1
            or result.pipeline_id != ShadowRoute.LEGACY
            or observation.actual_route != ShadowRoute.LEGACY
        ):
            raise RuntimeError("legacy-only shadow execution invariant failed")
        rows += 1
        would[observation.would_route] += 1
        actual[observation.actual_route] += 1
        reasons[observation.route_reason] += 1
        if observation.elapsed_ms is not None:
            overhead.append(observation.elapsed_ms)

    overhead.sort()

    def percentile(fraction: float) -> float | None:
        return overhead[ceil(len(overhead) * fraction) - 1] if overhead else None

    return {
        "rows": rows,
        "legacy_callback_calls": legacy_calls,
        "would_route": would,
        "actual_route": actual,
        "route_reasons": dict(reasons),
        "shadow_overhead_ms": {
            "p50": percentile(0.50),
            "p95": percentile(0.95),
            "samples": len(overhead),
            "unavailable": rows - len(overhead),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidates", type=Path, default=DEFAULT_CANDIDATES, help="custom input must be development-only")
    args = parser.parse_args()
    print(json.dumps({
        "router_version": ROUTER_VERSION,
        "execution_scope": "legacy_fixture_only_no_provider_or_retriever_configured",
        "timing_scope": "shadow classification and metadata validation only",
        "development": development_scope_report(load_development_cases(args.candidates), summarize),
        "synthetic": summarize(SYNTHETIC_FIXTURES),
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
