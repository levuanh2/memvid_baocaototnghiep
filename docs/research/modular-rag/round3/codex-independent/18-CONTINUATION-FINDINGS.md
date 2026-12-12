# Continuation findings and handoff

## Open blockers

- **PR299-EVAL-AUTH (P1)**, exact `bf997b6a4bfdb4aaa9ccc6c39ed6f7ea0bb07326`: auth OFF isolation control passes; auth ON fails. Delta improved empty scope but did not isolate evaluation authentication. Technical REQUEST_CHANGES posted review #6314736859. Use dependency-injected evaluation policy, preserve global/production auth, test parallel authenticated requests, and do not reuse approval from older heads.
- **EVAL-GRAPH-AUTH-01**: an actual GraphAdapter graph returning 403 INVALID_SCOPE is converted into a successful retrieval miss and aggregate output. Strict xfail reproduces it. Negative control that raises PermissionError is correctly INVALID and produces no aggregate. Authorization errors must become INVALID/FAILED, never a semantic miss. Reproduction and no-aggregate assertion: `test_codex_graph_auth_error_status.py`.
- **HITL-SF-01 (P1, advisory while production HITL remains OFF)**: warm single-flight cache and waiting follower paths finalize cached generation without the HITL review gate when enabled. Two strict xfails exercise real `_single_flight_try` with fake Redis, no application edits. Owner must route both paths through review policy before enabling HITL.
- Existing two Redis stale-write and evidence-projection continuation strict xfails remain reproducible; no cache/HITL production flags were enabled and no Claude-owned application files were edited.

## Duplicate metric semantics and fix

Relevant document identity is unique. Duplicate rank slots remain consumed: precision denominator K; recall credits each relevant ID once; MRR uses the first relevant original position; nDCG credits only the first occurrence at its original position; F1 is computed per query then macro-averaged as before. Recall cannot exceed 1. Explicit legacy occurrence-credit-v1 remains available for historical replay. The QA reference is independent of the production fix.

Draft **#302**, head `d886b1bfafab0ccd8bc42513ca0797590fde43ca`, implements `unique-credit-original-ranks-v2`, manifest/CSV/aggregate/F1 version labels, rejects mixed F1 run versions and preserves old files. Validation 34 passed, 1 missing-dataset smoke skip. Requires independent Claude/agy review, no self-approval or merge. EVAL-DUP-01 is an ordinary passing regression when v2 is present; remains strict xfail only on the legacy integration base.

## Continuing tracks

QA now has 98 passed, 1 skipped (PR300 module absent on base), 9 strict xfails: RET-01 x2, Redis stale writes x2, evidence projection x1, duplicate metrics x1, HITL single-flight x2, graph auth status x1. On PR300 fixed head both RET-01 tests pass normally. Existing checkpoint drills operate on disposable SQLite files; dataset audit and evidence provenance adversarial tests remain offline. Round4 deterministic router proposal remains in 13-ADAPTIVE-ROUTER-SPEC.md; rollout is blocked on authorization/error isolation, review-policy parity, cache races and evidence provenance. No production activation is authorized.
