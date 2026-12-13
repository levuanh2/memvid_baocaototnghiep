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
