# Personal Dot review ledger

| PR | Exact head | Exact reported PR base | Technical verdict | GitHub record |
| --- | --- | --- | --- | --- |
| #322 delta | `d407a6a51f8d70c6dc20ffb045995012b5eb7f3e` | `9918580a12f42c095ad89358e33b65ac34862681` | APPROVE docs only; R3-PD-001 closed | [Exact advisory comment](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322#pullrequestreview-6321143042) |
| #320 follow-up | `869b042da26e3a9c254ac0203e45b14eb08b86ca` | `5eae795607ee0c4b841f2a98002d19f55b21fe3b` | Docs APPROVE unchanged; rollout & benchmark BLOCKED | [Architecture/research review](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6321143525) |
| #322 | `6ef20aafbd5dd1e392ff2442873b2e95417dd83e` | `9918580a12f42c095ad89358e33b65ac34862681` | REQUEST_CHANGES (evidence attribution in closeout docs) | [Advisory comment](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322#pullrequestreview-6321096340) |
| #311 integrated | `323aadb69c8050e1a3fa427ee3b491a7e326607f` | `5eae795607ee0c4b841f2a98002d19f55b21fe3b` | SI-PD-001 fixed at `9918580a12f42c095ad89358e33b65ac34862681` (three offline component checks, not full approval) | [Integrated result](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322#pullrequestreview-6321096340) |
| #313 base-sync | `399124e4d720b545cffae11b6f7161bde1ae5382` | `9918580a12f42c095ad89358e33b65ac34862681` | APPROVE scoped offline sync; benchmark/serving BLOCKED | [Advisory comment](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6321095935) |
| #320 delta | `869b042da26e3a9c254ac0203e45b14eb08b86ca` | `5eae795607ee0c4b841f2a98002d19f55b21fe3b` | APPROVE docs only; SPEC-PD-001/002/003 closed in docs | [Advisory comment](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6320578171) |
| #313 delta | `b705a878bc7443684fbb5ef74ed0b65b6e837e9a` | `dc01cb74d7d8fc10ab7d83d754ccd9188a911620` | APPROVE offline fixture/research-contract delta only; benchmark/serving BLOCKED | [Advisory comment](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6320578380) |
| #320 | `76a9fa1ddebc1b9bad5df804ae5ea79eea6b5843` | `5eae795607ee0c4b841f2a98002d19f55b21fe3b` | REQUEST_CHANGES (SPEC research contract) | [Advisory comment](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6320530078) |
| #311 | `5b690bcfad84ad7465a72672f4daa4ff298e8f1d` | `38edf6193ee841821096518ff61c82ae814bfb4c` | REQUEST_CHANGES on composition with integration `5eae795607ee0c4b841f2a98002d19f55b21fe3b` | [Advisory comment](https://github.com/levuanh2/memvid_baocaototnghiep/pull/311#pullrequestreview-6320480316) |
| #313 | `8331959b4370ed3a8a8a4868594e6a5a35ccb975` | `dc01cb74d7d8fc10ab7d83d754ccd9188a911620` | BLOCKED as quality/rollout evidence; offline Draft can continue | [Research comment](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6320480681) |

#311 inspected query_graph.py, evidence_gate.py, state.py and main.py. #313 inspected benchmark plan, scope-correction/audit/handoff, fixture/composition, router/shadow evaluator and metric schema/tests. See TEST-EVIDENCE for test scope. Findings split into status-contract correctness (SI-PD-001), architecture boundary (ARCHITECTURE-REVIEW), and research methodology (RES-PD-001). Comments are advisory, not GitHub approval. Reuse **neither** verdict nor approval for a new head or changed relevant dependency.

#320 inspected all 13 Master files, the pinned candidate builder/manifest, and #313 at `b705a878`. Exact docs CI 49124822511: 4 successful, 10 skipped. Independent cloud check: docs-only scope, clean diff, balanced fences, tracked artifact path metadata. No holdout rows read, runtime tests, or production evidence. See SPEC-PD-001 through -003 in SPEC-REVIEW.


