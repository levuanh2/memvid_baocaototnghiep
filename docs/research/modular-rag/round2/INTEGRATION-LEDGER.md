# Round 2 — Integration ledger

Integration branch: `integ/modular-rag` (origin), created at main `dd3427e1`. Nothing goes to `main`; there is no deploy (brief, D8).

## Merge rule

A PR is merged into `integ/modular-rag` only when **all** of these hold:
1. CI is green on the PR's **latest** SHA. The `pull_request` workflow runs on the merge commit with the base, including the Postgres-backed ownership tests (`test_source_ownership`, `test_query_ownership`, `test_storage_*`). Those tests cannot run locally, so a local "0 unique failures" result is **not** a substitute.
2. A reviewer other than the author approved that SHA, or a delta covering it.
3. Every review finding is fixed or explicitly recorded as a known limit.

CI did not run on any Round 2 PR at first: `integ/modular-rag` was missing from the `pull_request` trigger. #290 adds it. After #290 is merged, each PR is re-triggered (body edit, which uses the `edited` event, or a new push) and must go green on its latest SHA.

## Ledger

| PR | Content | Author | Reviewer(s), verdict at SHA | CI (latest SHA) | Merged into integ |
|---|---|---|---|---|---|
| [#290](https://github.com/levuanh2/memvid_baocaototnghiep/pull/290) | CI trigger for `integ/modular-rag` | Claude | pending | running on `ci/mr-integ-trigger` (Backend Integration Suite passed) | no |
| [#285](https://github.com/levuanh2/memvid_baocaototnghiep/pull/285) | PR-1a correctness, cache, cost | Claude | agy: APPROVE `97e8a8cd`, delta FIXED `d805b118` | not run yet | no |
| [#286](https://github.com/levuanh2/memvid_baocaototnghiep/pull/286) | PR-1b eval integrity | Codex | agy: APPROVE `97787042`, delta APPROVE `828d9e37` | not run yet | no |
| [#287](https://github.com/levuanh2/memvid_baocaototnghiep/pull/287) | Audit: observability, checkpoint lifecycle | agy (+ Claude evidence section) | pending (Codex) | not run yet | no |
| [#288](https://github.com/levuanh2/memvid_baocaototnghiep/pull/288) | PR-2 contracts | Codex (+ Claude review fixes) | agy: APPROVE `65d139bf` with P2s; fixes in `acf57eaa`, delta pending | not run yet | no |
| [#289](https://github.com/levuanh2/memvid_baocaototnghiep/pull/289) | PR-1c Memory Tree safety | Claude | Codex: APPROVE `42c02a74` (after 3 REQUEST_CHANGES rounds) | not run yet | no |
| #284 | Round 1 docs (targets `main`, Draft) | Claude | Round 1 cross-review | n/a | to be merged into integ as a branch (docs only) |
| PR-3 | Adapters (projection behind `RAG_EVIDENCE_SET`) | Codex | pending (agy) | — | no |

## Local pre-integration check

Branch `preview/mr-r2-all` (local only, not pushed) = integ + #290 + #285 + #286 + #287 + #288 + #289, merged in that order.
- All merges were **clean**.
- Full local suite: 32 failed, 3053 passed, 4 errors. Every failure or error id is also in the `dd3427e1` base set: **0 unique**. The remaining failures need Postgres or generated protobuf.
- PR-3 is built on this branch and is rebased onto integ once the PRs above are merged.

## Merge order (planned)

1. #290 first, so the others get CI.
2. Then #285, #286, #287, #288 (after its delta review), #289.

Each later merge's CI runs against the updated base. Merges use merge commits (no squash), so review SHAs stay findable.
