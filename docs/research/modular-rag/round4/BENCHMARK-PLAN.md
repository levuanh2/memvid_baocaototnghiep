# Round 4 B6: paired benchmark preparation

This is an experimental plan format, not an executable benchmark or a
production change. All four tracks depend on the same frozen input and
protocol identity. Their configurations differ only in the treatment:

| Track | Routing | Pipeline | Additional research verification |
| --- | --- | --- | --- |
| `legacy` | Disabled; no router invocation | A, legacy compatibility | Off |
| `fixed` | Fixed; no adaptive dispatch | B, the fixed hybrid comparator | Off |
| `adaptive` | Adaptive dispatch | Selected by the pinned router | Off |
| `adaptive_with_verification` | Same adaptive dispatch as `adaptive` | Selected by the same pinned router | On |

Authorization, scope and mandatory publication safety are fixed across all
arms. “Off” retains the control's existing checks; it does not disable a
required safety check. The additional research treatment applies to B/D
retrieval paths. A remains the legacy path; G is an authorized pre-generation
insufficiency terminal, not a selectable arm or a failed evaluation record.
The current B/D fixture adds a pre-generation evidence preflight and
changes post-generation publication. The adaptive comparison is therefore
a **verification-policy bundle**, not the effect of only a claim verifier.
A shared configuration or equal outputs on selected cases does not establish
equal admission in a future execution. Adaptive vs fixed B answers whether
adaptive dispatch beats that fixed-B comparator, not every fixed route.

## Paired estimands and evidence

- **Primary denominator:** all registered eligible query pairs. Preserve
  one record per query per arm even when an arm skipped, failed, or abstained;
  do not compare two independent sets of completed answers. Report counts by
  outcome (answered, abstained, skipped, failed); for answer-conditional
  scoring, state its denominator separately. A missing record is an integrity
  failure, not an abstention. Define the evaluation eligibility and paired
  failure policy before seeing outcomes.
- **Secondary B/D analysis:** prespecify eligibility with independent
  authorized scope and B/D selected by the common locked dispatcher before
  seeing any arm output. Keep all outcomes in this subset, including fallback
  and failed or denied generation. Count cross-arm realized routing
  discrepancies and fallback explicitly; do not remove cases to manufacture
  parity or redefine the primary cohort. **A-route negative control:** the
  legacy callback should run exactly once and yield unchanged admission and
  behavior under both flags, with no additional verifier.
- **Uncertainty:** keep pairs together and resample source-document clusters.
  Use connected components for queries sharing documents (including
  multi-source queries). Report the number of independent clusters. With
  too few clusters, describe paired effects without population-level claims;
  query-level intervals, if shown, are conditional on this corpus.
- **Verifier-only eligibility for a later protocol:** record and compare
  realized route and fallback path, pre-generation admission decisions and
  stage stops, ordered selected context/evidence, and the effective generator
  revision/config/attempts, with immutable plans and inputs for *every* pair.
  Any unexplained difference or missing observation leaves the bundle
  estimand in place. To isolate the claim verifier, factor any preflight out
  into a common policy and get independent review of the revised protocol.
  This planner does not allow a verifier-only declaration.
- **Fixture evidence here:** a paired instrumented offline test exercises the
  real prototype dispatcher and budget wrapper with deterministic fake
  callbacks. It records route, retrieval sequence, ordered context, provider
  admission and fake generator identity for B/D, D→B, and the A control. It
  keeps G, a budget skip and a fake provider failure paired. Matched fixture
  observations are mechanical sanity checks only; they do not prove runtime
  equality or an answer-quality effect.

## Prepare one configuration

From `BE`, supply a JSON object with these fields:

| Field | Expected identity |
| --- | --- |
| `corpus_manifest_sha256` | SHA-256 of the approved frozen corpus manifest, including the source versions. |
| `evaluation_set_manifest_sha256` | SHA-256 of the approved set manifest, which fixes ordered question IDs, gold/rubric revision, scope contract and pairing. |
| `index_snapshot_manifest_sha256` | SHA-256 of the shared index snapshot manifest; any arm-specific components must be part of the same pinned snapshot. |
| `protocol_manifest_sha256` | SHA-256 of the same written protocol for all tracks. Freeze metric version/K, random seed, budgets, model and version, decoding, timeout, cache/warmup, repetition, failure/abstention rules and judge/rubric before comparing. Test-only track changes belong in the arm treatment, not in four forks of the protocol. |
| `prototype_git_sha` | Exact implementation commit checked out for the eventual run. |
| `split` | `synthetic`, `development`, or `held_out`. This is metadata, not permission to open the set. |

Use SHA-256 hashes of the exact bytes of the independently approved
manifests. The generator validates hex identities; it does not open any
payload, infer approval or verify that an external manifest actually
describes the claimed content.

```sh
python -m evaluation.round4_benchmark prepare identity.json > plan.json
# Record plan_sha256 in the reviewed protocol/run record before evaluation.
python -m evaluation.round4_benchmark validate plan.json --expected-plan-sha256 <recorded-digest>
python -m unittest -v evaluation.test_round4_benchmark evaluation.test_round4_benchmark_parity
```

Do not compute the expected digest from the plan being validated during
a real comparison. Schema v2 adds the registered comparison contract. Keep
v1 artifacts historical and re-register a new lock for v2, rather than rewriting
old records. The expected digest must come from the separately reviewed
preregistration. This guards against manual changes, including a valid but
different shared identity regenerated after the experiment. A future
executor must verify the actual artifact hashes against the approved
manifests and pair the same ordered question IDs and cases across all
four result sets. Reject mismatched locks, missing or duplicate arms/rows,
and unapproved configuration changes; report timeouts, refusals,
exceptions and abstentions distinctly rather than converting them into
successful retrieval misses. Never use held-out cases to tune a plan.

## What each evidence type can establish

| Evidence | Valid use | Not established by it |
| --- | --- | --- |
| Synthetic software tests | Configuration parity, canonical identity, deterministic shell/CLI behavior, fixture mechanics | Real routing or answer quality |
| Development routing diagnostics | Agreement with provisional route labels, confusion matrices and timing of route selection | Human agreement, full-pipeline latency, or improvement in answers |
| Future paired answer evaluation | Report retrieval, evidence support and citation accuracy, answer correctness, abstention, latency and cost separately on the same approved cases, with paired differences and uncertainty. Claims require independent judgments under the frozen rubric. | Not run and not established by this preparation |

The only plan state is `PREPARED_NOT_RUN`. No router, retrieval, model,
provider, judge, dataset or held-out corpus was run or opened by the plan
generator. The prototype and this plan stay outside the Round 3 release.
