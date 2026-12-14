# Adaptive serving contract · proposed, not enabled

## V2 first target-runtime validation slice · R4-SERVE-S01 (proposed)

On integration `3d8e1b7`, test the real Flask entry, compiled LangGraph and existing finalizer with invented authorized identities/documents, isolated stores and injected providers. Keep this in `BE/tests/test_mr_r4_target_shadow.py` plus test helpers, with no serving import, feature flag, production telemetry or runtime adapter. Do not import the serial fixture observer or queue a closure capturing raw query.

- Request/scope: capture only typed data derived after one server-owned scope build and existing admission; validate already-authorized scope instead of reconstructing it from request fields, rewrite or evidence. Unknown/denied/unprotected are not G. Distinguish authorized empty from unknown. Graph uses unchanged serialized grant.
- Observation: finish collecting the real legacy result via applicable poll/SSE before bounded deterministic observation in the test harness. No classifier in request callbacks or diagnostic graph-finally; no new provider/retriever calls. `actual_route=A` identifies legacy policy only; record whether graph invoked and separately the cache disposition. Pre-graph cache hit may invoke graph zero times, in-graph hit once and no retrieval/generation.
- Positive controls: invented authorized selected/owned-all/empty paths, relevant cache outcomes, permitted resume when fixture supports it; preserve existing denial regressions. Compare ordered public bytes, graph/retrieval/generation calls, usage, result/history/checkpoint and legacy resume with observation absent/present/throwing/dropped. Do not repeat recommendation on resume or change graph state. No B/D execution; transport overhead and concurrency are later measured evidence, not inferred.
- Adapter ownership after review: Dot Business owns request/features/decision and parity harness; DOT Anh receives evidence/retrieval adapter only once carrier input/output contract and exact baseline approved; Claude owns publication/authorization review and namespace design; budget/telemetry implementation stays queued until admission and retention contract review. Real adapter/serving requires independent design + applicable SEC-04 gates, and is excluded from M1.

Scope of this document: architecture guardrails before any serving adapter.
R4-03 on #313 remains offline even when its fixtures pass. Exact AS-IS:
`integ/modular-rag@9918580a12f42c095ad89358e33b65ac34862681`.
Review trace: CL-SPEC-003–008 and CL-SPEC-010. These are requirements to prove
in isolated environments, not current runtime behavior or release approval.

## Evidence authority and migration

| Path | Authoritative evidence | Consumers and boundary |
| --- | --- | --- |
| Legacy A on the integration baseline | Validated legacy chunks/IDs/stems under the server's existing AuthorizedScope. `EvidenceSet` is an opt-in shadow projection, not interchangeable. Legacy row identities are local to exact index revision. | Do not replace current context, output or gate behavior simply to measure shadow agreement. |
| B/D target | Exactly one immutable `EvidenceSet` bound to request scope and index version; rank, context and provenance originate there. | If an old consumer still needs lists, use a one-way derived read-only projection of the same snapshot; never independently write both. Canonical IDs cannot be positional FAISS rows. |
| G (terminal, not an initial route) | Only an authorized, successfully assessed insufficient-evidence state. No generation context. | No cached A/B/D answer, citation or generated content may override the terminal outcome. A scope denial remains INVALID_SCOPE/403; it is never G or abstention. |

Migration order and owners: backend first threads a revision-bound carrier from
retrieval/rerank through context and pre-generation checks; publication owner
pins the same version for gate and citation projection; delivery owner wires
cache and both history writes and verifies HITL preview/resume and serialized
poll/SSE. Complete those boundary checks before adaptive serving. Test source,
order and reference equality, one-way projection (a modified copy is not
authoritative), stage parity and no legacy ID use in B/D. Missing proof prevents
publication. Do not claim atomicity across stores.

## Admission, rewrite, routing and cache

- Start one request envelope at API admission before a provider call, and
  establish server-owned authorization before rewrite, routing and retrieval.
  Deterministic router input is original question plus versioned deterministic
  follow-up/context features on authorized history. A provider rewrite may
  serve retrieval only after reservation; it is not an authorization source
  and is not the default routing feature. Count rewrite, semantic cache judge,
  and every attempted provider call within the same deadline, cancellation,
  retry and token caps. For isolated replay, use approved fixture inputs and
  record the test's normalized features, version and rewrite-use identity;
  production telemetry records safe reason/version/usage fields, not text.
- **Future adaptive dispatch only:** compute/fix pipeline after authorization
  and before lookup. Cache eligibility binds actor/scope, data/index/epoch,
  pipeline, router, prompt and verification/publication policy version.
  Semantic reuse stays inside the same route and policy; a G terminal outcome cannot reuse an
  answer. Treat old/unversioned entries as cache misses in the new adaptive
  namespace. Do not migrate, invalidate or use production caches for this
  assessment. Shadow records actual cache outcome and proposed route where
  observable, runs legacy once, and must not call a second retrieval, rewrite,
  generator or judge. Future instrumentation must include legacy-hit paths
  without changing their disposition.
- LangGraph remains the only serving executor. The registry is an immutable
  typed binding map for A/B/D and the separately typed terminal G handler read by graph nodes, not a runtime plugin
  executor; one conditional dispatch. Current optional keyword Supervisor
  (`SUPERVISOR_ENABLED`) is a separate AS-IS route shim. Never combine it with
  adaptive serving; reject both enabled in future startup/config checks and
  keep the shim out of controlled experimental arms. Offline fixture runners
  are not the serving topology.

## Closed transitions and resume

| Transition | Eligibility | Outcome |
| --- | --- | --- |
| Uncertain → A or clarification | At initial deterministic selection, before retrieval; no weaker policy | Preserve same scope/envelope; no task resubmission |
| D → B | Known hierarchy miss before generation; sufficient budget; allowed only by the reviewed comparison/policy | Same grant, remaining budget and at least same publication checks; disabled in primary Fixed B/D retrieval-only contrast |
| A/B/D → G | Successful authorized retrieval/admission establishes insufficiency before generation | Fixed abstention, no generation/citation reuse |
| Denied scope | Any stage | Preserve INVALID_SCOPE/403; never G or abstention. No content. |
| Timeout, cancel, or internal retrieval error | Any stage | Own typed terminal outcome, never assessed empty, G or another generating route. |
| Anything else | Never | No fallback once generation has started; no retry that resets budget, changes scope or weakens policy |

Store one versioned decision and accounting ledger before any interrupt.
Re-authorize current scope and verify revisions on HITL resume; do not
recompute route or recharge a completed reservation. Any genuinely new allowed
attempt is charged under the original remainder, with idempotency; a legacy
checkpoint resumes only on its compatible A path or ends safely. Unknown
schema/version, missing proof or exhausted deadline cannot widen access.
Keep checkpoint copies read-only for input and use disposable local copies for
replay; do not delete, VACUUM or rewrite production checkpoints.

Pre-serving acceptance: pin compiled topology; swap B's binding without
affecting A/D/G; check mutually exclusive route authorities and bounded API
admission including a fake rewrite/judge; verify pinned cache equality and
separation, no answer from G, and terminal results; independently check every
allowed transition and representative forbidden ones plus resume with a copy of
an old checkpoint, accounting unchanged and re-auth enforced. Tests can prove
an isolated contract, not authorization to enable it.
