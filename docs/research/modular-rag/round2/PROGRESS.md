# Round 2 — Progress (2026-12-12, final 2026-12-13)

Scope: the owner brief "Round 2 — Correctness, evaluation integrity & module contracts", with decisions D1–D8 (OWNER-DECISIONS.md).

- There was no deploy, no merge to `main`, no paid API call, no production index rebuild, and no checkpoint deletion.
- Integration branch: `integ/modular-rag` at `658b40b0` (#285–#296 merged).

## Done

| Item | Where | State |
|---|---|---|
| CI trigger for integ | #290 | merged |
| PR-1a correctness: cache keys, cost, timeouts | #285 | merged |
| PR-1b eval integrity: preflight refuses paid providers, local rerank pinned, interruption keeps error count | #286 | merged |
| Audit: observability, `node_logs` root cause, checkpoint lifecycle report | #287 | merged |
| PR-2 contracts: `AuthorizedScope`, `EvidenceItem`, `EvidenceSet` | #288 | merged |
| PR-1c Memory Tree safety (INV-01 and GEN-01 minimal mitigation, D5) | #289 | merged |
| PR-3 adapters: flagged EvidenceSet projection, default off | #291 | merged; agy delta APPROVE |
| PR-4 graph eval: DI seam and isolated adapter | #292 | merged; agy REQUEST_CHANGES fixed, delta APPROVE |
| Round 1 docs into integ | #293 | merged |
| Round 2 docs: progress, ledger, readiness, review files | #294, #296 | merged; agy APPROVE (after one REQUEST_CHANGES round on #294) |
| Eval-only `.bin` weights flag `EVAL_ALLOW_BIN_WEIGHTS` (pinned bge-m3 ships only `.bin`); production default unchanged | #295 | merged; agy APPROVE |
| Docs: cache invalidation, embedding identity, index integrity, security invariants S1–S17, dataset v2 spec, D7 scope note in KET_QUA_THUC_NGHIEM | this folder | written |

Every merged PR was reviewed by an agent other than its author, at an exact SHA, and went green in CI on its latest SHA. Review files are in `review/`.

The CI gap is recorded in INTEGRATION-LEDGER.md: later PRs ran CI against integ plus #290, not against the moving base.

## Tests

- **Full local suite:** on `preview/mr-r2-all` (#285–#290 merged), 3053 passed, 32 failed, 4 errors. On PR-4, 3085 passed, 32 failed, 4 errors. On the integ head `4c04c442` (all Round 2 code; #296 is docs only), in a fresh worktree: 3094 passed, 32 failed, 4 errors. All three have 0 failure ids unique against base `dd3427e1`. The remaining failures need Postgres or generated protobuf, and CI covers them.
- **Ownership tests:** these need Postgres, so they ran in CI only.

## Not run (by decision)

| Item | Why | Next |
|---|---|---|
| D1: three production test cases | needs owner approval; it causes FPT cost | owner approves the estimate in OWNER-DECISIONS |
| Local baseline L2–L5 | the owner stopped the model download; the runs move to Claude Duet | see LOCAL-BASELINE-RESULTS (handoff): verify the bge-m3 weight sha256, set `EVAL_ALLOW_BIN_WEIGHTS=1` in the eval shell only, run from the repo root with `PYTHONPATH=BE` |
| Dataset v2 (300 questions) | spec only; human review is needed for at least 150 of them | owner and annotators |

## Incident (self-caused, documented)

My EC2 probe on 2026-12-11 opened production SQLite with `mode=ro`. That created or updated WAL and SHM sidecar files inside the container. The main DB files did not change.

The full record is in CHECKPOINT-LIFECYCLE.md under "Correction". The rule now: use `immutable=1` or a temp copy, and run `ls` before and after. The report script has been fixed and tested in #287.

## Open owner decisions

- **O1:** the label for Memory Tree answers.
- **O2:** whether PR-1c routing ships in the next release.
- **O3:** whether to run D1 on production, and with what budget.
