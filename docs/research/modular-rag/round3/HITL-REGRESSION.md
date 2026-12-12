# Round 3 — HITL regression: cache paths and ReviewGate (PR-R3-07)

Base: `origin/integ/modular-rag` at `159626749ea9a9c282d928b5e6b330b92a60339a` (after #304).
Branch: `feat/mr-r3-cache-epoch`. Companion: [CACHE-CONSISTENCY.md](CACHE-CONSISTENCY.md).
Playbook: `.playbook/known-issues.d/mr-r3-cache-epoch-hitl.md` (HITL-C1, CACHE-E3).

## Verdict

**FIXED: with HITL on, no cached answer reaches the user without ReviewGate.** The one
bypass (SEC-07 in `14-SECURITY-INVARIANTS.md`) was the single-flight path in `main.py`,
which ran before the graph. Pending and rejected answers were already never cached by the
graph; tests now pin that, plus edit, cancel, duplicate resume and old checkpoints.
**HITL stays off in production config** (`HITL_ENABLED=0` in `.env.example.aws`).

## Findings (file:line on the base commit)

| ID | Finding | Where |
|---|---|---|
| HITL-C1 (SEC-07) | `_single_flight_try` serves `_get_cached_query` results and marks the job `done` before `QUERY_GRAPH` is invoked: a warm L1/L2 hit (`:662-668`) and a follower that sees its leader's cached answer (`:702`, `:717`). In the graph a CacheLookup hit is routed to ReviewGate (`query_graph.py:1173`); this path never reaches it. Needs HITL on and Redis on (`_single_flight_try` returns early without Redis, `main.py:644-648`). | `BE/app/main.py:607-724`, called at `:4929` |
| HITL-C2 | A paused checkpoint whose cache key predates the epoch (or predates a restart, `gen` 0 again) passed `_cache_key_is_current`, so an approve after a soft delete could cache an answer citing the deleted document. The PR-R3-02 resume scope check refuses when evidence stems are no longer owned; this closes the cache side too. | `main.py:419-432` (see CACHE-E3) |
| HITL-D1 (not fixed) | `HITL_ENABLED` defaults to **1** in code (`BE/shared/config.py:125`, `:210`) and in `docker-compose.yml:57`, which also sets `REDIS_URL` (`:70`). So the dev compose stack had HITL-C1 live. Production config sets `HITL_ENABLED=0` and an empty `REDIS_URL` (`.env.example.aws:87`, `:90`). | owner decision |

Checked and already correct on base (now pinned by tests): ReviewGate sets
`cache_write_allowed = action != "reject"` (`query_graph.py:1151`); Finalize runs only after
ReviewGate when HITL is on, so a pending answer has no write path; `/query-resume` answers
409 for a job that is not `interrupted`; `_mark_query_interrupted` stores the draft in the job
record only, never in a cache.

## Fix

`main._hitl_active()` is true when `get_settings().hitl_enabled` is true or the compiled
`QUERY_GRAPH` has a `ReviewGate` node; an unreadable flag counts as on. `_single_flight_try`
returns "bypass" first thing when it is true (`bypass_hitl` metric). Every HITL answer then
goes through the graph, where a cache hit is reviewed like a generated one. Coalescing is off
under HITL, which costs nothing useful: a leader pauses for a human, so followers could only
wait 120 s and fail open. With HITL off the path is unchanged.

Only post-approval payloads are cached: approve writes the draft once, edit writes the edited
text (never the draft), reject and cancel write nothing.

## Tests

`BE/tests/test_mr_r3_hitl_regression.py`: 13 tests.

| Test | Level | On base `1596267` |
|---|---|---|
| `test_route_approved_answer_is_reviewed_again_not_served_warm` (query → pending, nothing cached → approve → cached in L1 and L2 → same question → `interrupted` with the cached answer under review) | `/query` + `/query-resume`, real graph, local Redis | **fails** (`done`) |
| `test_route_single_flight_result_does_not_bypass_review` (lock held by another leader) | `/query`, local Redis | **fails** (`done`) |
| `test_pre_round3_checkpoint_resume_cannot_write_the_cache` (key without `epoch`, state without `authorized_scope`) | graph + real L1 | **fails** (written) |
| `test_hitl_active_follows_the_flag` | unit | fails (new helper) |
| `test_pending_review_writes_nothing`, `test_approve_caches_the_approved_payload_once`, `test_edit_caches_the_edited_answer_not_the_draft`, `test_reject_then_duplicate_resume_never_writes`, `test_rejected_cached_answer_is_not_written_back`, `test_cancel_while_pending_writes_nothing` | graph | pass |
| `test_epoch_checkpoint_resumed_after_a_delete_cannot_write` | graph + real L1 | passes (process generation) |
| `test_route_reject_then_same_question_drafts_again` (reject → nothing in L1/L2 → duplicate resume 409 → new draft) | route | passes |
| `test_route_edit_caches_only_the_edited_answer` | route | passes |

The route tests use the local Redis (db 5 via `REDIS_URL`) because single-flight, where the
bypass lived, only runs with Redis; they skip if it is unreachable. They patch the
embedding call to a constant vector and use a real `RetrievedChunk` (a stub object makes
`retrieval_put` raise and mark Redis unavailable, which would hide the L2 path).

### Full suite

Run with `env5.sh` (PostgreSQL `studymap5_test`, Redis db 5, `SKIP_MODEL_LOAD=1`):
`python -m pytest -q --timeout=60 --timeout-method=thread -p no:cacheprovider` in `BE/`.
Branch: **3716 passed, 102 skipped, 0 failed**. Base `1596267`: 3679 passed, 102 skipped,
0 failed. New files: 37 passed (24 cache epoch, 13 HITL).

## Limitations

- A cached answer a reviewer rejected stays in the cache (it was approved earlier); under HITL
  it is only ever shown again through ReviewGate. Rejecting does not evict it.
- `_hitl_active()` reads the flag at request time; the graph reads it at build time. If they
  differ, the bypass errs on the HITL side (either one on → bypass).
- No browser/FE check of the review UI was run: **NOT RUN** (backend-only task).
- Old checkpoints from before Round 3 still resume (PR-R3-02 policy); they just cannot write
  the cache.
