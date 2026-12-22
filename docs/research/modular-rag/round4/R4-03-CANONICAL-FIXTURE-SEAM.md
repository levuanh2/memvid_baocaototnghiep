# R4-03 — Canonical scope and evidence fixture seam

Offline-only slice on Draft #313. Baseline `399124e4d720b545cffae11b6f7161bde1ae5382`.

`CanonicalFixtureAdapter` accepts an already-authorized, typed
`AuthorizedScope`. It converts only the enumerated stems to a fixture request.
Protected `all_sources` still means those enumerated stems; an unresolved
public wildcard is rejected. Empty selections stay empty. The adapter never
infers selection from document text, relevance, evidence, or query wording.

B/D fixture retrieval items are projected into the existing canonical
`EvidenceItem`/`EvidenceSet` contracts with the same scope object, chunk IDs,
text, and rank. Unknown index version and scores remain unknown; no FAISS row
IDs or retrieval/rerank scores are fabricated. If a fixture index version was
supplied, it survives rerank and serialization. The rerank projection only
reorders or cuts unchanged retrieved evidence; it cannot add or edit a source,
passage, section, or heading. Fixture section/kind fields are checked at the
bridge but not invented as canonical production metadata. Projection is a
parity seam, not a second stored source of truth.

This proves compatibility of the fixture boundary, not authority, retrieval
quality, real index identity, or semantic support. It is not wired into serving,
the router, or flags. The legacy-only shadow through an adapted request keeps
the same answer and invokes no candidate/abstention plan. The adapter does not
publish responses or export evidence as telemetry.

From `BE`:

```sh
python -m unittest -v evaluation.test_round4_canonical_fixture
python -m unittest discover -s evaluation -p 'test_round4*.py' -q
```

Five new synthetic checks passed; 107 tests passed in the complete Round 4
offline suite. The existing backend CI entry point runs that same suite and
passed locally. No held-out cases, models, providers, or production data used.

## CL-R4-003 follow-up: canonical carrier on the adapted fixture path

The earlier projection above was a parity check. Now an adapted request
actually runs B/D on a canonical `EvidenceSet` after retrieval is checked.
Reranking reorders or cuts that set. Structural policy, context building,
generation and verification consume derived views; only section and kind are
stored as fixture-only metadata. Exact enumerated scope stays bound to the
request across D-to-B fallback. Empty successful retrieval may yield G;
scope denial stays a typed error, never G.

This is an **opt-in offline** path. Direct, non-adapted fixture requests stay
as backward-compatible controls. The context contract still returns text
only; binding citation verification to the IDs included in that text is a
separate CL-R4-004 task. No serving/LLM, public authorization, production
index, or benchmark claims. Scoped CL-R4-007 advisory review and
[exact CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49175696460)
passed on predecessor `5a88154a1b745fd2847accee446fd45276eeedc1`, not on this delta.

118 offline tests passed on Dot cloud in an isolated network namespace,
including B/D with both verifiers, canonical rerank order, scope binding,
and D-to-B fallback. The default development-data aggregate CLI test was
omitted; no development, held-out or corpus assets were needed. This delta
needs fresh independent review.

## CL-R4-004 follow-up: bind citation checks to included context

In the offline B/D fixture, the builder now returns `FixtureContext` with
text and its ordered evidence IDs. Both generator rows and verifier citation
membership derive from that same selected subset; being ranked is not enough.
Malformed, empty, duplicate or non-member metadata fails with contentless
`INVALID_CONTEXT` before a provider call. This is neither authorization error
nor G. Existing retrieval-side scope, provenance and sufficiency checks remain
distinct. A fixture builder is trusted to label its text; matching IDs does not
prove semantic support, validate arbitrary prompt syntax, or guarantee context
sufficiency for a real generator. The parity trace records emitted IDs/text, not
the full pre-context pool. Serving and legacy A are unchanged.

121 data-free offline tests passed under network isolation, including shortened
and reordered context with both verifiers, and no provider calls for invalid
builder results. Default development aggregate CLI test omitted. No model,
provider, corpus, held-out, feature-flag or deployment change. Fresh independent
review required. The prior `49341ff` carrier slice passed
[exact CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49188397361)
and [scoped advisory review](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6323501428).
CL-R4-005 and CL-R4-006 remain open.

## CL-R4-005 follow-up: reproducible synthetic shadow decisions

The offline harness resolves a versioned case ID into a frozen synthetic query
and optional rewrite. It derives source count only from the enumerated typed
`AuthorizedScope` (no request count); unresolved scope differs from a verified
empty selection. The replay record contains case/policy versions, scope state
and count, input digest, and route/reason. No raw query, rewrite, stems, user
identity, or timings are recorded. Replay reloads the synthetic inputs, checks
version and digest, and recomputes route and reason without running legacy or
any alternate pipeline. The digest checks consistency only and is not a
signature or reconstruction source. The live fixture observer still executes
legacy once. Compatibility shadow behavior, production telemetry and serving
are unchanged; CL-R4-006 remains open.

125 offline data-free tests passed with network isolation, excluding one
default development aggregate CLI test. No real data, model/provider,
budget, flag or production change. The prior `0823c13` CL-R4-004 passed
[exact CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49201894537)
and [scoped advisory review](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6324237229).
Fresh exact review applies separately to this change.

## CL-R4-006: deferred observation boundary

A serial offline caller can receive the legacy result, hand it to its fixture
sink, and only then run the deferred observer. It can also discard the observer.
Tests prove the classifier and observation clock do not run before return,
legacy runs once, observation is reused on a second serial call, and timing
covers only observation. The existing immediate collector remains compatible.
No background task, serving integration, telemetry, or production latency
claim. 128 data-free offline tests passed with networking isolated and the
default-development aggregate CLI test excluded. Fresh exact review required.
