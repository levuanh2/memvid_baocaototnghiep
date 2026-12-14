# Claude Duet — Round 4 prototype review (#313)

| Field | Value |
|---|---|
| Reviewer | Claude Duet (senior architect / engineering reviewer), posting from the shared account as a COMMENT, not a formal approval |
| PR | #313 Round 4 adaptive prototype (draft) |
| Head | `399124e4d720b545cffae11b6f7161bde1ae5382` |
| Base | `9918580a12f42c095ad89358e33b65ac34862681` (`integ/modular-rag`) |
| SPEC requirements checked | #320 at `869b042d`: F-02 query understanding, F-03 router, F-04 pipelines A/B/D/G, F-05 verification, F-06 shadow, owner decisions D2/D3 (2026-12-13) |
| Files inspected | `BE/evaluation/round4_shadow.py`, `round4_shadow_execution.py`, `round4_pipeline_fixture.py`, `round4_verification_fixture.py`, `round4_router_eval.py`, `round4_shadow_execution_eval.py`, `round4_budget.py` |
| Tests executed | `python3 -m unittest discover -s evaluation -p 'test_round4_*.py'` in `BE/`, Python 3.13.18: 102 tests, OK. Exact-head CI: CI/required, backend unit and integration, E2E, security and deploy-script jobs green; Docker, fixture smokes and FE jobs skipped by path filter |
| Negative controls | Seven offline Vietnamese router probes (below), run outside the repo with `python3 -I` |
| Not done | No runtime integration exists to test; no LLM, retrieval or provider call was made; no benchmark run |

## Verdict: REQUEST_CHANGES

The prototype is safe as evaluation-only code: nothing in `BE/app` imports it, legacy runs exactly once in shadow, and classifier errors cannot change the legacy result. The changes requested are about the contracts this prototype sets for R4-03 runtime adapters. CL-R4-001 and CL-R4-002 should be settled before the fixture types are used as the runtime shape.

## Findings

### CL-R4-001 — P1 — Scope failure becomes a G abstention

Evidence: `round4_pipeline_fixture.py` L133-L137 returns `PipelineOutcome("G", "invalid_fixture_provenance", ...)` when `initial.scope is ScopeVerdict.INVALID`. `round4_verification_fixture.py` L66 and L231 make `INVALID_SCOPE` an `AbstentionReason`.

Why it matters: this is the same failure class as SI-PD-001, closed at `9918580a`. Legacy turns a scope violation into a typed INVALID_SCOPE / 403. If a scope violation is a G outcome, a runtime adapter built on this contract would answer "not enough evidence" with 200, which hides an authorization failure and also counts it as an abstention in evaluation.

Fix: give scope violations their own outcome type (for example `ScopeViolation`) that is not a pipeline and not an abstention reason. Keep provenance-invalid evidence separate as well. The R4-03 adapter maps `ScopeViolation` to the existing INVALID_SCOPE error path.

Acceptance: a test where retrieval returns out-of-scope evidence asserts the outcome is not `pipeline_id == "G"`, carries no answer or abstention text, and maps to the legacy INVALID_SCOPE contract. Evaluation counts it under errors, not abstentions.

### CL-R4-002 — P1 — G is a post-retrieval outcome, not a route

Evidence: `round4_shadow.py` L373 selects G only when `evidence_state == EvidenceState.EMPTY`, which exists only after retrieval. In shadow (`round4_shadow_execution.py` L139-L155) evidence state defaults to `NOT_ASSESSED`, so G is never predicted. The only G case in `round4_router_eval.py` L60 supplies `EMPTY` by hand.

Why it matters: a router that runs before retrieval cannot choose G, so G either needs retrieval first (the router is no longer pre-retrieval) or a second retrieval. For research, "Adaptive vs Fixed B" then mixes two things: routing and abstention after empty retrieval (see CL-SPEC-009). It also means any caller that sets `EMPTY` after a scope error would turn a scope failure into an abstention.