Latest #320 reviews 10 changed Master docs against `76a9fa1`; required docs CI 49125869338 (4 successful, 10 skipped). Latest #313 reviewed scoped plan and parity/routing metadata/token budget fixture tests only, 16 independent passes; no broader technical approval. See TEST-EVIDENCE. #311 unchanged.

#322 delta: two documentation files; verified both raw CI job summaries (each 4574 pass, 103 skip, 7 xfail) and separate job/run provenance. Exact docs CI 49139256821 passed (4 success/10 skipped). #313 still Draft at `399124e4d720b545cffae11b6f7161bde1ae5382` on `9918580a12f42c095ad89358e33b65ac34862681`; no new head or dependency, so retain the previously posted 101-test scoped verdict and do not re-post.

## 2026-12-14 ICT — current exact-head delta reviews

All use base `9918580a12f42c095ad89358e33b65ac34862681`. Scoped technical verdicts are GitHub COMMENTs, not formal approval. Older verdicts are historical.

| PR | Reviewed exact head | Verdict / evidence |
|---|---|---|
| [#324](https://github.com/levuanh2/memvid_baocaototnghiep/pull/324#pullrequestreview-6321667616) | `6258aad088f2e635e40785fb0e6754b88757d94d` | APPROVE, scoped Redis/queue diagnostics; six independent checks, CI 7 passed / 7 skipped |
| [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6321668050) | `2172d8e5922830385bea1f62e0d8b0c0887373f5` | REQUEST_CHANGES, R4-PD-004; 110 data-free passes plus independent wrong-shape failure, CI 7 passed / 7 skipped |
| [#322](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322#pullrequestreview-6321668463) | `528053ebd945779fef002c09d3668ba1bddc4463` | REQUEST_CHANGES, R3-PD-002 ledger correction; three document delta, CI 4 passed / 10 skipped |
| [#320](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6321668943) | `2b968e6c15c11d67b69ab4ac00f652eca2a645aa` | APPROVE, documents only; decision/research/serving-contract delta, CI 4 passed / 10 skipped |

## 14 Dec 2026 ICT — second wake

Base for each row: `9918580a12f42c095ad89358e33b65ac34862681`. Advisory exact-head review; no older verdict transfers.

| PR | Head | Scope and decision |
|---|---|---|
| [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6322231327) | `16225e583d3adcdb58856952ab070d5cd0ea53be` | REQUEST_CHANGES, SEC-PD-004 design; public-only storage/index and revision agreement missing |
| [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6322231796) | `78a61079c4828497e5b59461c182a0a879579cd6` | APPROVE offline only, R4-PD-004 resolved; 111 independent fixture tests |
| [#322](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322#pullrequestreview-6322232198) | `034873bbab5216dc6f1c77644d1bd04d05773e9b` | APPROVE documents only, R3-PD-002 resolved |
| [#326](https://github.com/levuanh2/memvid_baocaototnghiep/pull/326#pullrequestreview-6322232690) | `10a7aa22d22fdf23e78104336b028d7f1dd3ecd6` | APPROVE scoped POSIX test coverage; three independent controls |

#320 and #324 unchanged. No runtime/benchmark or production approval.

## 14 Dec 2026 ICT — public design and Round 4 regression

| PR | Exact head | PR base | Verdict |
|---|---|---|---|
| [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6322837776) | `dcb86903104cca47be3b3019e7455fbbdd96aa03` | `9918580a12f42c095ad89358e33b65ac34862681` | REQUEST_CHANGES (design only; SEC-PD-005 publication boundary) |
| [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6322838419) | `5a88154a1b745fd2847accee446fd45276eeedc1` | `9918580a12f42c095ad89358e33b65ac34862681` | APPROVE (offline VN test-only delta; 112 data-free tests) |

#322 merged into integration at `900b4a998ccdad4a7a496cd9d4ef29e70496162e`. The merge tree equals the reviewed #322 head's tree; the diff from `9918580a` is three Round 3 documentation files only. Engineering baseline unchanged. #320, #324 and #326 unchanged.

## 14 Dec 2026 ICT — publication design and canonical fixture

| PR | Exact head | PR base | Technical verdict |
|---|---|---|---|
| [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6323500663) | `d9021f786c022252c521caf0c0aa02f33dd4a2af` | `9918580a12f42c095ad89358e33b65ac34862681` | APPROVE proposed design only; SEC-PD-005 addressed as design, no implementation proof |
| [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6323501428) | `49341ff15aaf9efef3048104ba432a61040b6ad0` | `9918580a12f42c095ad89358e33b65ac34862681` | APPROVE offline CL-R4-003 only; 115 independent tests; CL-R4-004 remains open |

Integration remained `900b4a998ccdad4a7a496cd9d4ef29e70496162e`. No change to #320, #324 or #326.

## 14 Dec 2026 ICT — context membership and R7 tooling

| PR | Exact head | PR base | Technical verdict |
|---|---|---|---|
| [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6324237229) | `0823c13eaf8122c3485a3f2b4f390691db93b03a` | `9918580a12f42c095ad89358e33b65ac34862681` | APPROVE CL-R4-004 offline fixture only; 118 independent passes |
| [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6324236565) | `f9827eb2c66ae00707f76d87a47a227dc9ea13c2` | `9918580a12f42c095ad89358e33b65ac34862681` | APPROVE design only; updated implementation gates, Q5 pending |
| [#320](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6324236340) | `2b968e6c15c11d67b69ab4ac00f652eca2a645aa` | `9918580a12f42c095ad89358e33b65ac34862681` | RES-PD-003 research tooling finding; docs approval unchanged |

Integration remained `900b4a998ccdad4a7a496cd9d4ef29e70496162e`. #324 and #326 unchanged.

## 14 Dec 2026 ICT — Claude's handoff, Q5 and replay

- [#323](https://github.com/levuanh2/memvid_baocaototnghiep/pull/323#pullrequestreview-6324947120) `9ab92c44b943c57ecd9413be7ffd7ccdf31a4078`, base `9918580a12f42c095ad89358e33b65ac34862681`: REQUEST_CHANGES (docs only). Historical verdicts stay; resumable handoff must distinguish current refs from past review state.
- [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6324947797) `757803f386b1d0b414b187415e7c780eeeae15a5`, base `9918580a12f42c095ad89358e33b65ac34862681`: REQUEST_CHANGES (design only), SEC-PD-006. Honor owner Q5: no grace after the catalog change takes effect. Prove lock authority through handoff and realistic withdrawal bounds across workers, or leave unproved egress off.
- [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6324946780) `cb41e9e860a160ca58b21e9fae9c7846d1fce922`, base `9918580a12f42c095ad89358e33b65ac34862681`: APPROVE (synthetic replay only). 122 independent data-free tests, four CLI-named omissions, Python socket audit guard; CL-R4-006 remains open.

Integration remains `900b4a998ccdad4a7a496cd9d4ef29e70496162e`; runtime baseline remains `9918580a`. Exact CI runs 49214675394, 49214652443 and 49213514809 succeeded respectively. No real benchmark, serving or production release.

14 Dec ICT: [#323](https://github.com/levuanh2/memvid_baocaototnghiep/pull/323#pullrequestreview-6325171273) `ec14afc1fad187a8299898abfafde17b93dcecf6`, base `9918580a12f42c095ad89358e33b65ac34862681`: APPROVE docs only, handoff correction verified; CI 49216738683 succeeded. [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6325172039) `4473be99bb73e9bc93dfa90ffe6c759e108e23e3`, same base: REQUEST_CHANGES on design only; SEC-PD-006 remains open; CI 49216560588 succeeded. Both static deltas, no runtime. #313 unchanged.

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
