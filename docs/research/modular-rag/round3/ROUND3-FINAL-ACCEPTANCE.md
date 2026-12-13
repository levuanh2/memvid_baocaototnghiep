# Round 3 final acceptance

**Scope:** engineering acceptance of `integ/modular-rag` at `9918580a12f42c095ad89358e33b65ac34862681` (tree `dd951c077fa5a49bfda65fbd90f0c56563f28cbc`). This is not a release approval and not a research result. Production release: **NO-GO**. Benchmark: **NOT RUN**, so no RAG quality claim is made.

`main` stays at `dd3427e120c80552851236fbe23e99a039761371`. The last deployment GitHub records is for `main` `dd3427e1` on 2026-12-10, before Round 3 ended. No Round 3 push CI run had a deploy job ("Deploy script tests" is a test job).

Each result below is one invocation on one named tree, labelled with who ran it. Local runs are the author's evidence and were not rerun by a reviewer. Review records for #311 are listed in the ledger, note (2); none is a GitHub or release approval. Results from separate invocations are listed separately and never added up.

## Results on the final tree

| Check | Where | Result |
|---|---|---|
| Full backend, one invocation, Redis 7 and PostgreSQL 16 running (author evidence) | local, tree `dd951c077fa5a49bfda65fbd90f0c56563f28cbc` | 4528 passed, 103 skipped, 7 xfailed, 0 failed (run on #311 head `323aadb6`, same tree) |
| Least-privilege PostgreSQL 17 role contract | push CI [49133309018](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49133309018), job "Backend Integration Suite & Migrations" | 150 passed; PostgreSQL 17 restore drill 6 passed |
| Real Redis service | push CI [49133309018](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49133309018) backend jobs (Redis 7 service), and locally in the full run | Push CI on `9918580a`, job "Backend Integration Suite & Migrations": 4574 passed, 103 skipped, 7 xfailed with the Redis 7 service. The author's local run (row above) had Redis 7 up. |
| Frontend vitest (author evidence) | local, same FE content | 316 files, 2473 passed (FE content identical to the final tree) |
| Playwright on Chromium, Firefox, WebKit | push CI [49133309018](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49133309018): E2E Critical Flows, Fixture Smoke (Playwright, Firefox, WebKit) | E2E Critical Flows ran two Playwright invocations: 49 passed and 50 passed; Fixture Smoke Chromium 351 passed, 5 skipped; Firefox 350 passed, 5 skipped, 1 known failure; WebKit 350 passed, 5 skipped, 1 known failure (XB-4, below) |
| `CI / required` and all 14 push jobs | push CI [49133309018](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49133309018) | 14 of 14 jobs passed, `CI / required` passed |

**XB-4 (known, not accepted):** `mobile-touch-selection.spec.js › real touch selection on mobile 390px MindMap` fails on desktop Firefox and WebKit because Playwright has no touch emulation there. It is listed in `FE/e2e-fixture/xb-known-failures.json` as open, and the job's verdict step reports "No new failures". Round 3 did not change that file, that spec, or the verdict step. It still needs a check on a real touch device.

CI's backend run collects 46 more tests than the local run (4684 against 4638 collected). The CI test report could not be downloaded from this environment, so the cause is not identified. The two runs are listed separately and not added.

Not run locally: Playwright (it relies on CI browsers) and the PostgreSQL 17 role tests (the local server is 16, and the tests require 17).

## Areas covered

| Area | Where it is tested |
|---|---|
| Auth and AuthorizedScope | `test_mr_r3_authorized_scope.py`, `test_query_ownership.py`, #301 oracle |
| Evidence publication and the gate | `test_mr_r3_evidence_gate*.py`, both flag modes, including SI-PD-001 (`test_mr_r3_evidence_gate_terminal_scope.py`) |
| HITL | `test_mr_r3_evidence_gate_delivery.py` (preview, edit, resume), `HITL-REGRESSION.md` |
| Cache | `test_mr_r3_cache_epoch.py`, `test_llm_cache.py` (#316 read confirmation), `test_mr_r3_xfail_closure_cache.py` |
| Log privacy | `test_log_privacy_sinks.py`, `test_mr_r3_observability.py` (#317) |
| Evaluation isolation | #303, #312, #314 tests |
| Multi-document | #315 audit tests, #301 oracle |
| Checkpoint | #304 dry-run tool tests; no production checkpoint touched |

## Comparison with the Codex rehearsal

Rehearsal commit `206441369209a39ed1c6f1df1c801e568ca8f2aa`, tree `47d7587a345c8d87ad6faa25a16fde4ddc217906`, was a separate branch and was never merged. Its reported numbers were backend 4329 passed, 103 skipped, 2 xfailed; least-privilege PG 150 passed; FE 2470 passed in 316 files.

| | Rehearsal | Final |
|---|---|---|
| Backend | 4329 passed, 103 skipped, 2 xfailed | Three separate invocations on tree `dd951c07`: author's local run on `323aadb6`, 4528 passed, 103 skipped, 7 xfailed; PR CI [49130227134](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49130227134) on `323aadb6`, 4574 passed, 103 skipped, 7 xfailed; push CI [49133309018](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49133309018) on `9918580a`, 4574 passed, 103 skipped, 7 xfailed |
| Least-privilege PG | 150 passed | 150 passed (CI) |
| FE | 2470 passed, 316 files | 2473 passed, 316 files |

Why the numbers differ: the final tree adds #319 (the two strict xfails became passing regressions) and the #311 follow-ups (#318 fixes, the citation detector matrix, SI-PD-001). The seven remaining xfails are the documented detector limits in `test_mr_r3_evidence_gate_detection.py`, not the rehearsal's two. `git diff --shortstat` rehearsal→final: 47 files changed, 3163 insertions, 208 deletions.

## Limits

See [ROUND3-FINAL-LEDGER](ROUND3-FINAL-LEDGER.md) for open P2 follow-ups and the owner decisions D1 to D5. In short: the gate is off by default; seven citation forms are not detected (accepted for development and local testing only, D2); with auth off and a public scope nothing enforces the source selection (rejected by the owner, D3, so an open finding); checks run near egress with no atomic guarantee across stores; no human labels (D4 PENDING); no benchmark.
