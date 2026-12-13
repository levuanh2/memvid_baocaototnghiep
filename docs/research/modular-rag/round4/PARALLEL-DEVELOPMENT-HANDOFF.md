# Round 4 parallel prototype handoff

This checkpoint lives on Draft #313 only. Its parent is `e8aff0ca62896ea237c0c9897dfd57107d367a7f`;
the latest verified Round 3 integration baseline at the checkpoint was
`dc01cb74d7d8fc10ab7d83d754ccd9188a911620`. No serving path, deployment
configuration, feature default, or model/provider was changed.

| Workstream | What to review |
| --- | --- |
| B1 · Vietnamese question structure | [Typed classifications and controls](B1-QUERY-STRUCTURE.md). The new intent/target properties are separate from dispatch eligibility. The historical 150-development-row comparison had scope contamination; the corrected declared-primary replay and separate fallback are below. The prior 14 synthetic suggestions were unchanged. Review the conservative handling of follow-ups, competing intents and ambiguous context. |
| B2 · Pipeline registry | Four immutable fixture plans used with typed callbacks. Substitute B's retriever and D's reranker independently. The registry binds D's fallback to the current B plan, without changing A or G. No generic plugin system. |
| B3 · Query budgets | Per-query deadline, retrieval count and time, retry/provider call counts, opt-in D-to-B fallback on insufficient evidence, cancellation and boundary timings. Synchronous calls that overrun cannot be preempted; their result is discarded, and no later stage is admitted. |
| B4 · Shared verification | Separate scope, fixture provenance, evidence sufficiency, citation validity, fixture-labeled support, contradiction and abstention. B/D opt into the shared preflight and claim verifier; A stays compatible and G does not generate. A proof of fixture identity never establishes semantic truth. Unknown proof or unknown contradiction cannot authorize a strict fixture result. |
| B5 · Legacy-only shadow | One legacy fixture callback per request, even for a non-A proposal; no alternative retrieval, generator or provider. Records typed would/actual route, reason, version and measurement. [Shadow execution details](LEGACY-SHADOW-EXECUTION.md). |
| B6 · Benchmark configuration | [Four-arm plan and frozen identity](BENCHMARK-PLAN.md). Legacy, fixed, adaptive, and adaptive plus verification share the exact same corpus/index/evaluation/protocol inputs. Preparation only; no model runner or held-out evaluation. |

## Evidence

From `BE`, with network egress blocked and no paid credentials:

```sh
python -m unittest discover -s evaluation -p 'test_round4*.py' -q
python -m evaluation.round4_router_eval --timing-repeats 10
python -m evaluation.round4_shadow_execution_eval
```

- **Software correctness:** 85 tests passed. Includes the composed registry + budgets +
  shared verification checks for allowed B/D, a synthetic invalid scope, an invalid
  fallback citation and cancellation after a fixture verifier completes.
- **Corrected scope diagnostics:** [scope replay and limitations](DEVELOPMENT-SCOPE-CORRECTION.md).
  The declared-primary development subset is 80/135 (59.3%), including 11/25 overview.
  Fifteen historical multi-document tasks are quarantined; the separate all-development
  fallback diagnostic is 95/150 (63.3%) with those 15 forced to A for unknown scope.
  The prior gold-derived 150-row development number is historical, not a comparable
  multi-document result. Synthetic remains 12/14; provisional labels were not changed.
- **Shadow:** declared-primary would-route A/B/D/G = 96/28/11/0; all-development
  fallback = 111/28/11/0; synthetic = 9/3/1/1. Actual = A exactly once per input
  (135, 150 and 14, respectively). Local overhead excludes retrieval, generation
  and production request latency.
- **Answer quality:** not measured. Development proxy labels, synthetic semantic
  annotations and fixture performance do not show that Modular RAG improves answers.

After Claude's Round 3 closeout, verify its final exact integration SHA and required CI,
sync only the Draft #313 feature branch to that SHA without rewriting its history,
rerun the offline checks, and prepare an independent reviewer to inspect the delta.
Keep #313 out of the Round 3 merge queue; do not widen runtime or model use without
separate review.
