## V93-SEC-3 upgrade (#247): legacy pending review lost; legacy json rows mis-revived (2026-12-05)

- **Symptom (CI on langgraph 1.x / checkpoint 4.x):** a thread paused at `interrupt()` under
  0.2.x showed no interrupt in `get_state().tasks[].interrupts`, so the HITL gate
  (`main._detect_query_interrupt`) would not show the pending review after the upgrade. Resume
  still worked.
- **Root cause (proven, not inferred):** the pending `__interrupt__` write is stored under the task
  id 0.2.76 derives: uuid5 over (checkpoint id, ns, step, node, `__pregel_pull`, trigger `retrieve`).
  The fixture's stored id `bb775013-…` is reproduced exactly by that rule. langgraph 1.x migrates
  the trigger channel `<node>` to `branch:to:<node>` (`StateGraph._migrate_checkpoint`), so it
  derives `0ac02642-…` and `read_task_statuses` attaches nothing.
- **Fix:** `app/graphs/hitl.pending_review` (used by `_detect_query_interrupt`) falls back to the
  current checkpoint's pending `__interrupt__` writes when no task carries one. No checkpoint is
  rewritten or deleted; no drain is needed.
- **Second finding while rewriting the json-mode tests:** checkpoint 4.x no longer WRITES json
  mode, but json rows written by 2.x are still LOADED, and 4.x's `_revive_lc2` ignores `method`
  (a 2.x `datetime` row with `fromisoformat` revives to None) and revives only its own safe list
  (a 2.x `Interrupt` row would stay a dict). `HardenedJsonPlusSerializer` now revives its exact
  allowlist itself, so 2.x and 4.x give the same values.
- **Regression:** `tests/test_checkpoint_legacy_rows.py` (pending review via the app helper, the
  0.2 task id pinned, finished thread -> None); `tests/test_checkpoint_serde_hardening.py` now loads
  real 2.0.21 json rows (`fixtures/checkpoint_json_rows_cp2021.json`, generated on the old pins)
  and hand-made plain-JSON rows instead of relying on `dumps_typed` to choose json mode. The old
  precondition test is now version-aware: json on 2.x, never json on >= 3.

## HITL review lookup failed open (fixed V9.6, Codex #247 P1/P2)

**Symptom (review):** `hitl.pending_review` returned `None` ("no pending review") when
`get_state` or the migrated-thread `get_tuple` fallback raised. The query worker then finalized
the answer. The ReviewGate interrupts *after* the answer is generated, so a lookup failure
could publish an answer nobody approved. The fallback also took the first `__interrupt__` write
without checking that it was the only one.

**Root cause:** "could not tell" and "not paused" shared one return value.

**Fix:** `ReviewStateUnknown` is raised when, on a graph with a checkpointer:
- the state cannot be read;
- a paused migrated thread's checkpoint cannot be read;
- the thread waits on more than one node;
- there is not exactly one interrupt write holding exactly one review.

The worker's `except` records the job as an error, never an answer. A graph without a
checkpointer still returns `None`.

**Regression:** `BE/tests/test_hitl_fail_closed.py` (11 cases, including the exact Codex case:
paused, no task interrupts, `get_tuple` raises).

**Prevention:** a security gate's lookup returns three outcomes, not two. "Unknown" must block.

**Round 4 follow-up (Codex P2/P3):** the "one node, one review" checks first ran only on the
migrated fallback. Both branches go through them now. `test_resume_worker_records_an_error_...`
drives the real `/query-resume` worker. Mutant `get_tuple` failure -> `return None`: 2 tests
fail (killed).

**Regression caught by CI on `4db4eea`:** the first version returned `None` up front for any graph
without a `checkpointer` attribute. The `test_query_resume_endpoint` mock graph has none, so its
paused review read as "no review" and was finalized. 5 integration tests failed.
- **Fix:** `None` only when `get_state` *fails* on a graph without a checkpointer. A readable
  paused state always yields its review.
- **Test:** `test_paused_graph_that_exposes_no_checkpointer_attribute_still_returns_its_review`.
- **Lesson:** guard on the failure, not on how the object looks.
