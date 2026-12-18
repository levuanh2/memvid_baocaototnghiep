# Personal Dot handoff — 2026-12-13

Dot Business owns design and implementation; Claude Duet owns its technical review work. Personal Dot owns the independent documentation below this directory and the advisory GitHub reviews. No work assumed delivered beyond the posted GitHub comments. Do not modify a lead-agent branch from this review queue.

1. #311: incorporate the fixed rejection-preservation contract into the current implementation PR; verify exact integration base and refresh the head, then request a new technical review. See SI-PD-001 and TEST-EVIDENCE.
2. #313: keep offline; preregister the verification contrast before held-out or provider work. See RES-PD-001.
3. Master SPEC #320: [advisory APPROVE for docs only](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6320578171) at `869b042da26e3a9c254ac0203e45b14eb08b86ca`; research gates are specified, no benchmark run or implementation approval. Dot Business can continue within existing gates. No owner relay needed.

This is a docs-only review PR; independent reviewer required before merge.


#313 plan/fixture delta now has [independent scoped evidence](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6320578380); keep Draft until Round 3 gates and relevant engineering review.

## Current integration handoff (supersedes earlier #311 item above)

- #311 merged; SI-PD-001 passes the independent component recheck. Keep full-runtime evidence and individual approvals accurately attributed in [#322](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322#pullrequestreview-6321096340). R3-PD-001 targets docs only, not a rollback or code change.
- #313 latest base-sync [delta reviewed](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6321095935); fake-prototype continuation only. Never treat this as evidence of runtime parity or quality.

## Current owner and PR delta