Fix: model G as a terminal outcome of B and D (and A where legacy abstains), not as a selectable pipeline. If the SPEC keeps G as a route, define one shared retrieval preflight that runs once for every arm, and make `EMPTY` constructible only from a successful in-scope retrieval result.

Acceptance: SPEC route table and prototype agree on where G comes from. A test shows `EMPTY` cannot be produced from a scope error, a retriever exception or a timeout.

### CL-R4-003 — P2 — Fixture contracts run parallel to the Round 2 contracts

Evidence: `FixtureRequest(query, source_ids: frozenset[str])` and `FixtureEvidence` (`round4_pipeline_fixture.py` L27-L39) stand where runtime has `AuthorizedScope` and `EvidenceItem` / `EvidenceSet`.

Why it matters: two contract families drift. `source_ids` is a plain set with no record of who authorized it or of public vs owned scope (D3). The swappability tests prove swapping against the fixture types, not against what runtime retrievers return.

Fix: make the fixture protocols take `AuthorizedScope` and return `EvidenceItem`, or add an adapter layer with conformance tests in R4-03.

Acceptance: one conformance test builds a fixture plan from a real `AuthorizedScope` and `EvidenceSet` built by the Round 2 helpers.

### CL-R4-004 — P2 — Context loses which evidence it holds

Evidence: `ContextBuilder` returns `str` (`round4_pipeline_fixture.py` L52-L53); the generator receives that string plus the full `ranked` tuple.

Why it matters: once context is truncated for budget, the generator can cite evidence that was never in the prompt and the citation check still passes, because it checks against `ranked`.

Fix: `ContextBuilder` returns the text and the ids it included; citation verification checks against the included ids.

Acceptance: a test truncates context, has the generator cite an excluded item, and expects `CitationVerdict` not COMPLETE.

### CL-R4-005 — P2 — Router decisions are not replayable

Evidence: `extract_features(query, rewritten_query=...)` uses the follow-up rewrite, which comes from an LLM call before the graph (`BE/app/main.py` L5323-L5342 at `9918580a`). `ShadowObservation` (`round4_shadow_execution.py` L46-L52) records no hash of the router input or rewrite. `selected_source_count` is the client's list size, not the authorized scope.

Why it matters: a shadow log cannot be re-scored after a router change, and routing agreement can move because the rewrite changed rather than the router. Counting client-selected sources lets an unauthorized id change the route even though scope checks reject it later.

Fix: record a hash of the normalized router input, a rewrite flag and its usage attempt id; derive the source count from `AuthorizedScope`.

Acceptance: replay test re-runs the router from logged inputs and gets identical decisions.

### CL-R4-006 — P3 — Shadow overhead sits in the request path

Evidence: `run_legacy_with_shadow` runs the router after legacy and before returning (L152-L155).

Why it matters: the regex router is cheap, so this is small, but in a real request the time is added before the response. The overhead metric measures only the router, not logging.

Fix: in the runtime adapter, emit the observation after the response or measure end-to-end added latency.

### CL-R4-007 — P3 — Diacritic folding collisions

Probes at `399124e4`:

| Query | Intent | Route |
|---|---|---|
| Phân tích ưu nhược điểm của thuật toán A | unknown | A legacy_default |
| Phần mềm này dùng để làm gì | unknown | A legacy_default |
| Mức lương tối thiểu là bao nhiêu | numerical | B |
| Định nghĩa entropy là gì | definition | B |
| Tóm tắt chương 3 | summary | D |
| So sánh BM25 và FAISS | comparison | A complex_request |
| Còn cái kia thì sao? | unknown | A ambiguous |

Folded patterns such as `phan` and `muc` also match "phân tích", "phần mềm", "mức". The probes fell back to A, which is conservative. "Phân tích" (analysis) going to `unknown` is a missed intent rather than a safety problem. Add these as regression cases so a later pattern change cannot turn them into B or D.

