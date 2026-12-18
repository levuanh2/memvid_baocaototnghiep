# B1: Vietnamese query structure, offline only

> Historical development diagnostic: prior cardinalities could be derived from gold evidence.
> See the [scope correction](DEVELOPMENT-SCOPE-CORRECTION.md) for the evidence-independent
> declared-primary replay and separately labeled all-row fallback. Synthetic scope was unaffected.

Round 4 prototype branch, exact baseline `e8aff0ca62896ea237c0c9897dfd57107d367a7f`.
This changes the evaluation router, not serving.

`extract_features()` exposes a typed `structure`. A detected follow-up keeps
its original `FOLLOW_UP` label; `resolved_structure` is populated only from an
existing distinct rewrite. An explicit ambiguity or independent request in the
original input is not discarded just because a rewrite was supplied.

| Shape | Examples or guard |
| --- | --- |
| Document overview | Whole-source cue and summary request: “Tài liệu này gồm những chương nào?” |
| Chapter summary | Explicit chapter, section or subsection cue such as “Ý chính của mục 3.2 là gì?” |
| Summary unspecified | No document or section target; “Tóm tắt phần mềm…” does not identify a chapter. |
| Definition, explanation | Generic “là gì” versus a definition-shaped wrapper for a procedure, formula or summary. |
| Number, formula | Count/rate or duration is not the same as an explicit equation request. Newly recognized duration is classification-only. |
| Comparison, factoid | Explicit difference question is comparative even with a trailing “là gì”. |
| Follow-up, multi-intent, ambiguity | Preserve follow-up identity; inspect question boundaries before folding punctuation; leave unresolved referents or independent requests on legacy. |
| Unknown | No recognized structure, not an instruction to abstain. |

The structural result is not evidence, authorization, clause-level parsing, or
a general named-entity model. It does not resolve a real source or section ID.
D still needs one selected source and an explicit structural target. Formula,
incomplete scope, ambiguity and compound requests do not acquire an alternative
route. G still requires a separate trusted empty-retrieval fixture observation.
The CLI reports a recommendation; execution remains A in shadow. Neither raw
queries nor section/source identifiers are added to the trace.

## Verification

From `BE`:

```sh
python -m unittest evaluation.test_round4_shadow evaluation.test_round4_composition evaluation.test_round4_query_structure
python -m evaluation.round4_router_eval --timing-repeats 30
```

**37 tests passed**, including seven new B1 tests with cases for all target
shapes, accented/decomposed normalization, source cardinality, guard behavior,
and the shadow CLI. The 150 development and 14 prior synthetic route suggestions
were unchanged case by case from v0.1. Provisional agreement remains 95/150 for
development, 11/25 for overview/main points, and 12/14 for the prior synthetic
suite. The development cases do not supply human structural labels; chapter and
formula coverage here is synthetic. These are diagnostic observations only,
not validation of routing quality or of deployment. No held-out evaluation,
tuning, provider calls, or runtime changes.
