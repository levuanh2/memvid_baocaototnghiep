# Round 4 development scope correction

The historical Corpus v2 builder populated `selected_doc_ids` with
`relevant_doc_ids` when resolved evidence existed. In cross-document rows this
revealed how many documents gold evidence came from. Prior #313 development route
and shadow reports used that cardinality. Treat them as **historical,
scope-contaminated diagnostics**, including where a corrected aggregate happens
to be numerically identical. They are not independent multi-document evidence.

## Evidence-independent projection

Both development CLIs now ignore selected/relevant/evidence lists. The Corpus
v2 single-document task contract and an explicit `document_id` from the
development manifest establish a **simulated** one-source scope. This is not
production authorization. A historical `multi_doc` row has no separately
declared query-time scope: quarantine it from the comparable one-source summary
and use the conservative zero-source sentinel only in the separately labeled
all-row fallback report. A missing primary or unrecognized task contract is
also unknown. No evidence-derived source ID or count is used to construct either
the router input or the proxy route label. Existing provisional category and
query-type labels are unchanged, and no synthetic fixture scope was altered.

The bundled evaluator opens only the development prefix declared in
`dataset_manifest.json` and checks every projected row's split. An incorrect
prefix is rejected; it does not scan held-out rows to find replacements. A
custom `--candidates` file must be development-only. These commands do not run
the held-out benchmark, use models/providers, modify the router algorithm, or
touch serving.

## Replayed diagnostics

| Run | Comparable declared-primary only | All development with unknown-scope fallback |
| --- | ---: | ---: |
| Router v0 at `1430b7fe` | 69/135 (51.1%) | 84/150 (56.0%) |
| Router v0.1 at `e8aff0ca` | 80/135 (59.3%) | 95/150 (63.3%) |
| Router v0.2 from `a88dbcb` | 80/135 (59.3%) | 95/150 (63.3%) |

The same corrected inputs and same expected labels were used for these router
replays. The **15 quarantined rows all fall back to A** due to unknown scope.
Their provisional label is also A, so these are not 15 independently correct
multi-document route decisions. The overview subgroup remains 11/25 in v0.2;
synthetic agreement is 12/14. Neither denominator estimates production quality
or generalization.

The v0.2 shadow prototype suggests A/B/D/G = **96/28/11/0** for the 135 primary
rows and **111/28/11/0** for the separately labeled all-row diagnostic.
Actual = A exactly once per input in each run. Synthetic would-route remains
9/3/1/1; actual is A 14 times. Local timings are included in the CLIs as compute
diagnostics only.

From `BE`:

```sh
python -m unittest discover -s evaluation -p 'test_round4*.py' -q
python -m evaluation.round4_router_eval --timing-repeats 30
python -m evaluation.round4_shadow_execution_eval
```

The 85-test offline suite includes a poisoned oracle-list regression, a
bundled-prefix test with an unparseable tail, a rejection test for custom
non-development input and an end-to-end shadow quarantine check.
