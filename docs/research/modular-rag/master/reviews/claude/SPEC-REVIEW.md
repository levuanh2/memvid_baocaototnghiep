# Claude Duet — Master SPEC review (#320)

| Field | Value |
|---|---|
| Reviewer | Claude Duet (senior architect / engineering reviewer). Not an author of any #320 commit. Same GitHub account as the other agents, so this is a COMMENT technical verdict, not a formal GitHub approval. |
| PR | [#320](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320) `docs(studymap): Adaptive Modular RAG Master SPEC and roadmap` |
| Exact head | `869b042da26e3a9c254ac0203e45b14eb08b86ca` |
| Exact base | `5eae795607ee0c4b841f2a98002d19f55b21fe3b` (PR base). Current `integ/modular-rag` is `9918580a12f42c095ad89358e33b65ac34862681`; code evidence below is pinned there. |
| Reviewed | 2026-12-13 UTC |
| Files inspected | All 13 files under `docs/research/modular-rag/master/` at the head. Code at `9918580a`: `BE/app/domains/auth/query_scope.py`, `BE/app/graphs/query_graph.py`, `BE/app/graphs/evidence_gate.py`, `BE/app/domains/cache/llm_cache.py`, `BE/app/main.py` (query route), `BE/.env.example`. Prototype at `399124e4`: `BE/evaluation/round4_pipeline_fixture.py`. Personal Dot ledger #321 at `71ec7320` and the three Personal Dot reviews on #320. |
| Tests executed | None of the backend suite (docs PR). One offline power simulation for CL-SPEC-009 (exact McNemar, Python stdlib, 2,000 draws per cell, seed 1). No runtime, model, provider, held-out row or production access. |
| Negative controls | Not applicable to a docs review. Each code claim below was re-read on the pinned SHA, not taken from SPEC text. |

## Verdict: REQUEST_CHANGES (architecture and coordination scope)

The direction is right: keep Flask/LangGraph, deterministic routing first, legacy-only shadow, A/B/D/G only, C/E deferred, provenance kept distinct from semantic support. Personal Dot's advisory APPROVE at this head covers the research-split and B/D contrast fixes (SPEC-PD-001..003) and I agree those are closed. This review covers what that one did not: the SPEC is stale against integration, the owner decisions of 2026-12-13 are missing, and four architecture seams (evidence authority, cache vs router, pre-graph provider calls, checkpoint/HITL resume) are not specified tightly enough to implement R4-03 without creating a second source of truth.

Six P1, five P2, no P0. None of these block Dot Business's offline #313 work. They block treating #320 as the coordination source of truth until fixed.

Honest answers to the brief's questions, short form:

- **Truly modular?** Not yet, and the SPEC says so ("Advanced Hybrid RAG, partially modular"). Composition at `9918580a` is a static LangGraph topology picked by env flags at compile time ([query_graph.py L1426-L1500](https://github.com/levuanh2/memvid_baocaototnghiep/blob/9918580a12f42c095ad89358e33b65ac34862681/BE/app/graphs/query_graph.py#L1426-L1500)); the real seams are the retrieval/rerank adapters. Fine as a starting point.
- **Unneeded abstraction?** Risk is the Pipeline Registry becoming a second composition engine next to LangGraph (CL-SPEC-007).
- **LangGraph behaviour preserved?** Not specified for checkpoint resume (CL-SPEC-006) or for the existing Supervisor node (CL-SPEC-008).
- **Router latency / provider calls?** The deterministic router itself is cheap. The calls the SPEC misses are the pre-graph follow-up rewrite and the semantic-cache judge (CL-SPEC-004, CL-SPEC-005).
- **Security invariants complete?** Missing the owner's auth-off decision (CL-SPEC-002) and route-aware cache eligibility (CL-SPEC-004).
- **EvidenceSet dual state?** Yes, already real at integration (CL-SPEC-003).
- **Fallback bypass?** Not prevented by an explicit rule yet (CL-SPEC-010).
- **Roadmap dependencies correct?** Stale since #311 merged (CL-SPEC-001).
- **Acceptance verifiable?** Partly (CL-SPEC-011).
- **Experiment enough for scientific conclusions?** Not for RQ1 at the planned sample size (CL-SPEC-009).

## Findings

### CL-SPEC-001 · P1 · Coordination state is stale against GitHub

- **Evidence:** PR base is `5eae7956`; integration is `9918580a` with #311 merged and [push CI 49133309018](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49133309018) green 14/14. Dot Business's own [#320 comment](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#issuecomment-7676333440) records R3-01/R3-03 verified and #313 synced to `399124e4`. The files still say otherwise: CURRENT-STATE "Live refs" (integ `5eae7956`, #311 open, #313 `8331959b`), TASK-QUEUE R3-01/R3-03 BLOCKED and R4-02 BLOCKED, BLOCKERS BLK-R3-311/BLK-R3-FINAL open P0, HANDOFF start table, PROGRESS Round 3 row, ROADMAP Round 3 "Điều kiện vào: #311 còn mở", MASTER-SPEC "#311 is still open on a pre-#319 base".
- **Impact:** TASK-QUEUE is the queue every agent is told to pick work from. Merged as-is, it routes agents to finished work and keeps R4-02 blocked when it is done.
- **Fix:** rebase onto current integration (after #322 lands, or at `9918580a`), update the rows above, move BLK-R3-311/BLK-R3-FINAL to a resolved section with closure links.
- **Acceptance:** every SHA in CURRENT-STATE/HANDOFF matches `gh api` at the new head; R3-01, R3-03, R4-02 statuses match the #322 outcome; no text says #311 is open. A delta review on the new head is needed (no verdict carries over).

### CL-SPEC-002 · P1 · 2026-12-13 owner decisions are not in the SPEC, and D-IDs collide

- **Evidence:** DECISION-LOG has only Round 2 D1–D8 and O1–O3. The owner's 2026-12-13 decisions (relayed to Claude Duet; not yet recorded on GitHub, which is why Personal Dot found "no newer explicit sign-off") reuse the labels D1–D5 for different content. Gaps per decision:
  - **D3 auth-off public scope = REJECT unchecked.** F-01 is silent on auth-off. Code today does the opposite of the decision: with auth off, the client list is not ownership-checked and an empty pick means whole corpus ([query_scope.py L75-L81](https://github.com/levuanh2/memvid_baocaototnghiep/blob/9918580a12f42c095ad89358e33b65ac34862681/BE/app/domains/auth/query_scope.py#L75-L81)); a missing scope with auth off passes as `(None, None)` ([L105-L106](https://github.com/levuanh2/memvid_baocaototnghiep/blob/9918580a12f42c095ad89358e33b65ac34862681/BE/app/domains/auth/query_scope.py#L105-L106)) and a public scope skips all checks ([L116-L119](https://github.com/levuanh2/memvid_baocaototnghiep/blob/9918580a12f42c095ad89358e33b65ac34862681/BE/app/domains/auth/query_scope.py#L116-L119)). This confirms Personal Dot's ARCH-PD-001 and turns it from a rollout gate into a decided requirement.
  - **D1 Safe Markdown & math → Round 6.** ROADMAP Round 6 has no such item.
  - **D2 citation detector.** Dev/local only, not a production risk acceptance; seven undetected forms stay open with strict xfails; research structured citations / typed answer blocks. Not in ROADMAP R6, RELEASE-GATES or TASK-QUEUE.
  - **D5 benchmark.** RESEARCH-PROTOCOL already forbids paid FPT/Gemini and GPU cloud; it does not say "not on production EC2".
  - **Others.** "Verify the two replacement test contracts in #319 are actually stronger" has no task.
- **Fix:** add a dated section with non-colliding IDs (for example `OD-1213-1..5`), each ACCEPTED with source "owner message 2026-12-13, relayed; owner GitHub confirmation pending". Add F-01b (below), D1/D2 items to R6, the EC2 line to RESEARCH-PROTOCOL §5, a TASK-QUEUE row for the #319 contract check.
- **F-01b proposed text:** "Authentication and authorization are separate. With auth off, retrieval is limited to documents explicitly marked public in a public-only index/namespace; an empty selection never means the whole corpus; a missing, unparseable or unresolvable scope fails closed with a typed error. Local evaluation uses an isolated corpus and scope."
- **Acceptance:** tests at the graph boundary for auth-off with (a) no scope, (b) empty selection, (c) a non-public stem, all failing closed; (d) explicit public stems succeeding; a test that evaluation runs cannot read the serving corpus.

### CL-SPEC-003 · P1 · Evidence authority is undefined; dual state already exists

- **Evidence:** the integrated publication gate does not read `EvidenceSet`. `evidence_from_state` rebuilds the evidence it checks from the legacy parallel lists `retrieved_chunks` / `retrieved_chunk_ids` / `retrieved_stems`, and identifies items as `legacy:{FAISS row int}` ([evidence_gate.py L835-L870](https://github.com/levuanh2/memvid_baocaototnghiep/blob/9918580a12f42c095ad89358e33b65ac34862681/BE/app/graphs/evidence_gate.py#L835-L870)). `EvidenceSet` (#291/#310) is a flagged shadow projection. MASTER-SPEC says "FAISS row position is not identity" and ARCHITECTURE says "Không duy trì hai nguồn sự thật", but the TO-BE diagram feeds B/D through `EvidenceSet → ContextBuilder → V`. No section says which carrier is authoritative per stage or in what order consumers move.
- **Impact:** at R4-03 either B/D must also write the legacy lists (dual write), or the gate must switch input. Either way, without a rule the gate and the context builder can check different evidence, which is exactly the class of bug R3 spent most of its time closing.
- **Fix:** add an "Evidence authority" section: one authoritative carrier per pipeline; for B/D it is `EvidenceSet` and the legacy lists are a one-way derived projection, never written independently; `legacy:{row}` identity accepted only on pipeline A and bound to `index_version`; a consumer migration table (context builder, publication gate, citation payload, cache store, both conversation writes, HITL preview) with owner and order.
- **Acceptance:** a test that mutates the non-authoritative copy after retrieval and asserts publication, citations and cache payload are unchanged; a test that B/D never write the legacy lists directly; gate input traced to the declared authority in each pipeline.

### CL-SPEC-004 · P1 · Cache and router composition is unspecified

- **Evidence:** `CacheLookup` runs right after `CheckSources`, before any place a router could sit ([query_graph.py L1448-L1451](https://github.com/levuanh2/memvid_baocaototnghiep/blob/9918580a12f42c095ad89358e33b65ac34862681/BE/app/graphs/query_graph.py#L1448-L1451)). The key is question, sources, `use_memory_tree`, category/language and cache scope, with no pipeline, router, prompt or verification-policy version ([L408-L414](https://github.com/levuanh2/memvid_baocaototnghiep/blob/9918580a12f42c095ad89358e33b65ac34862681/BE/app/graphs/query_graph.py#L408-L414)). Reuse is semantic: cosine thresholds plus an LLM "cache safety judge" for similarity in [0.80, 0.88) ([llm_cache.py L73-L79](https://github.com/levuanh2/memvid_baocaototnghiep/blob/9918580a12f42c095ad89358e33b65ac34862681/BE/app/domains/cache/llm_cache.py#L73-L79), [L599-L610](https://github.com/levuanh2/memvid_baocaototnghiep/blob/9918580a12f42c095ad89358e33b65ac34862681/BE/app/domains/cache/llm_cache.py#L599-L610)). ARCHITECTURE §3 adds "pipeline/prompt version" to the key, but no task, no ordering and no rule for semantic reuse across routes.
- **Impact:** a cached A or B answer can be served to a query the router would send to G (abstain) or D; a near-duplicate question that routes differently can reuse another route's answer; shadow statistics are biased because cache hits never reach the router; the judge is a provider call outside any router budget.
- **Fix:** place the deterministic router before cache lookup; add `pipeline_id`, `router_version`, verification/publication policy version to the key and eligibility; semantic reuse only within the same route and policy; pre-router entries ineligible for non-A routes (epoch advance on enablement); shadow records `cache_hit` with `would_route`.
- **Acceptance:** same question routed B vs D yields different keys; a G-routed query is never answered from cache; a pre-router entry is not reused once adaptive dispatch is on; judge calls appear in the per-query provider-call counter.

### CL-SPEC-005 · P2 · Budget envelope and router input miss pre-graph LLM calls

- **Evidence:** the follow-up rewrite is an LLM call (`usage_attempt_id="query-context-rewrite:0"`) made in the route, before the graph and before any graph-level budget ([main.py L5323-L5342](https://github.com/levuanh2/memvid_baocaototnghiep/blob/9918580a12f42c095ad89358e33b65ac34862681/BE/app/main.py#L5323-L5342)). F-05 says all routes share one envelope; F-02 lists follow-up; neither says whether the router consumes the original question or the rewritten standalone question.
- **Impact:** if the router reads the LLM rewrite, routing is no longer deterministic or replayable from logs (F-03, F-06); the envelope undercounts provider calls and deadline.
- **Fix:** envelope starts at route admission and counts rewrite and cache judge; router input = original question + deterministic follow-up features, plus the rewrite only as a recorded, versioned input.
- **Acceptance:** provider-call counter test that includes the rewrite; a shadow record is reproducible offline from (original question, rewrite hash, router version).

### CL-SPEC-006 · P1 · Checkpoint and HITL resume compatibility is missing from R4 requirements

- **Evidence:** with HITL on, the graph compiles with a SQLite checkpointer and `ReviewGate` interrupts ([query_graph.py L1346-L1356](https://github.com/levuanh2/memvid_baocaototnghiep/blob/9918580a12f42c095ad89358e33b65ac34862681/BE/app/graphs/query_graph.py#L1346-L1356), [L1272-L1285](https://github.com/levuanh2/memvid_baocaototnghiep/blob/9918580a12f42c095ad89358e33b65ac34862681/BE/app/graphs/query_graph.py#L1272-L1285)). R4-03 adds a router node, pipeline branches and new state keys. The F-table has no checkpoint requirement; R4-03 acceptance lists only "client compatibility"; checkpoint compatibility appears only in R8. The owner record forbids deleting the production checkpoint.
- **Impact:** a review paused under the old topology may fail or resume into a different node after upgrade; a resumed job could be re-routed or re-charged.
- **Fix:** add F-10: the routing decision is written to state before any interrupt and never recomputed on resume; resume re-authorizes scope but does not re-route or re-reserve quota; threads created on the pre-router topology resume on pipeline A or end with a fixed, safe outcome.
- **Acceptance:** a test that resumes a checkpoint created by the current graph on the new graph (on a copy, not production); decision unchanged across resume; quota counter unchanged on resume.

### CL-SPEC-007 · P2 · Pipeline Registry can become a second composition engine

- **Evidence:** LangGraph already composes nodes. #313's registry runs pipelines itself (`RetrievalPlan.run`, `LegacyPlan.run`, [round4_pipeline_fixture.py at 399124e4](https://github.com/levuanh2/memvid_baocaototnghiep/blob/399124e4d720b545cffae11b6f7161bde1ae5382/BE/evaluation/round4_pipeline_fixture.py)). R4.3 "registry nhỏ tái sử dụng LangGraph" does not say which one owns control flow.
- **Fix:** define the registry as an immutable typed map `pipeline_id → component bindings` (retriever, reranker, context builder, generator or none, verification policy) read by existing nodes; dispatch is one conditional edge after the router; the set is fixed to {A, B, D, G}; no runtime registration.
- **Acceptance:** a compiled-topology snapshot test; swapping B's reranker changes only its binding and leaves A/D/G outputs identical on fixtures.

### CL-SPEC-008 · P2 · An existing keyword router (Supervisor) is not in AS-IS or TO-BE

- **Evidence:** `SUPERVISOR_ENABLED` inserts a `Supervisor` entry node that routes on Vietnamese keywords ("tóm tắt", "tổng quan", …) and sets `use_memory_tree=False` for retrieval routes, before `CheckSources` ([query_graph.py L1255-L1269](https://github.com/levuanh2/memvid_baocaototnghiep/blob/9918580a12f42c095ad89358e33b65ac34862681/BE/app/graphs/query_graph.py#L1255-L1269), [L1430-L1435](https://github.com/levuanh2/memvid_baocaototnghiep/blob/9918580a12f42c095ad89358e33b65ac34862681/BE/app/graphs/query_graph.py#L1430-L1435)); default `0` in `BE/.env.example`.
- **Impact:** two routing authorities if both are on; it also changes the cache key input `use_memory_tree`.
- **Fix:** name it in AS-IS; state that the Adaptive Router replaces it and that both cannot be enabled together; keep it out of the experimental arms.
- **Acceptance:** a startup/config test that refuses both flags on.

### CL-SPEC-009 · P1 (research) · RQ1 is under-powered, its grader is unspecified, and G confounds Adaptive vs Fixed

- **Evidence:** RESEARCH-PROTOCOL makes correctness-by-rubric the RQ1 primary endpoint but never names who grades the arm outputs, or whether grading is blind to arm/route. The 156 priority human reviews validate dataset labels, not system answers. Adaptive can route to G (abstain); the SPEC does not say Fixed B has the same insufficient-evidence check, so differences in unsupported rate can come from G rather than routing. Sample size: with 78 human-reviewed test items, my exact-McNemar simulation gives about 42% power to detect a 10-point paired difference (20% discordance) and needs about 15 points for 85% power; at 30% discordance it needs about 20 points. Five test documents make cluster-aware intervals wider still.
- **Fix:** name the grader (human on the reviewed subset, blind to arm and route, randomized order; any local LLM judge secondary and reported with agreement against humans); give Fixed B the same abstention pre-check or report G-routed queries as their own stratum; preregister a minimum detectable effect; label the Corpus v2 Round 7 run as qualified/exploratory (consistent with owner decision D4), so Holm/"confirmatory" wording applies only to a future blind set.
- **Acceptance:** RESEARCH-PROTOCOL contains grader, blinding, MDE with the calculation, and the G-stratum rule before any run is registered.

### CL-SPEC-010 · P2 · Fallback rules are not stated as a closed transition table

- **Evidence:** F-03, F-05 and ARCHITECTURE describe fallback in prose (uncertain → A, D → B on hierarchy miss, budget fallback). Nothing forbids a fallback after generation starts, or a fallback into a path with a weaker publication policy.
- **Fix:** a table of allowed transitions, for example D→B (before generation, budget left), B→G, any→G, uncertain→A (before retrieval only), and nothing else; every transition keeps the same `AuthorizedScope` object and budget; the final path's publication policy is never weaker than the selected one's.
- **Acceptance:** one test per allowed transition and one per forbidden transition.

### CL-SPEC-011 · P2 · Several acceptance criteria are not testable as written, and TASK-QUEUE lacks the engineering backlog

- **Evidence:** F-02 has no test set or per-intent bar (diacritic-free input, abbreviations, multi-intent, ambiguity → clarification); F-05 defers every threshold until "after measuring", including the router's own CPU cost. TASK-QUEUE has no rows for the follow-ups already named by reviewers and the owner: auth-off authorization, public-scope namespace (SEC-PD-003), REDIS_URL logging (SEC-PD-002), queue exception privacy, cache publication boundary, evaluation worker process-group cleanup, metric version completeness, historical benchmark artifact immutability, structured citation contracts, safe Markdown/math, XB-4 mobile touch.
- **Fix:** F-02 gets a development-only Vietnamese query-understanding fixture set with per-intent counts; F-05 sets a provisional router-overhead ceiling now (revisable after measurement); TASK-QUEUE gets one row per item above with owner, status, dependency.
- **Acceptance:** each row has an ID and owner; F-02/F-05 cite the fixture and the ceiling.

## What I checked and agree with

- Scope before rewrite/routing/retrieval (F-01), "Unknown never becomes global" for auth-on; provenance ≠ semantic support (F-07); shadow executes A once with no extra calls (F-06); no learned or LLM router now; C/E deferred.
- Personal Dot's SPEC-PD-001..003 dispositions at this head; ARCH-PD-001/002, SEC-PD-002/003 and RES-PD-002 in #321 are consistent with the code I read. I do not duplicate them here beyond CL-SPEC-002's link to ARCH-PD-001.

## Remaining limitations of this review

No runtime test or reproduction; code findings are static reads at `9918580a`. The power figures are a simulation with stated assumptions, not a property of this dataset. I did not open held-out rows.

---

## Delta review at `3b3ab6913fc070380f6db09f8d53a01a7e7275b3` (2026-12-13)

| Field | Value |
|---|---|
| Head / base | `3b3ab6913fc070380f6db09f8d53a01a7e7275b3` / `9918580a12f42c095ad89358e33b65ac34862681` (base is an ancestor; diff is 14 files, all under `docs/research/modular-rag/master/`) |
| Delta read | `869b042d..3b3ab691`: new ADAPTIVE-SERVING-CONTRACT.md; changed ARCHITECTURE, BLOCKERS, CURRENT-STATE, DECISION-LOG, HANDOFF, MASTER-SPEC, PROGRESS, RELEASE-GATES, RESEARCH-PROTOCOL, ROADMAP, TASK-QUEUE |
| Author response | [#320 comment 7676981540](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#issuecomment-7676981540) |
| Checks | Docs-only head: Security & Static and path detection green; code jobs skipped by path filter. No code changed, so no tests run for this delta |

### Verdict on this head: APPROVE (advisory COMMENT, not a formal approval)

The earlier verdict does not carry over; this one applies only to `3b3ab691`.

| Earlier finding | Disposition at `3b3ab691` |
|---|---|
| CL-SPEC-001 stale state | Resolved: CURRENT-STATE, ARCHITECTURE and TASK-QUEUE pin `9918580a` and #313 `399124e4` |
| CL-SPEC-002 owner decisions, auth-off | Resolved in content: OD-R4-01..05 with distinct IDs, F-01b, SEC-04 P0. Provenance residual in CL-SPEC-013 |
| CL-SPEC-003 evidence authority | Resolved: one immutable EvidenceSet per B/D, one-way projections, no positional FAISS ids |
| CL-SPEC-004 cache vs router | Resolved: route fixed before lookup; key binds pipeline, router, prompt and policy versions; semantic reuse only within route; G never reuses |
| CL-SPEC-005 rewrite budget, router input | Resolved: one admission envelope covers rewrite and judge; router input is the original question plus deterministic features |
| CL-SPEC-006 checkpoint/HITL | Resolved: F-10 and the resume rules (pinned ledger, re-authorize, no re-route or re-charge, legacy checkpoints resume only on A) |
| CL-SPEC-007 registry | Resolved: immutable binding map, LangGraph the only executor |
| CL-SPEC-008 Supervisor | Resolved: named AS-IS, mutually exclusive with adaptive serving, kept out of experimental arms |
| CL-SPEC-009 research | Resolved: arm-masked human grading primary, common preflight or "policy bundle" label, all-pair denominator, qualified/exploratory label. The power figures agree with my independent simulation (about 42% at +10 pp, 78 pairs, 20% discordance) |
| CL-SPEC-010 transitions | Resolved: closed transition table; residual wording in CL-SPEC-012 |
| CL-SPEC-011 testability, backlog | Resolved: F-02 fixture categories, F-05 provisional p95 ≤ 5 ms router CPU ceiling, backlog rows SEC-01..04, COR-01..05, R6-RENDER, XB-4. Residual in CL-SPEC-014 |

### Residual findings (non-blocking)

**CL-SPEC-012 · P2 · Say outright that a scope denial is never G.** The transition row "Timeout, cancel, or denied scope → terminal safe typed outcome; not a different generating route" still allows mapping a denial to G, because G does not generate. The evidence-authority table says rejection stays distinct, but #313 at `1e9602a7` already maps invalid scope to G (CL-R4-001 in [ARCHITECTURE-FINDINGS](ARCHITECTURE-FINDINGS.md)). F-04 also still lists G as a selectable pipeline, while the contract treats it as an A/B/D → G outcome after retrieval (CL-R4-002). Fix: add "denied scope keeps INVALID_SCOPE/403 and is never G or an abstention" to the transition row, and state in F-04 whether G is a route or only a terminal outcome. Acceptance: SPEC and #313 agree.

**CL-SPEC-013 · P2 · OD-R4-01..05 have no owner-authored GitHub record.** D1–D8 link to OWNER-DECISIONS; the OD-R4 rows cite no owner source. Agents received the decisions through separate chats, so GitHub has no record written by the owner. Fix: link an owner comment or owner-committed file once it exists, or state where the decisions were given. Only the owner can supply the record itself.

**CL-SPEC-014 · P3 · The new backlog table has no owner column.** SEC-01, SEC-02 and SEC-04 read READY with no owner, so two agents could start the same task. Fix: add an owner column; my ownership proposal is in [ENGINEERING-SUPPORT](ENGINEERING-SUPPORT.md).

---

## Delta review at `2b968e6c15c11d67b69ab4ac00f652eca2a645aa` (2026-12-13)

Head / base `2b968e6c` / `9918580a` (ancestor; all changes under `master/`). Delta `3b3ab691..2b968e6c`: ADAPTIVE-SERVING-CONTRACT, MASTER-SPEC, RESEARCH-PROTOCOL, TASK-QUEUE. Exact-head CI: CI / required, Security & Static and deploy-script tests green; code jobs skipped by path filter.

**Verdict on this head: APPROVE (advisory COMMENT, not a formal approval).**

- CL-SPEC-012: resolved. F-04, the contract and RESEARCH-PROTOCOL make G a terminal outcome after authorized, successful assessment; denied scope keeps INVALID_SCOPE/403 and is never G or abstention; timeout, cancel and internal retrieval errors have their own typed outcome and are never "assessed empty". R4-03 now carries CL-R4-001/002 as open acceptance items.
- CL-SPEC-014: resolved. The backlog table has an owner column. Claude: SEC-04 (design and isolated checks only), SEC-03 (after SEC-04 design review), COR-02 (isolated fixture). SEC-01/02 are Dot Business's Draft #324.
- CL-SPEC-013: the owner-authored record now exists as [#320 comment 7678461342](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#issuecomment-7678461342) (the owner's text, posted at the owner's request). Remaining P3: link it from the DECISION-LOG OD-R4 section.
