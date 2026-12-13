# Round 3 final rehearsal and independent review queue

## Release boundary
This is a rehearsal, not a release or approval. Integration base `dc01cb74d7d8fc10ab7d83d754ccd9188a911620` passed [push CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49063437565) 14/14. There are no writes to integration, main, production infrastructure, production data, or paid providers. Keep all production flags unchanged. Review comments do not count as GitHub approval.

## Exact inputs and queue
All PRs below need independent approval. A green run does not imply approval. For full identifiers, the rehearsal commit lists its pinned parents.

| Wave | PR | Exact source head | Base / target at rehearsal | CI / review decision |
|---|---|---|---|---|
| 1 | #302 | `9ca2f0c693bb228f45fccf5abee229cede2f4de7` | `dc01cb74` / integ | [Green](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49066291593); Ready. |
| 1 | #315 | `ab5dc8ea463696debead4e2e2848d44e9faabaac` | `dc01cb74` / integ | [Green](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49066375506); Ready. |
| 2 | #314 | `d0a41416615b7eca1872196481255083737b1fec` | `dc01cb74` / integ | [Updated-head CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49074322631) pending at checkpoint; Draft. |
| 2 | #316 | `143b6f83b12853739ca85ea9d1d14cb9a096a64f` | `dc01cb74` / integ | [Green](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49066585595); Ready for narrower cache-handoff contract. |
| 3 | #317 | `7acd6502258ef48f66f6457191166a2598e12459` | `dc01cb74` / integ | [Updated-head CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49074649399) pending at checkpoint; Draft, 171 targeted tests passed. |
| 3 | #311 + #318 | `ae5ee60169bebcebcedcb687469f7b4db8d81069` + `3ee075a79bc3fe20ad5ad0916f41dbe08a56653e` | #311 targets integ; #318 targets #311 exact feature head | #311 retains advisory REQUEST_CHANGES; #318 Draft, 163 focused and combined local validation. Feature-base CI does not trigger automatically. Apply/review #318 first; re-review #311 and CI on resulting head. |
| 4 | #301 | `ddb92f5835a7f3ff11cb0c8638392d042aa62eae` (test changes, before this docs-only handoff) | `dc01cb74` / integ | [Test-head CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49074352812) pending at checkpoint; recheck latest docs-inclusive head. Stage last; #302 supplies unconditional v2 behavior. |


Do not merge the rehearsal branch. Once independently reviewed, merge only the individual eligible PRs in order and verify required CI on each resulting integration push SHA. If any head or base changes, revalidate the relevant combinations. #313 remains out of Round 3.

