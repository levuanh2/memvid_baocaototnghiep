# Round 3 EVAL-GRAPH-AUTH-01 — graph evaluation inherited the host auth policy (2026-12-13)

- **Symptom:** on a host with `AUTH_PROTECT_APP_APIS=true`, `GraphEvaluationAdapter` got
  `status_code 403` / `payload.scope_status INVALID_SCOPE` and no evidence for every question.
  The adapter turned that into an empty trace; the runner scored it as a retrieval miss
  (recall 0) and wrote `aggregate.json` / `aggregate_metrics.json` with status SUCCESS.
  Found by the independent QA agent on merged PR #299 (PR #301).
- **Root cause:** two separate faults.
  1. `build_query_graph.check_sources_node` read the process env through `_auth_required()`.
     The adapter builds a public scope (`auth_protected=False`, no user), so a protected
     host made the graph reject its own evaluation scope (`scope_not_protected`).
  2. The adapter never looked at `status_code`, `scope_status` or `error` after
     `graph.invoke`. Any terminal graph state (403, 500 from ErrorHandler, 499 cancel)
     became "no evidence".
- **Fix:**
  - `build_query_graph(..., auth_required=None)`: `None` keeps the production behaviour
    (env read on every request); a bool or a zero-argument callable sets the policy for
    that graph instance only; any other type raises `TypeError`. `app/wiring.py` does not
    pass it, so `/query` is unchanged.
  - The adapter passes `auth_required=False` for its own isolated graph. It never sets,
    clears or reads `AUTH_PROTECT_APP_APIS`; concurrent production graphs keep enforcing it.
    A non-public `cache_scope` still fails closed with the instance policy off.
  - `evaluation/graph_adapter._raise_on_graph_failure`: 401/403 or `INVALID_SCOPE` raises
    `PermissionError`; `error` set, `cancelled`, or any other status >= 400 raises
    `RuntimeError`. Messages hold only the status code, never payload text. The runner
    already turns an adapter exception into `INVALID`, `error_summary.json`, exit code 2
    and no aggregate files; the tests pin that.
- **Regression:** `BE/tests/test_mr_r3_eval_auth_isolation.py` (env off and on, env still
  true during and after the run, adapter passes the instance policy, a protected graph built
  without the parameter rejects a public scope while an evaluation is paused inside invoke,
  per-instance policy unit tests, runner INVALID + nonzero + no aggregates for 403 / 401 /
  INVALID_SCOPE / 500 / 499 and for a raised `PermissionError`, positive control publishes
  recall 1.0 with auth env on and off). 15 of its 20 tests fail on the pre-fix base.
  `test_mr_pr4_graph_eval.py::test_non_numeric_evidence_ids_do_not_crash` used to accept an
  empty trace from a crashed FAISS node; it now checks id conversion on a successful run and
  expects the crash to raise.
- **Prevention:** a graph built for an isolated purpose (evaluation, tooling) gets its
  policy injected, never by changing process-wide env. An evaluation adapter must treat
  any non-success graph state as an invalid run, not as zero recall.
