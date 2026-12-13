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

Authorization, scope and mandatory publication safety are not experimental
switches. The additional verifier is the research treatment only; it must
not modify route selection or widen authorization. The non-verifier tracks
must not bypass a required production or evaluation guard. The verifier
contrast isolates the extra check by comparing the two adaptive tracks.
The adaptive-versus-fixed contrast estimates the dispatch treatment, not
the benefit of any one module. The fixed-versus-legacy contrast changes
pipeline, not routing.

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
python -m unittest -v evaluation.test_round4_benchmark
```

Do not compute the expected digest from the plan being validated during
a real comparison. The digest must come from the separately reviewed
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
