# Test evidence

- **Executed independently, offline:** Git merge-tree composed `5b690bcfad84ad7465a72672f4daa4ff298e8f1d` with `5eae795607ee0c4b841f2a98002d19f55b21fe3b` without conflict. Tree `169fa9eff820642c1a19e4298e597b7a955d9a5c`; Git whitespace check clean. Two focused component checks: already-rejected terminal outcome demonstrated the status regression; ordinary empty evidence control retained INSUFFICIENT_EVIDENCE. Used the exact source helper and gate, no Flask server, retrieval/provider, secrets or network in the test.
- **Externally verified CI, not executed here:** [#319 integration push](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49120194233), 14/14 success; [#311 PR run](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49119129525), required job success, 12 successful and two skipped jobs. These are different trees from the composition preview. [#313 PR run](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49090016387) required success, with non-applicable jobs skipped; no independent runtime test for #313 in this pass.
- **Not run:** full backend/browser/transport graph, E2E delivery parity, held-out evaluation, calibration, production probes, paid APIs. A passing CI job is not sign-off.

### Master SPEC #320

Exact head `76a9fa1ddebc1b9bad5df804ae5ea79eea6b5843`, base `5eae795607ee0c4b841f2a98002d19f55b21fe3b`. Independently ran Git whitespace/changed-path checks, checked 13 Markdown files for balanced fences, confirmed candidate/review file paths using Git tree metadata, and checked the manifest only. [Required docs CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49124822511) passed; 4 successful / 10 skipped. No candidate rows, model, serving or transport tests.


### Delta checks

- #320 head `869b042da26e3a9c254ac0203e45b14eb08b86ca`, base `5eae795607ee0c4b841f2a98002d19f55b21fe3b`: independent Git whitespace/diff and ten-file document delta review; [required docs CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49125869338) 4 successful, 10 skipped, no runtime.
- #313 head `b705a878bc7443684fbb5ef74ed0b65b6e837e9a`, base `dc01cb74d7d8fc10ab7d83d754ccd9188a911620`: 16/16 focused unittest tests in `test_round4_benchmark_parity`, `test_round4_routing_metadata`, `test_round4_token_budget` on archived source. Clean environment, Python socket audit guard (not OS-level network isolation), no dataset assets. No paid APIs, real model, held-out rows, or full runtime CI executed here.

## Round 3 integration and Round 4 base-sync

- #311/integration: three offline terminal-contract component checks independently passed on `9918580a12f42c095ad89358e33b65ac34862681`, tree `dd951c077fa5a49bfda65fbd90f0c56563f28cbc`. Actual transaction/transport tests not run independently. [Push CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49133309018): exact ref, 14 of 14 jobs, no deployment.
- #313: `399124e4d720b545cffae11b6f7161bde1ae5382` clean-merge tree `7b697bf4731b80b200ade5765870d1b28fbf0b1f`. Ran 101 fixture unittest tests with a process-level socket guard and no data assets. The CLI development dataset case was not included in the passing selection; initial discovery without assets reached that missing-data error. Not a full 102-run or held-out evaluation. [Exact PR CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49136877300): seven successful/seven skipped.

## Exact heads checked at latest wake

- [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6321668050), `2172d8e5922830385bea1f62e0d8b0c0887373f5`: archived `BE/evaluation` and `BE/shared` without data assets; 110 unittest fixture tests passed with socket audit hook; excluded four CLI-named tests (not a full-suite result). A separate benign stub returning `None` from B's reranker raises uncaught `TypeError` before the typed terminal; acceptance in R4-PD-004. CI 49150525826 7 successful / 7 skipped.
- [#324](https://github.com/levuanh2/memvid_baocaototnghiep/pull/324#pullrequestreview-6321667616), `6258aad088f2e635e40785fb0e6754b88757d94d`: archived three implementation modules with no env credentials, Redis/RQ stubs and socket audit hook. Checked fixed connection log, backoff/unknown category, fail-closed, fallback, stats and reconciliation. No real Redis/RQ or Flask run. CI 49141330506 7 successful / 7 skipped.
- [#320](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6321668943) and [#322](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322#pullrequestreview-6321668463): Git whitespace clean, docs-delta inspection; CI 49150034994 and 49140899116 each 4 successful / 10 skipped. No #319 mutation run by Personal Dot.

## Second wake

- [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6322231796): 111 exact-head data-free fixture unittests passed; four CLI-named tests omitted, Python socket audit hook, no dataset/models. CI 49162883989 (7 successful, 7 skipped).
- [#326](https://github.com/levuanh2/memvid_baocaototnghiep/pull/326#pullrequestreview-6322232690): independent stdlib controls from the exact-head archive on the POSIX idle-worker lease fixture. Observed readiness then lease release for all three; timeout 1.50s, cancellation 0.09s, typed FAILED/no aggregates or runtime directory 1.50s. Not a pytest rerun, escaping descendants or real-model evidence. CI 49152657015 (7 successful, 7 skipped).
- [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6322231327) static design/contract inspection only; no security-gap reproduction. CI 49151834675 (7 successful, 7 skipped). [#322](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322#pullrequestreview-6322232198) docs diff only; CI 49152055396 (4 successful, 10 skipped).

## Third wake

[#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6322838419): 112 exact-head fixture unittests passed with no data assets and Python socket guard; four CLI-named tests omitted. Unicode regression covers NFC/NFD and positive explicit scope controls. CI 49175696460 had seven successful and seven skipped jobs. [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6322837776): one docs-file delta; Git whitespace and static review only. CI 49164912437 had seven successful and seven skipped. No real-model evaluation.

## Canonical and design delta

- [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6323501428): 115 fixture unittests independently passed on a data-free archive with Python socket audit guard; four CLI-named omissions. Scope/reorder/fallback checks apply to canonical offline B/D only. CI 49188397361 seven successful/seven skipped. No real models or providers.
- [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6323500663): static review of one design file and Git whitespace only. CI 49177574370 seven successful/seven skipped. No runtime or security reproduction.

## Context membership / SEC-04 gates

- [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6324237229): 118 exact-head data-free fixture unittest passes, four CLI-named omissions, Python socket guard; no corpus/assets/models/network. Verifier membership follows trusted builder IDs, not proof of semantic support. CI 49201894537 seven successful/seven skipped.
- [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6324236565): single documentation delta and Git whitespace check; no runtime. CI 49190406948 seven successful/seven skipped.

## Replay and handoff delta

[#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6324946780) passed 122 independent data-free fixture unittests, four CLI-named omissions. #323/#325 static docs review only. No runtime/benchmark.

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
