# Round 4: fixture pipelines and provisional routing report

> Historical development diagnostic: prior cardinalities could be derived from gold evidence.
> See the [scope correction](DEVELOPMENT-SCOPE-CORRECTION.md) for the evidence-independent
> declared-primary replay and separately labeled all-row fallback. Synthetic scope was unaffected.

Part of draft PR #313. Run from `BE`:

```sh
python -m unittest -v evaluation.test_round4_shadow evaluation.test_round4_composition
python -m evaluation.round4_router_eval --timing-repeats 30
```

## Pipeline contracts

`PipelinePlan` is a union of typed legacy, retrieval, and abstention plans.
Retrieval plans receive typed retriever, reranker, context builder, generator and verifier
callbacks. In-memory fixtures exercise both B (hybrid-style candidate fusion) and D
(heading linked to passages); D falls back to B on insufficient structure. A delegates
unchanged to a supplied legacy-compatible callback. G never produces a generated answer.
The tests replace a retriever or reranker in the same plan without changing other modules.

Fixture identity membership and selected source matching are separate from evidence
sufficiency, complete mapped citations and provisional semantic annotations. The four axes
are reported independently. Fixture semantic labels are provided by authors, not inferred.
Membership in a fixture catalog does not prove production authorization or live provenance.
There is no production adapter, model/provider call, or change to the existing shadow runtime.

## Provisional routing measurements

The router rules were unchanged. The development prediction input is the query and
count of selected sources, with evidence unassessed. Expected route tags are derived
from candidate categories, not human votes: single-source overview/main-points → D,
fact/detail/locate → B, other/ambiguous/complex → A. Candidate answerability is not
injected as an observed retrieval outcome. Report axes use expected rows and predicted
columns; only development rows are projected as model inputs. No held-out case was evaluated.

| Development expected | A | B | D | G |
| --- | ---: | ---: | ---: | ---: |
| A | 64 | 10 | 1 | 0 |
| B | 32 | 18 | 0 | 0 |
| D | 21 | 2 | 2 | 0 |
| G | 0 | 0 | 0 | 0 |

Agreement was **84/150 (56.0%)**. It was 2/5 for ambiguous cases, 19/20 for unsupported
intents, 18/50 for factual and 2/25 for overview. The majority-A comparison baseline is
75/150 (50%); this small gain and the poor agreement by route do not justify rollout.

| Synthetic expected | A | B | D | G |
| --- | ---: | ---: | ---: | ---: |
| A | 7 | 0 | 0 | 0 |
| B | 1 | 3 | 0 | 0 |
| D | 1 | 0 | 1 | 0 |
| G | 0 | 0 | 0 | 1 |

Agreement was **12/14 (85.7%)**; the ambiguity, multi-intent, follow-up and unsupported-intent
fixtures were 2/2 each. G was only tested with a trusted synthetic empty-retrieval observation,
not inferred from the query or a development answerability proposal.

One local run (Python 3.12.16, 30 warm repeats) measured per-decision p50/p95 of
97/384 µs on development (4,500 observations) and 41/129 µs on synthetic (420 observed).
These are indicative host-local timings including measurement overhead, with no retrieval,
generation or serving. This is neither a model benchmark nor evidence of quality improvement.
Keep this draft out of the Round 3 release and keep the production router unchanged.

The numbers above record the original v0 baseline. See the
[development disagreement audit](DEVELOPMENT-ROUTE-DISAGREEMENT-AUDIT.md)
for v0.1, unchanged-label comparisons, and the individual adjudications.