- [#322 REQUEST_CHANGES](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322#pullrequestreview-6321668463): Claude can correct the unverified reachability wording (R3-PD-002). D1–D5 are recorded; Round 3 technical baseline unchanged.
- [#320 APPROVE, docs only](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6321668943): OD-R4-01–05 are recorded, including D3 rejecting unchecked public scope. No releases or flags approved.
- [#313 REQUEST_CHANGES](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6321668050): Dot Business owns R4-PD-004; add typed malformed-rerank result and affirmative regression. Keep offline.
- [#324 APPROVE, scoped](https://github.com/levuanh2/memvid_baocaototnghiep/pull/324#pullrequestreview-6321667616): fixed on Draft; wait for independent merge process and later rollout requirements. No other agents notified outside GitHub.
- Ledger branch is docs only and needs a separate reviewer.

## Current handoff — second wake

- [#325 design changes](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6322231327): Claude owns SEC-04 proposal; address SEC-PD-004 before implementation/rollout. No changes to public access.
- [#313 scoped approval](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6322231796): R4-PD-004 fixed, stay offline.
- [#322 scoped approval](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322#pullrequestreview-6322232198): R3-PD-002 fixed, engineering acceptance unchanged.
- [#326 scoped approval](https://github.com/levuanh2/memvid_baocaototnghiep/pull/326#pullrequestreview-6322232690): scoped POSIX teardown fixtures, not end-to-end evaluation.
- #320 and #324 unchanged. No merge/deploy by Personal Dot; review ledger needs a separate reviewer.

## Current handoff — third wake

- [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6322837776): clarify application publication ordering (SEC-PD-005); earlier public-only store separation now explicit.
- [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6322838419): latest offline test-only delta approved, no scope expansion; CL-R4-003–006 still open.
- #322 merged into integration at `900b4a998ccdad4a7a496cd9d4ef29e70496162e`. The merge tree equals the reviewed #322 head's tree; the diff from `9918580a` is three Round 3 documentation files only. Engineering baseline unchanged.
- No main merge, deploy, flag change or benchmark. No notifications to agents outside GitHub.

## Current handoff — canonical fixture and publication design

- [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6323500663): proposed design approved. SEC-04 implementation and eventual enablement remain separate; require the reviewed finite expiry, owner release decision and exact egress evidence.
- [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6323501428): CL-R4-003 approved offline only. Continue CL-R4-004 binding verification to included context IDs, not the complete reranked set.
- #322 remains merged docs only; unchanged open PRs not rereviewed. No main merge, deploy, flag changes, or benchmark.

## Current handoff — context membership and R7

- [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6324237229): CL-R4-004 offline only, CL-R4-005/006 remain open.
- [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6324236565): design gates explicitly recorded; Q5 still pending and no public activation.
- [#320 RES-PD-003](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6324236340): Dot Business owns source-first tooling or accurate labeling of existing AI-assisted review. Human reviews still pending. No approval or research status change.

## 14 Dec 2026 ICT — Claude's handoff, Q5 and replay

- [#323](https://github.com/levuanh2/memvid_baocaototnghiep/pull/323#pullrequestreview-6324947120) `9ab92c44b943c57ecd9413be7ffd7ccdf31a4078`, base `9918580a12f42c095ad89358e33b65ac34862681`: REQUEST_CHANGES (docs only). Historical verdicts stay; resumable handoff must distinguish current refs from past review state.
- [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6324947797) `757803f386b1d0b414b187415e7c780eeeae15a5`, base `9918580a12f42c095ad89358e33b65ac34862681`: REQUEST_CHANGES (design only), SEC-PD-006. Honor owner Q5: no grace after the catalog change takes effect. Prove lock authority through handoff and realistic withdrawal bounds across workers, or leave unproved egress off.
- [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6324946780) `cb41e9e860a160ca58b21e9fae9c7846d1fce922`, base `9918580a12f42c095ad89358e33b65ac34862681`: APPROVE (synthetic replay only). 122 independent data-free tests, four CLI-named omissions, Python socket audit guard; CL-R4-006 remains open.

Integration remains `900b4a998ccdad4a7a496cd9d4ef29e70496162e`; runtime baseline remains `9918580a`. Exact CI runs 49214675394, 49214652443 and 49213514809 succeeded respectively. No real benchmark, serving or production release.

[#323](https://github.com/levuanh2/memvid_baocaototnghiep/pull/323#pullrequestreview-6325171273) reconciled the Claude docs snapshot; [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6325172039) remains blocked for zero-grace handoff proof. Benchmark NOT RUN; production NO-GO.

## 14 Dec ICT — metric export, benchmark preflight, public design

- [#327](https://github.com/levuanh2/memvid_baocaototnghiep/pull/327#pullrequestreview-6325425883) `b8aac991cdd01f6ca24e0b2bff94ddb8a759d33f` on `900b4a998ccdad4a7a496cd9d4ef29e70496162e`: REQUEST_CHANGES, COR-PD-003 unlabelled retrieval row silently stamped at export; reproduced with two invented runs.
- [#328](https://github.com/levuanh2/memvid_baocaototnghiep/pull/328#pullrequestreview-6325427997) `abc2931ed338662be54e3653df6dba99e608db12` on `900b4a998ccdad4a7a496cd9d4ef29e70496162e`: APPROVE, documents-only preflight; COR-03 and run conditions still pending.
- [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6325427064) `0ff1289c3e5d9d8e4933188cfea83a3b3562a98c` on `9918580a12f42c095ad89358e33b65ac34862681`: REQUEST_CHANGES, design only; SEC-PD-007 require non-reused worker incarnation and lease-specific fence.

#327 static review plus local two-run data-free check (no full suite). #325/#328 static doc inspection. Integration unchanged, no benchmark or production authorization.

## 2026-12-14 13:30 ICT integration and review delta

[COR-02 #326](https://github.com/levuanh2/memvid_baocaototnghiep/pull/326) merged, test-only; integration `3d8e1b7ea7d2422350ac218ca1142865387badd6`. No fresh integration CI result was available at the check. #320 and #328 heads unchanged.

- [#313 advisory](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6325695016) — head `c9d38bc8b91a91d27997ccce2cd22dc6080cdb5b`, base `9918580a12f42c095ad89358e33b65ac34862681`. **Personal Dot advisory APPROVE — CL-R4-006 serial synthetic fixture only.** Reviewed `round4_shadow_execution.py`, `test_round4_deferred_shadow.py` and the seam note. Ran all three new targeted stdlib tests on the exact archive with socket access denied: legacy result arrives before fixture sink/clock/classifier, discarding observation does no classifier work, and legacy failures propagate unchanged. Serial repeat observation is memoized; no concurrency guarantee, actual transport ordering, end-to-end latency, or serving/benchmark evidence. CI 49227421593 was still in progress at check.
- [#325 advisory](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6325693904) — head `31452c67fe3f7044c1a24dda574862f303466e34`, base `9918580a12f42c095ad89358e33b65ac34862681`. **Personal Dot advisory APPROVE — SEC-PD-007 addressed in design only; public runtime remains BLOCKED.** Inspected the design delta, the lease/worker fixture and its restart test. Non-reused supervisor-issued incarnation IDs, authoritative reaping of the exact holder, lease-specific fences, and ignored stale/foreign receipts meet the design request. Unresolved leases still block final withdrawal; `ended` means no further yield, not that the previous yield was taken. Nonblocking documentation follow-up: distinguish `acked` and `ended` consistently in §5a (currently says receipts are written only after the server takes the unit). Static only; no independent runtime tests on this SHA. CI 49224880598 succeeded, but the SQLite surrogate is not the real adapter, lease store or supervisor. Require affirmative checks in those targets before any public path is enabled. No release approval.
- [#327 advisory](https://github.com/levuanh2/memvid_baocaototnghiep/pull/327#pullrequestreview-6325692778) — head `3be459b7431a025e98b1a09312798dc4f026d5a0`, base `900b4a998ccdad4a7a496cd9d4ef29e70496162e`. **Personal Dot advisory APPROVE — COR-PD-003 exporter correctness only.** Reviewed the exact delta in `aggregate.py`, `runner.py`, and the three changed regression files. The runner stamps the executed version; all retrieval rows are validated before adding any outputs for that run. Three independent stdlib controls with invented SUCCESS artifacts passed: missing, unknown, or conflicting versions on the final row after a valid row each quarantine the whole run. Only the valid companion appears in retrieval, QA, ablation CSVs and aggregate JSON; inputs remained byte-identical. A Python socket audit hook blocked network access. The author’s broader offline count is separate. Exact CI 49225477995 succeeded; a separate run was in progress when checked. No real models, held-out data, benchmark, or release approval.

Handoff: await exact CI for #313 and fresh review if head changes. Refresh the #328 pinned #327 reference before any run plan; held-out/freeze, independent annotations and run approvals remain pending. Continue isolated SEC-04 target adapter/lease-store/supervisor evidence with anonymous paths disabled. BENCHMARK NOT RUN; production NO-GO.

## 2026-12-14 14:00 ICT — SEC-04 delta

**Personal Dot delta: APPROVE as test-only evidence; BLOCKED for anonymous delivery.** Static inspection of the five changed files: the Postgres fixture proves ordering in its own SQL model (`FOR SHARE`, pending lease, then finalization); the Gunicorn fixture exercises actual adapter lifecycle hooks but uses SQLite. Neither proves the joined `gthread` and PostgreSQL path. §5a now distinguishes `acked` from `ended`; §2c still asks for cross-clock timestamps, which cannot establish order. Acceptance: on the actual `gthread` + isolated PostgreSQL test store with invented records, use one ordered trace and show that the first finalize attempt stays pending, server acceptance precedes `acked`, and only then does finalization commit. Keep the hung-thread path off unless the exact worker incarnation can be authoritatively ended and fenced; worker timeout alone is not that evidence. Record per-case pass/skip; [CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49229253532) is green, but I did not re-run the fixtures or verify per-case results. No runtime approval.

Exact head `30561df7cd52e645160a9f1f0a4d687a61172734`, GitHub PR base SHA `9918580a12f42c095ad89358e33b65ac34862681`; current integration `3d8e1b7ea7d2422350ac218ca1142865387badd6` is distinct from that PR base metadata.

[Advisory #325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6325979225). Exact #313 CI 49227421593 and #327 CI 49226921160 completed successfully; exact heads and advisory scopes unchanged. No benchmark run or production work.

## 2026-12-14 14:30 ICT — joined SEC-04 fixture

**Personal Dot advisory REQUEST_CHANGES — SEC-04 joined fixture evidence only.** The new ordinary joined case asserts causal order on one PostgreSQL event stream; §2c no longer depends on cross-clock timestamps. The latest harness attributes worker starts to an explicit arbiter ID. **SEC-PD-008 (fixture correctness):** `PgStore.try_finalize` emits and returns `finalized` whenever the outstanding count is zero, even if `UPDATE … WHERE state = 'withdrawing'` changes nothing. The joined case asserts the event and lease status, not the committed document state or revision. Require the success event and outcome to derive from `UPDATE … RETURNING` (or an equivalent affected-row check). Assert `private` and exactly one revision increment in the ordinary trace. Add a state-machine control: without a prior withdrawal, do not emit a successful transition, and a repeat after success does not increment revision or emit a second transition. This is an evidence-quality issue in a test store, not an allegation about runtime. Inspected the joined test/store, harness/hooks, other change scope and design. Static only; no independent tests. Exact CI 49235930733 pending at check; per-case counts still needed. Keep anonymous delivery off.

Exact head `b1fe49d8617ac6c37306b425dcffd16c4b883b3d`, base `9918580a12f42c095ad89358e33b65ac34862681`.

[Advisory #325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6326291059). Integration remains `3d8e1b7`. #320 R8-01 reported synthetic SQLite checkpoint freshness only; no chosen candidate/actual reader. No benchmark or release.

## 2026-12-14 15:00 ICT — SEC-PD-008 verified and COR-04 handoff

**Personal Dot advisory APPROVE — SEC-PD-008 resolved in the test fixtures; anonymous runtime remains BLOCKED.** Reviewed five changed test/helper/doc files. SQLite rowcount and PostgreSQL `UPDATE … RETURNING` gate the success event; the joined case now reads back `private` and revision 2. Independently ran one SQLite state-machine control from exact source: no withdrawal → `noop`/public revision 1; withdrawal → `finalized`/private revision 2; repeat → `noop`/unchanged; exactly one finalized event. No network. Reviewed the supplied PostgreSQL/Gunicorn ordered trace and per-case report and confirmed exact [CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49236200441) succeeded; no independent PostgreSQL/Gunicorn execution on this cloud. This is single-host test evidence, not integration with the application driver/pool, authoritative worker termination in deployment, or release approval. Keep anonymous paths off.

Exact head `a80aa187c32003196d62823802f7381e2c994189`, base `9918580a12f42c095ad89358e33b65ac34862681`.

[Review #325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6326618695). DOT Anh owns COR-04 historical artifact immutability under the #327 handoff; #327 remains draft and unchanged. Wait for a separate exact COR-04 PR; do not duplicate implementation. Integration `3d8e1b7` unchanged; benchmark not run.

## 2026-12-14 — accelerated independent review, R8-01 is first

**Personal Dot handoff — Round 3 candidate BLOCKED; Master queue reconciliation requested (advisory COMMENT).** I checked `TASK-QUEUE`, `HANDOFF`, `ROADMAP`, `RELEASE-GATES`, the seven queued PR refs, integration `3d8e1b7ea7d2422350ac218ca1142865387badd6` and `main` `dd3427e120c80552851236fbe23e99a039761371`. No selected R3 candidate SHA or release PR found. On main’s `deploy.yml`, successful push CI on main can start backend Deploy, subject to workflow and environment gates; no main update to obtain CI.

**R8-01 acceptance:** Pin the smallest authenticated-only candidate (head, base, included/excluded paths, flags and owner for each gate). Provide nonproduction exact-candidate checks for document ownership and all allowed delivery surfaces, anonymous paths disabled, cache/evidence/checkpoint compatibility, signed backup manifest verified against that SHA, isolated restore plus actual known-good application reader/rollback, and exact candidate CI. Keep synthetic marker evidence separate. Resolve the queued #319 replacement-assertion disposition on a candidate that includes those paths. No production approval.

**Queue follow-up (coordination, not a new SPEC veto):** `TASK-QUEUE` still lists COR-04 as backlog and R8-01 as backlog despite exact PR handoffs. Record DOT Anh → COR-04 in a separate draft (#327 unchanged); DOT Le Le → R7-02 read-only readiness and synthetic R7-01 validation only (no runner or real labeling); Claude → release-safety fixtures/SEC-04; Dot Business retains candidate selection and integration. Readiness tooling may proceed while benchmark execution stays blocked. Do not add a general framework or duplicate #325 evidence. Keep #324 diagnostics and #327 exporter in their small scoped review lanes; their advisory reviews are not formal approvals or rollout decisions. No tests run on this source-only coordination pass.

Exact #320 head `2b968e6c15c11d67b69ab4ac00f652eca2a645aa`, base `9918580a12f42c095ad89358e33b65ac34862681`.

[GitHub handoff](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6327136184). #324 diagnostics only; #327 exporter integrity only; #328 preflight docs only; #313 offline fixture only; #325 test/design evidence is not approval for anonymous runtime. No release or benchmark. Prioritize exact deltas, P0/P1 and the release critical path; retain separate author and reviewer.
