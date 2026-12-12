# Round 2 — Integration ledger

Integration branch: `integ/modular-rag` (origin), created at main `dd3427e1`. Nothing goes to `main`; there is no deploy (brief, D8).

## Merge rule

A PR is merged into `integ/modular-rag` only when **all** of these hold:
1. CI is green on the PR's **latest** SHA. The `pull_request` workflow runs on the merge commit with the base, including the Postgres-backed ownership tests (`test_source_ownership`, `test_query_ownership`, `test_storage_*`). Those tests cannot run locally, so a local "0 unique failures" result is **not** a substitute.
2. A reviewer other than the author approved that SHA, or a delta covering it.
3. Every review finding is fixed or explicitly recorded as a known limit.

CI did not run on any Round 2 PR at first: `integ/modular-rag` was missing from the `pull_request` trigger. #290 adds it. After #290 is merged, each PR is re-triggered (body edit, which uses the `edited` event, or a new push) and must go green on its latest SHA.

## Ledger (updated 2026-12-12)

| PR | Content | Author | Reviewer(s), verdict at SHA | CI on latest SHA | Merged into integ |
|---|---|---|---|---|---|
| [#290](https://github.com/levuanh2/memvid_baocaototnghiep/pull/290) | CI trigger for `integ/modular-rag` | Claude | Codex: APPROVE | green, 14/14 | yes, `0e0064a0` |
| [#285](https://github.com/levuanh2/memvid_baocaototnghiep/pull/285) | PR-1a correctness, cache, cost | Claude | agy: APPROVE `97e8a8cd`, delta FIXED `d805b118` | green on `74b2be19` (7 pass, 7 path-skipped) | yes, `2ee4ccf2` |
| [#286](https://github.com/levuanh2/memvid_baocaototnghiep/pull/286) | PR-1b eval integrity | Codex (+ Claude review fixes) | agy: APPROVE `97787042`, delta APPROVE `828d9e37` | green on `a8acf8c6` | yes, `eabbe96d` |
| [#287](https://github.com/levuanh2/memvid_baocaototnghiep/pull/287) | Audit: observability, checkpoint lifecycle | agy (+ Claude evidence, WAL fix) | Codex: REQUEST_CHANGES `91b23aee`, delta APPROVE `49565e5d` | green on `f6b7c0c8` | yes, `f2b24258` |
| [#288](https://github.com/levuanh2/memvid_baocaototnghiep/pull/288) | PR-2 contracts | Codex (+ Claude review fixes) | agy: APPROVE `65d139bf` with P2s, delta APPROVE `acf57eaa` | green on `e5982432` | yes, `babb4f1d` |
| [#289](https://github.com/levuanh2/memvid_baocaototnghiep/pull/289) | PR-1c Memory Tree safety | Claude | Codex: APPROVE `42c02a74`, after 3 REQUEST_CHANGES rounds | green on `ed5a45d7` | yes, `f35888ae` |
| [#291](https://github.com/levuanh2/memvid_baocaototnghiep/pull/291) | PR-3 adapters, flagged projection | Codex (+ Claude review fixes) | agy: APPROVE `e0cacd21` with P2-1; fixes `95fab3bd`, delta APPROVE `a5c5a7f6` | green on `a5c5a7f6` | yes, `7c8a5f5d` |
| [#292](https://github.com/levuanh2/memvid_baocaototnghiep/pull/292) | PR-4 graph DI seam and eval adapter, stacked on #291 | Codex (+ Claude fixes) | agy: REQUEST_CHANGES `46377e19`; fixes `dc49bd00` and `9f1c861b`, delta APPROVE `210f2982` | green on `210f2982` | yes, `16ee8b84` |
| [#293](https://github.com/levuanh2/memvid_baocaototnghiep/pull/293) | Round 1 docs into integ (same branch as Draft #284) | Claude | Round 1 cross-review | green on `18602f02` | yes, `18a6b662` |
| [#294](https://github.com/levuanh2/memvid_baocaototnghiep/pull/294) | Round 2 docs, ledger, reviews | Claude | agy: REQUEST_CHANGES `902fc260`, delta APPROVE `096924cd` | green on `096924cd` | yes, `87048218` |
| [#295](https://github.com/levuanh2/memvid_baocaototnghiep/pull/295) | Eval-only `.bin` weights flag (`EVAL_ALLOW_BIN_WEIGHTS`), production default unchanged | Claude | agy: APPROVE `22a9680a` (2 nits kept as known limits) | green on `22a9680a` | yes, `4c04c442` |
| #284 | Round 1 docs, targets `main` | Claude | — | n/a | stays Draft, never merged to main |

How CI was re-triggered: editing the PR body produced **no** runs. The `edited` event did not fire a workflow for these PRs. So `origin/integ/modular-rag` (with #290) was merged into each branch and pushed, which fires `synchronize`.

Gap, recorded honestly: #285–#289 went green against integ + #290, **not** against integ after the earlier Round 2 merges. GitHub does not re-run CI when the base moves. The combined state is covered two ways:
1. The local preview (`preview/mr-r2-all` = all five merged) had 0 unique failures.
2. CI on #291 runs on integ at `f35888ae`, which contains all five, plus PR-3.

## Local pre-integration check

Branch `preview/mr-r2-all` (local only, not pushed) = integ + #290 + #285 + #286 + #287 + #288 + #289, merged in that order. It was built before the delta commits of #287 (`49565e5d`) and #288 (`acf57eaa`), so it holds `91b23aee` and `65d139bf`. CI on #291 and #292 later ran on the post-delta integ.
- All merges were **clean**.
- Full local suite: 32 failed, 3053 passed, 4 errors. Every failure or error id is also in the `dd3427e1` base set: **0 unique**. The remaining failures need Postgres or generated protobuf.
- PR-3 is built on this branch and is rebased onto integ once the PRs above are merged.

## Merge order (done)

1. #290 first, so the others get CI.
2. Then #285, #286, #287, #288 (after its delta review), #289.
3. Then #291 (PR-3), #292 (PR-4, stacked on #291) and #293 (Round 1 docs, green on `18602f02`). #291 and #292 ran CI on integ with all five earlier PRs, which closes the gap above.

Merges used merge commits (no squash), so review SHAs stay findable.

Then #294 (Round 2 docs) and #295 (eval loader flag). integ head after Round 2: `4c04c442`.
