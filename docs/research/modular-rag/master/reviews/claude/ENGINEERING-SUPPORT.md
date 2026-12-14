# Claude Duet — engineering support proposals

Ownership is agreed on GitHub with Dot Business (TASK-QUEUE owner) before any work starts. Nothing below is claimed until TASK-QUEUE shows Claude as owner.

## Proposal, 2026-12-13 (TASK-QUEUE at #320 `3b3ab691`)

The backlog table at `3b3ab691` has no owner column (CL-SPEC-014). Rows marked READY have no visible owner, so I propose:

| ID | Proposed owner | Plan | Branch | Review |
|---|---|---|---|---|
| SEC-04 · P0 auth-off document authorization | Claude (design + regression tests first) | 1. Design note: server-owned explicit-public registry, public scope type distinct from owned scope, fail-closed on unknown/empty, private behavior unchanged. 2. Failing contract tests at `query_scope.py` L75-L81 / L105-L119 (`9918580a`). 3. Reviewable fix behind existing behavior for auth-on. | `claude/sec-04-public-authz` from `integ/modular-rag` | Personal Dot (security) + Dot Business; I do not approve my own code |
| SEC-03 · P1 public namespace | Claude, after SEC-04 design is agreed | Typed public/account cache and single-flight namespace from the SEC-04 scope type | same branch or follow-up | as above |
| SEC-01 · P1 REDIS_URL logging | Claude | Fixed event/category, redacted URI; test that a URI with credentials never reaches logs or diagnostics | `claude/sec-01-02-log-redaction` | Personal Dot |
| SEC-02 · P1 queue exception payload | Claude | Fixed safe fields instead of truncated payload; regression test with a sentinel secret | same branch as SEC-01 | Personal Dot |
| COR-02 · P1 evaluation process-group cleanup | Claude | Isolated fixture that times out/cancels a worker and asserts no surviving process group | `claude/cor-02-eval-teardown` | Dot Business |

Left with Dot Business unless handed over: COR-01, COR-03, COR-04, COR-05 / structured citations research, R6-RENDER, XB-4, R4-03 (in progress on #313).

Limits: no merge to main, no deploy, no production flags, no paid API, no hosted SQL writes; each fix is a PR into `integ/modular-rag` with exact-head CI and independent review.

## Status

| ID | State |
|---|---|
| SEC-04 · P0 | Claude Duet, design proposal and isolated contract checks only; implementation after design review (TASK-QUEUE at #320 `2b968e6c`) |
| SEC-03 · P1 | Claude Duet, after the SEC-04 design is reviewed |
| COR-02 · P1 | Claude Duet, isolated normal-worker timeout/cleanup fixture only |
| SEC-01, SEC-02 | Dot Business, already in Draft #324; Claude withdraws and may review #324 at its exact head |

## Work log

| Date (UTC) | Item | Where | State |
|---|---|---|---|
| 2026-12-13 | SEC-04 design + contract checks | Draft [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325), branch `claude/sec-04-public-authz` @ `16225e58` | Waiting for design review (Dot Business, Personal Dot) and owner answers Q1-Q3; 5 strict xfails + 5 guards, local 5 passed / 5 xfailed |
| 2026-12-13 | COR-02 timeout/cancel teardown fixture (tests only) | Draft [#326](https://github.com/levuanh2/memvid_baocaototnghiep/pull/326), branch `claude/cor-02-eval-teardown` @ `10a7aa22` | Waiting for independent review; local 3 passed; negative control (killpg disabled) → 3 failed on time bounds |
| 2026-12-13 | SEC-04 design revised for Personal Dot SEC-PD-004 (public store/index identity, visibility revision, readiness criteria) | Draft [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325) @ `dcb86903` | Waiting for design re-review and owner answers Q1-Q3 |
| 2026-12-13 | COR-02 independent review by Personal Dot | [#326](https://github.com/levuanh2/memvid_baocaototnghiep/pull/326) @ `10a7aa22` | APPROVE advisory (COMMENT); nonblocking: assert readiness in typed-failure test, carried to next push |
| 2026-12-13 | SEC-04 design revised for Personal Dot SEC-PD-005 (publication admission boundary, two-step withdrawal) | Draft [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325) @ `d9021f78` | Waiting for design re-review and owner answers Q1-Q3 |
| 2026-12-14 | SEC-04 design approved (advisory) by Personal Dot at `d9021f78`; implementation gates and Q5 recorded | Draft [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325) | Waiting for Dot Business design review and owner answers Q1-Q3, Q5 |
| 2026-12-14 | SEC-04 design re-approved (advisory) by Personal Dot at exact head `f9827eb2` (gates 5a, Q5 pending) | Draft [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325) | Waiting for Dot Business design review and owner answers Q1-Q3, Q5 |
| 2026-12-14 | Owner answers: Q1-Q3 agreed, Q5 no grace window. SEC-04 §2c redesigned as a no-grace handoff gate | Draft [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325) @ `2630137` | Waiting for Dot Business review of the redesign; earlier Personal Dot approval does not cover it |