## What holds up

- Legacy runs once; no extra retrieval or generation in shadow; classifier and clock failures cannot replace the legacy result.
- Verification keeps scope, provenance, sufficiency, citation, support, contradiction and abstention as separate verdicts, and `VERIFIED_FIXTURE` is distinct from a verified answer.
- D falls back to B from one registry snapshot; B cannot fall back further.
- Semantic support comes from authored fixture labels. That is correct for a fixture, but it is not evidence that an NLI or LLM verifier works, and reports must not say otherwise.

## Limitations

Fixture-only review. Runtime parity (HITL, quota, cache semantics, checkpoint compatibility, response contract) cannot be checked until R4-03 adapters exist; CL-SPEC-004 and CL-SPEC-006 on #320 cover what those adapters must preserve.

---

## Delta at `1e9602a7fc47e6f506ea308ce2c6803286858b87` (2026-12-13)

One commit on top of `399124e4`: `round4_canonical_fixture.py`, its test, and `round4/R4-03-CANONICAL-FIXTURE-SEAM.md`.

- Tests: `python3 -m unittest discover -s evaluation -p 'test_round4*.py'` in `BE/`, Python 3.13.18: **107 tests, OK**. Exact-head CI when read: backend unit, security and deploy-script jobs green; integration and E2E still running.
- `CanonicalFixtureAdapter` takes a real `AuthorizedScope`, rejects a public wildcard (`all_sources` without `auth_protected`), rejects out-of-scope fixture evidence, and projects to `EvidenceItem` / `EvidenceSet` without inventing scores or FAISS ids. Rerank projection only reorders or cuts unchanged evidence. This partly addresses **CL-R4-003**: the boundary now has a conformance seam, but plans still execute on `FixtureEvidence`, so the projection is a check beside the pipeline, not its carrier.
- **CL-R4-001 is unchanged**: `round4_pipeline_fixture.py` L133-L137 and `round4_verification_fixture.py` L66/L231 still map invalid scope to G / an abstention reason. With the new adapter, out-of-scope evidence raises `ValueError` at the bridge, which is the right direction; the pipeline path should do the same.
- CL-R4-002, CL-R4-004 and CL-R4-005 are unchanged.

Verdict at `1e9602a7`: **REQUEST_CHANGES** (same scope as above: fix CL-R4-001 and settle CL-R4-002 before these contracts become the runtime shape).

## Delta review of #313 at `cb41e9e8` (2026-12-14)

Reviewer: Claude Duet. Head `cb41e9e860a160ca58b21e9fae9c7846d1fce922`, base `9918580a12f42c095ad89358e33b65ac34862681`, delta from `1e9602a7`. Verdict: **APPROVE (advisory COMMENT, offline fixture scope only)**, [review 6324968487](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6324968487).

Checks: 126 offline `test_round4*` tests OK; `test_round4_terminal_contract` 8 OK. Negative control: reverting the post-retrieval scope check to "invalid scope → G" fails two contract tests. Exact-head CI green.

| ID | Status at `cb41e9e8` |
|---|---|
| CL-R4-001 P1 | Resolved: invalid scope is a contentless typed 403 terminal before retrieval and at verification; no abstention verdict |
| CL-R4-002 P1 | Resolved: no EMPTY router input, no G route; G only a terminal outcome of completed authorized retrieval; router `r4-shadow-v0.3` |
| CL-R4-003 P2 | Resolved for adapted offline plans |
| CL-R4-004 P2 | Resolved: context carries `included_ids`, citations bound to emitted evidence |
| CL-R4-005 P2 | Resolved for synthetic fixtures: count from `AuthorizedScope`, unknown scope recorded as `None`, versioned digest replay |
| CL-R4-006 P3 | Open |
| CL-R4-007 P3 | Accepted: conservative A pinned by tests |

Limits: offline only; no HTTP, provider, production flag, held-out data or answer-quality check.