## Rehearsal and validation
[Published rehearsal](https://github.com/levuanh2/memvid_baocaototnghiep/tree/206441369209a39ed1c6f1df1c801e568ca8f2aa): git tree `47d7587a345c8d87ad6faa25a16fde4ddc217906`, identical to tested local checkout `ac3e7df706dc88e6604e1aaba4dd8e3ba9424554`. The branch contains #302, #315, #314, #316, #317, #311 with #318, and refreshed #301; no #313. No unresolved Git conflicts. Four auto-merged files were checked across the combined test run: cache, evaluation runner, graph, and Flask app.

- **Full backend, one invocation:** 4,329 pass, 103 skip, 2 xfail, 0 fail, 0 error, 0 XPASS. PostgreSQL 17.12, Redis 8.0.2, completed migrations, generated gRPC stubs, no production .env, isolated network namespace with loopback only. See [sanitized evidence](evidence/continuation/full-backend-rehearsal-47d7587a.json).
- **Separate least-privilege invocation, same tree:** 150 pass, 0 skip. A first role attempt hit local tmpfs capacity; the clean retry used workspace-backed temp files. Do not add this count to the full backend result.
- Two combined xfails remain: CACHE-RACE-01 (low-level purge/store boundary) and EVIDENCE-CONSUMER-01 (legacy path with strict gate disabled). Keep both distinct from the verified strict-gate paths and avoid a global closure claim. The legacy-only duplicate metric xfail does not apply when #302's v2 is present.

- #314/#317: preserve both staged aggregate handling/single supervisor-owned success and type-only diagnostics. Subprocess isolation is not an OS network sandbox. OS loopback-only was separately enforced for our tests.
- #316/#317: preserve candidate freshness confirmation and safe diagnostics; real Redis affirmed cold restart, normal generation changes, overlapping invalidations and timeout/unavailability. This is a cache API boundary, not a SQL/transport linearization guarantee. Ownership changes, deletion and final delivery need a shared publication contract rather than an isolated Redis patch.
- #311/#317: both touched `app/main.py` and `query_graph.py`, but Git merged cleanly. Verification uses a buffered answer and applies a shared release decision to polling, SSE, HITL, persistence and cache handling; do not reintroduce raw fallback logging. The draft retains a fixed insufficient-evidence notice and suppresses unverified generated content. The focused gate suite passed 163 tests. Synthetic CPU-only projection p50/p95 was 0.85/1.30 ms for 1.3k chars and 5.77/9.42 ms for 12.5k chars; not LLM latency. First visible text is delayed until final verification, and legacy answer-cache/single-flight reuse is disabled in verification mode.
- #301: current fixed-contract assertions and positive controls passed. No historical vulnerable baseline was replayed. Preserve intentional markers for unresolved behavior. The v2-only metric marker resolves on trees containing #302; do not count conditional behavior on a different tree as fixed. Exact draft verdict remains separate from the integrated result.
- Frontend: 2,470 unit/contract tests (316 files) passed on FE subtree `b3f4e4b2d6bea0bf744ef1c7f3ddd2b478c33c26`. These are frontend fixtures, not end-to-end verification of every new server path.

## Dataset, prototype, and benchmark
- #315 preserves both documents and all evidence for 30/30 multi-document items. Corpus candidate span count is 490, up from 435 because #306 added 55 verbatim quotes across 15 items; #315 did not relabel those candidates.
- Human review packet: 78 development + 78 held-out items, sent as separate private source-first CSVs. Separate second-pass files contain AI candidate evidence and answers. Keep decisions/adjudication blank until a human completes them; do not tune on held-out or attach private packet copies to this repo.
- Round 4 #313 `1430b7fe`: 27 tests passed, injectable offline A/B/D/G fixtures. Provisional routing agreement 84/150 development and 12/14 synthetic; overview 2/25. Not rollout-quality evidence, no held-out tuning or provider calls. Keep draft and separate.
- **Real-model benchmark NOT RUN.** Before downloading weights, decide historical v1 reproduction versus a labeled v2 baseline and confirm frozen documents/index and offline generator. Human dataset labels and independent software review are distinct.

## Decisions remaining
1. Independently review the publication patch and re-review #311 as a combined change; keep its advisory REQUEST_CHANGES until all blockers are closed. Do not enable strict verification by default as part of this rehearsal.
2. Reconcile any fresh CI changes and remaining xfails; no self-approval. Obtain a real Vietnamese-reading annotator and adjudicator for the priority packet.
3. Confirm desired cache publication/ownership boundary before claiming linearizability or adding coordination across storage/transport. Distinguish fixture correctness from benchmark quality.

---

## Previous closeout (historical)

# StudyMap: Round 3 closeout and Round 4 handoff

Updated 2026-12-13 (Vietnam). Verified integration head:
`dc01cb74d7d8fc10ab7d83d754ccd9188a911620`.
[Integration push CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49063437565):
14/14 succeeded, including CI / required. No production deploy workflow listed.

## Review decisions

- **#311: technical REQUEST_CHANGES**, advisory [GitHub review](https://github.com/levuanh2/memvid_baocaototnghiep/pull/311#pullrequestreview-6317588685) on `ae5ee60169bebcebcedcb687469f7b4db8d81069`. Do not merge until amended. Require a common publication contract: invalid scope and gate errors return no generated text; unverified citations must not be surfaced as verified. Check streaming, normal delivery, HITL preview, cached responses and persistence. PR CI was green with skips; not independent runtime proof.
- **#299:** final PR head `3fa4cd45` incorporated #298 CI changes; it did not fix EVAL-GRAPH-AUTH-01. The fix is **#312**, on current integration `dc01cb74`. Close the finding on that SHA only: 20 local graph/evaluation regression assertions passed, including policy isolation, fixture retrieval, fail-closed rejection, nonzero exit, and no official aggregate. Separately, 33 defensive route/authorized-scope tests passed on the exact historical merge `1a466235` with isolated PostgreSQL/Redis. The historical evaluation-auth negative case was not replayed.
- **#300:** prior advisory approval was at `3e083b03`. Final `c08cc971` adds the merged scope/CI changes, not an additional FAISS implementation change. On exact merge `08a088a1`, 65 targeted scope/FAISS tests passed with isolated PostgreSQL and Redis. An initial run without PostgreSQL had two route failures; both passed with the service. Exact merge push CI passed.
- **#298:** exact integrated push `800fd846`: CI / required and all 14 jobs passed, no production deploy job. Local required-gate tests: 11 tests and 59 subtests pass. Public branch metadata at review time reports `main` protected for everyone with `CI / required`; `integ/modular-rag` was not reported protected. CI runs are evidence, not authorization to bypass review on the integration branch.
- Historical verdicts and artifacts below apply to the exact then-current SHAs; they are not carried forward. A green PR run can contain skipped jobs. No self-approval, merge, deployment, or production setting change was performed.

## PRs and branches

- **#301**, this draft: sync QA to integration; close two RET-01 markers and one synthetic mocked-rejection marker. 34 selected QA tests passed; 1 skipped (local Redis absent); keep six unverified historical markers. See 10-PR-REVIEW-LEDGER.md. Independent review required.
- **#302** `9ca2f0c6`: 33 focused tests pass; [exact-head CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49066291593) and `CI / required` passed. Marked Ready for review, not approved or merged. Independent review is still required.
- **[#317](https://github.com/levuanh2/memvid_baocaototnghiep/pull/317)** `cc6700c4`, log privacy (`codex/mr-r3-log-privacy`): restricts diagnostics to approved metadata. 196 focused tests passed; a separate compatibility run had 67 pass / 1 skip. Seven synthetic controls rejected the old behavior as intended. Has not rewritten historical log files.
- **[#315](https://github.com/levuanh2/memvid_baocaototnghiep/pull/315)** `ab5dc8ea`, multi-document eval (`codex/mr-r3-multidoc-evaluation`): preserve authorized selected-source annotations across import and evaluation without widening runtime authorization; 34 passed, 2 skipped. Candidate audit: 300 rows, 490 spans, 30 multi-doc rows complete, no split leakage detected, 156 still need human review. No human-review status inferred.
- **[#316](https://github.com/levuanh2/memvid_baocaototnghiep/pull/316)** `143b6f83`: final Redis read-snapshot confirmation for answer and retrieval candidates; 54 selected tests passed, including 15 new fixture checks. A real-Redis two-process smoke passed on normal epoch advance and repopulation. Not a linearizability guarantee; review multi-worker concurrency and timeout/reset cases separately.
- **[#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313)** `1cc906f0`, `codex/mr-r4-adaptive-prototype`: deterministic Vietnamese A/B/D/G recommendations, shadow only, actual route stays legacy, fixture verifier. 17 tests and CLI smoke pass. No alternate pipeline execution; no merge into Round 3.
- **[#314](https://github.com/levuanh2/memvid_baocaototnghiep/pull/314)** `4db5bd12`: isolated evaluation process, private workspace state, no inherited production configuration; 60 focused tests pass. Current draft explicitly rejects paid-provider use. Review CLI compatibility separately before merge.

## Local validation and remaining work

- Merged #302 and #314–#317 into a **local-only** worktree for compatibility; all merges were clean and 215 targeted assertions passed. Nothing was merged on GitHub. Prototype #313 was kept separate.

- Exact integration ran in a fresh network namespace with scrubbed environment, synthetic fixtures, and offline model flags: 124 passed / 26 skipped across auth (20), scoped FAISS (32), cache epoch (11 pass/22 skip), HITL (9 pass/4 skip), model snapshot checks (35), and evaluation integrity (17). These are one targeted run, not a full backend run. The initial focused run had no database or Redis. The final full backend run on that same SHA finished **3,988 passed / 103 skipped / 1 xfailed** (exit 0) with isolated PostgreSQL 17.12, Redis 8.0.2, synthetic credentials, successful migrations, and loopback-only networking (nonloopback ENETUNREACH). The initial full attempt was red due to PostgreSQL client PATH and fixture-role setup; after fixing that setup, all 18 restore/migration checks passed and the full suite was rerun independently. See [sanitized evidence](evidence/continuation/full-backend-dc01cb74.json) for skip reasons and selected counts. The Redis tests exercised real two-process locking. A separate cache/HITL run against disposable Redis DB 5 passed 45 with 1 skipped (fakeredis not installed); it included the real reset case skipped in the full run. These checks do not establish general cache linearizability.
- Real-model benchmark **NOT RUN**. No pinned weights or local Ollama executable found. Official metadata probe: pinned reranker endpoint returned 200; pinned embedder request timed out. No models downloaded, no paid provider or hosted SQL calls. Repo environment is torch 2.5.1+cpu; keep the existing separate safe-version requirement for pinned .bin weights. Fixture correctness is not a model-quality estimate. Do not tune on held-out.
- **Claude/agy:** repair and independently re-review #311 first; review #301/#302 and the implementation drafts; rerun the full backend on the eventual integrated fixes, and cover the separate least-privilege role cases. Check integration and PR CI again on exact SHAs.
- **Owner:** arrange human review for the 156 priority annotations and review explicit rollout decisions. No rollout is part of this handoff.

## Verified PR snapshot before our writes

| PR | Head | Merge SHA / state | Exact-head and integrated CI |
|---|---|---|---|
| #298 | `30709b51` | `800fd846` | [pull_request](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49010519669) / [push](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49014306808) |
| #299 | `3fa4cd45` | `1a466235` | [pull_request](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49014542920) / [push](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49016567394) |
| #300 | `c08cc971` | `08a088a1` | [pull_request](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49016586247) / [push](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49019234067) |
| #301 | `f46a9018` | Draft | [pull_request](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49013836030) |
| #302 | `d886b1bf` | Draft | [pull_request](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49012967907) |
| #303 | `d65762cf` | `52f923ad` | [pull_request](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49022378803) / [push](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49025700995) |
| #304 | `5955cfa8` | `15962674` | [pull_request](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49025716685) / [push](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49028984209) |
| #305 | `052dea11` | `256c9af7` | [pull_request](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49028996123) / [push](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49033968760) |
| #306 | `3bdca478` | `841a05ad` | [pull_request](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49033986987) / [push](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49035017846) |
| #307 | `ba673f0b` | `3477adf8` | [pull_request](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49035034686) / [push](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49036088873) |
| #308 | `5c1925a5` | `81386762` | [pull_request](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49038271927) / [push](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49039191656) |
| #309 | `4d8ac594` | `c40aa2cd` | [pull_request](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49039209094) / [push](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49057816935) |
| #310 | `757528ae` | `48047a66` | [pull_request](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49058878770) / [push](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49059935947) |
| #311 | `ae5ee601` | Open | [pull_request](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49062512945) |
| #312 | `845773f7` | `dc01cb74` | [pull_request](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49062514843) / [push](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49063437565) |

The previous handoff remains below as historical context.

---

> Continuation supersedes historical status below: see 10-PR-REVIEW-LEDGER.md and reports 16–18. PR301 stays Draft; PR302 is a separate versioned metric fix.

# Cập nhật bàn giao sau kiểm tra quyền

Ngày 2026-12-13 (Asia/Saigon). Người dùng yêu cầu kiểm tra lại quyền sau cấu hình kết nối.

- GitHub ghi review đã hoạt động. Review COMMENT ID 6314644052: https://github.com/levuanh2/memvid_baocaototnghiep/pull/299#pullrequestreview-6314644052 .
- Advisory verdict vẫn REQUEST_CHANGES ở exact head f961f59a7a58af037b6187f77235503e79646e24. GitHub từ chối blocking review với 422 vì kết nối dùng tài khoản tác giả; đây không còn là lỗi 403 thiếu quyền.
- Integration vẫn 62673b2d1c5c4196e164e45b7d53291328bc8e33; #298/#299 chưa merge khi kiểm tra.
- PR #300 scoped FAISS đã xuất hiện tại f421d5b21fa0d8bf4df3c5011a678fb783b6fdcf. Đã kiểm tra danh sách file: không trùng file QA mới. Chưa review/accept implementation này; strict-xfail RET-01 trên baseline chưa được dùng để nghiệm thu #300.
- Đưa bộ QA lên branch riêng và PR draft target integ/modular-rag. Hồ sơ 403, archive/patch cũ và test evidence được giữ như lịch sử thời điểm trước, không phải trạng thái quyền hiện tại.
- Full-suite safety, dataset/model thực tế, acceptance implementation và reviewer độc lập vẫn là blockers. Không chạy lại full suite bị chặn, không merge/deploy.
