# Round 4: offline shadow router v0

Branch: `codex/mr-r4-adaptive-prototype`
Prototype baseline: `dc01cb74d7d8fc10ab7d83d754ccd9188a911620`
Design context: [Pipeline routing design](../13-PIPELINE-ROUTING-DESIGN.md).

## Run locally

```sh
cd BE
python -m unittest -v evaluation.test_round4_shadow
python -m evaluation.round4_shadow --source-count 1 'Tóm tắt tài liệu này'
python -m evaluation.round4_shadow --source-count 1 'AI là gì?'
```

Use synthetic inputs only. The CLI uses a fixture callback for legacy, invokes it once,
and prints only route IDs, a fixed reason, router version and router compute time. It
does not import the serving app or use any model, paid provider, database or index. No
dataset split was used to tune it. The CLI's time field is not a production benchmark.

## Decision contract

| Would route | This prototype signals |
| --- | --- |
| A (legacy) | Unresolved/ambiguous, negated, comparative, compound or multi-source requests and the default. |
| B (fast factual) | Single-source definitional, factual or numerical request. |
| D (hierarchical summary) | An unambiguous summary plus a document/section cue and one selected source. One lexical cue alone is not sufficient. |


The routing input carries only an existing source **count**, not IDs or permission to
change scope. The optional existing rewrite is only used for detected follow-ups;
explicit intent and complexity markers in the original are still considered. Numbered
references are a lower-bound signal, not named-entity recognition, and accent folding
can conflate words. Favor legacy rather than make a guess on known ambiguity.

Each candidate has a version, an evidence contract and a fallback policy. **The
actual callback always remains A.** B and D do not execute in shadow and no
counterfactual is run. G is an authorized insufficient-evidence terminal after
retrieval, never a classifier output. See [typed fixture terminals](R4-03-TYPED-FIXTURE-TERMINALS.md).
Serving behavior, authorization, cache, HITL and production tracing are unchanged.
No module registry was added: there are not yet two executing alternative pipelines
to justify one.

The fixture verifier tests distinct outcomes for expected claim support, contradiction,
missing citations, and fixture evidence membership. Claim labels are provided by the
fixtures, not inferred by a heuristic or a model. These checks do **not** establish
semantic verification, production evidence sufficiency, or retrieval quality.

## Before serving integration

Run candidate implementations using actual existing authorized retrieval and the
production evidence contract, with an independent review. Validate per-route quality
and latency on the predeclared split and track false abstentions. CI and this test suite
do not justify enabling routing in production. Do not merge this branch in the Round 3
release.
