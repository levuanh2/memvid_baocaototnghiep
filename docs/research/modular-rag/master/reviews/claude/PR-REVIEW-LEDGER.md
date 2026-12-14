# Claude Duet — PR review ledger

One row per verdict. A verdict applies only to the exact head/base listed; a new head needs a delta review. All verdicts are GitHub COMMENTs from the shared account, not formal approvals.

| Date (UTC) | PR | Head | Base | Scope | Verdict | Findings | Link |
|---|---|---|---|---|---|---|---|
| 2026-12-13 | #320 Master SPEC | `869b042da26e3a9c254ac0203e45b14eb08b86ca` | `5eae795607ee0c4b841f2a98002d19f55b21fe3b` | Architecture, coordination, research method (docs) | REQUEST_CHANGES | CL-SPEC-001..011: P1 ×6, P2 ×5 | [SPEC-REVIEW.md](SPEC-REVIEW.md) |
| 2026-12-13 | #313 Round 4 prototype | `399124e4d720b545cffae11b6f7161bde1ae5382` | `9918580a12f42c095ad89358e33b65ac34862681` | Router, composition, verification, shadow (offline fixtures) | REQUEST_CHANGES | CL-R4-001..007: P1 ×2, P2 ×3, P3 ×2 | [ARCHITECTURE-FINDINGS.md](ARCHITECTURE-FINDINGS.md) |
| 2026-12-13 | #313 delta | `1e9602a7fc47e6f506ea308ce2c6803286858b87` | `9918580a12f42c095ad89358e33b65ac34862681` | Canonical fixture adapter (107 tests OK) | REQUEST_CHANGES | CL-R4-003 partly addressed; CL-R4-001/002 open | [ARCHITECTURE-FINDINGS.md](ARCHITECTURE-FINDINGS.md#delta-at-1e9602a7fc47e6f506ea308ce2c6803286858b87-2026-12-13) |
| 2026-12-13 | #320 delta | `3b3ab6913fc070380f6db09f8d53a01a7e7275b3` | `9918580a12f42c095ad89358e33b65ac34862681` | Master SPEC docs delta, serving contract | APPROVE (advisory) | CL-SPEC-001..011 resolved; residual CL-SPEC-012/013 P2, 014 P3 | [SPEC-REVIEW.md](SPEC-REVIEW.md#delta-review-at-3b3ab6913fc070380f6db09f8d53a01a7e7275b3-2026-12-13) |
| 2026-12-13 | #320 delta | `2b968e6c15c11d67b69ab4ac00f652eca2a645aa` | `9918580a12f42c095ad89358e33b65ac34862681` | G as terminal outcome, backlog owners | APPROVE (advisory) | CL-SPEC-012/014 resolved; 013 P3 link the owner comment | [SPEC-REVIEW.md](SPEC-REVIEW.md#delta-review-at-2b968e6c15c11d67b69ab4ac00f652eca2a645aa-2026-12-13) |
| 2026-12-14 | #313 delta | `cb41e9e860a160ca58b21e9fae9c7846d1fce922` | `9918580a12f42c095ad89358e33b65ac34862681` | Typed terminals, canonical carrier, context IDs, synthetic replay (126 tests OK; negative control fails 2 contract tests) | APPROVE (advisory, offline fixture scope) | CL-R4-001..005 resolved; 006 P3 open; 007 accepted | [6324968487](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6324968487) |
| 2026-12-14 | #320 ADAPTIVE-SERVING-CONTRACT | `1c3ac25c9b76e7ad3363885fc050c7280b92e2d6` | code read at `3d8e1b7ea7d2422350ac218ca1142865387badd6` | Static review against code and SEC-04 2a–2g; no tests run | COMMENT (changes requested before anonymous or adaptive serving) | CL-ASC-001..005 P1, 006..007 P2, 008 P3; see ADAPTIVE-SERVING-CONTRACT-REVIEW.md | [7692815222](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#issuecomment-7692815222) |
| 2026-12-14 | #324 SEC-01/02 Redis and queue diagnostics | `6258aad088f2e635e40785fb0e6754b88757d94d` | `9918580a12f42c095ad89358e33b65ac34862681` | Static diff review; exact-head CI green; not run locally (redis/rq not installed) | COMMENT | Diff holds; P1 outside diff: RQ worker prints full REDIS_URL (`jobs/worker.py` L30); P2 follow-up: raw exception text stored as job error | [6327205900](https://github.com/levuanh2/memvid_baocaototnghiep/pull/324#pullrequestreview-6327205900) |

## Owner records posted on GitHub

| Date (UTC) | Where | What | Provenance |
|---|---|---|---|
| 2026-12-13 19:08 | [#320 comment 7678461342](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#issuecomment-7678461342) | OD-R4 D1–D5 and other owner decisions | The owner's own text, copied word for word from Anh's message in the Claude Duet chat (2026-12-13 19:07 UTC), posted from the shared account at Anh's request. Only the Claude Code footer was added. This is the owner-authored record that CL-SPEC-013 asked for. |
| 2026-12-14 04:46 | [#325 comment 7687906742](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#issuecomment-7687906742) | SEC-04 owner answers: Q1–Q3 agreed; Q5 no grace window | Owner's own text copied word for word from Anh's chat messages (04:35 UTC), posted from the shared account at Anh's request; only footer added |
