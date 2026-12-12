# Round 3 — Cache consistency: epoch for L1, Redis L2 and the retrieval cache (PR-R3-07)

Base: `origin/integ/modular-rag` at `159626749ea9a9c282d928b5e6b330b92a60339a` (after #304).
Branch: `feat/mr-r3-cache-epoch`. Companion: [HITL-REGRESSION.md](HITL-REGRESSION.md).
Playbook: `.playbook/known-issues.d/mr-r3-cache-epoch-hitl.md`.

## Verdict

**FIXED for the four stale-serve windows below**, with tests that fail on the base commit.
Redis L2 is now consistent with deletes in the way the Round 2 precondition asked for
(generation in `_bucket_id` and `_retrieval_key`, re-check inside `semantic_store`).
**Redis stays disabled by default and in production config**; this PR does not enable it
and does not change any default. Turning Redis on remains an owner decision (see
Limitations).

## Findings (file:line on the base commit)

| ID | Finding | Where | Needs |
|---|---|---|---|
| CACHE-E1 | Redis answer bucket and retrieval key had no generation; a soft delete leaves `index.json` unchanged, so the bucket stayed the same. Only the `invalidate_all()` key scan removed old entries. `semantic_store` recomputed the bucket from live versions at write time, so a query that passed `_set_cached_query`'s check before a delete wrote its pre-delete answer into the live bucket. | `BE/app/domains/cache/llm_cache.py:251-263` (`_bucket_id`), `:626` (store bucket), `:666-675` (`_retrieval_key`); `BE/app/main.py:476-479` (the ponytail comment naming the gap) | Redis on |
| CACHE-E2 | A slow retrieval cached its chunks under the version live at put time, i.e. after a delete that ran while the retriever worked. | `BE/app/graphs/query_graph.py:477-501`, `llm_cache.py:704-720` | Redis on |
| CACHE-E3 | The generation is per process and starts at 0. Another worker's delete never invalidated this worker's L1. After a restart, a paused checkpoint's key (`gen` 0, same `index.json` after a soft delete) looked current again. | `main.py:314`, `:393`, `:419-432` | Redis on (workers) / restart (HITL checkpoint) |
| CACHE-E4 | Soft-delete micro-window: the row was committed, then caches were purged; an L1 hit in between served the deleted document's answer. | `main.py:3095-3096` (single), `:3524-3525` (bulk) | always (L1 is production's only layer) |

## Design

- **Epoch token.** `llm_cache.read_epoch(scope)` returns `r<nonce>.<corpus>.<scope>` when
  Redis is on, or `l<boot>.<corpus>.<scope>` from in-process counters when Redis is not
  configured. With Redis on, nonce and counters live in ONE hash, `<ns>:<env>:epoch:state`
  (fields `nonce`, `g`, `s:<scope tag>`), read with `HMGET`; `bump_epoch(scope=None)` moves
  `g` (and the scope field when given) with `HINCRBY`. When the hash has no nonce (first use,
  or after a restart without persistence, `FLUSHDB` or eviction), the reader creates one with
  `HSETNX` and reads again, so counters and nonce disappear together and every token from
  before the reset is stale (review P2-1, ABA). The local boot nonce does the same for a
  process restart. Epoch keys (`<ns>:<env>:epoch:*`) are skipped by `invalidate_all()`.
- **Redis configured but not answering.** When `REDIS_URL` is set (or a test client is
  injected) and an epoch read fails, or `get_redis()` is in its 60 s unavailable window,
  `read_epoch` returns None: no cache read or write until Redis answers again. It never
  falls back to the local token, which another worker's delete cannot move (review P2-2).
  A bump that cannot reach Redis sets a pending flag; the next `read_epoch` that reaches
  Redis first replays it (`HINCRBY g 1`), and returns None if the replay fails.
- **Where it goes.** `_make_query_cache_key` adds `"epoch"`; `_bucket_id` hashes the epoch
  (answer bucket and single-flight key); `_retrieval_key` hashes `data_version(scope)` =
  index version + epoch. `source_context_hash` (conversation scoping) keeps the pre-epoch
  hash on purpose (`epoch=_NO_EPOCH`), so conversation context does not reset on every delete.
- **Write validation.** A write carries the versions read when its query started (the cache
  key; for retrieval, the `data_version` read before the retriever ran, passed as the 7th
  positional argument). `_cache_key_is_current`, `semantic_store` and `retrieval_put` refuse
  when either the epoch or the index version changed. The bucket/key is built from those
  start-time values, so a write that races past the check lands where no reader looks; L2
  writes also re-read the epoch after writing and delete their entry if it moved.
- **Reads.** `_get_cached_query` and `semantic_lookup` return a miss for a stale key before
  touching L1 or Redis.
- **Invalidation.** `invalidate_query_caches(reason)` bumps the corpus epoch first, then the
  process generation and L1 clear, then the `invalidate_all()` scan (kept as defence in depth;
  correctness no longer depends on it).
- **Soft-delete window.** `main._query_cache_quiesced(scope)` wraps `soft_delete` /
  `bulk_soft_delete`. `begin_invalidation` marks a change in progress (local counter plus a
  Redis key `<ns>:<env>:epoch:busy` with a 60 s safety TTL) and bumps the epoch; L1 is cleared. While it is open
  `read_epoch` returns None, which no key matches: nothing is read or written. On exit
  (also on an exception) `end_invalidation` bumps the epoch again **before** closing, so an
  answer computed inside the window from pre-commit data never becomes current. The route
  still calls `invalidate_query_caches("document_soft_delete")` inside the window (the Round 2
  source-inspection test keeps holding).
- **Busy marker updates are atomic** (review P2-3). Open: one Lua script,
  `INCR` + `EXPIRE`, so the marker never exists without a TTL. Close: one Lua script,
  `DECR` and `DEL` only if the result is <= 0, so a worker that closes its window cannot
  delete a marker another worker raised between its DECR and DEL.
- **Redis off.** Same behaviour as before except that the soft-delete window is closed,
  pre-restart checkpoint keys are not current, and `_get_cached_query` also checks
  `index_version` on read (stricter: an `index.json` rewrite makes L1 stale before
  `invalidate_query_caches` runs; costs a few file stats per lookup). No new Redis call.
- **Ownership change.** No route changes a document's owner today (grep of `main.py`); a
  future one must call `invalidate_query_caches` (or `bump_epoch(scope)`) like the delete
  routes. Hard deletes are not bracketed: they rewrite `index.json`, which changes the index
  version in every key at once.

## Tests

`BE/tests/test_mr_r3_cache_epoch.py`: 24 tests at `1489a5df`, 33 after the review
follow-up below (Redis on = local Redis db 5 under a random
namespace; Redis off = no client).

| Test | Redis | On base `1596267` |
|---|---|---|
| `test_epoch_bump_alone_invalidates_answer_and_retrieval_caches` (key scan disabled) | on / off | **fails** (on) / passes (off) |
| `test_l2_write_that_races_an_invalidation_is_never_served` | on | **fails** |
| `test_delete_in_another_worker_invalidates_this_workers_l1` | on | **fails** |
| `test_checkpoint_key_from_before_a_restart_is_not_current` | off | **fails** |
| `test_slow_retrieval_started_before_a_delete_cannot_fill_the_retrieval_cache` (with positive control) | on | **fails** |
| `test_generation_spanning_a_delete_in_another_worker_cannot_write` | on | **fails** |
| `test_read_between_soft_delete_commit_and_purge_serves_nothing` (single, bulk; Flask route) | off | **fails** ×2 |
| `test_generation_that_spans_a_soft_delete_cannot_write_its_answer` (event in the generator, real DELETE route, positive control) | on / off | passes (base gen check already refuses L1/L2 in one process) |
| `test_cross_user_isolation_still_holds` | on / off | passes |
| `test_failed_soft_delete_still_closes_the_window`, `test_redis_off_behaviour_is_unchanged_for_a_plain_hit` ×2 | — | pass |
| epoch API: `test_epoch_moves_on_bump_and_is_none_inside_a_change_window` ×2, `test_invalidate_all_never_resets_an_epoch`, `test_scope_epoch_*` ×4, `test_retrieval_put_with_a_version_from_before_a_delete_is_refused` | — | fail (API absent) |

Base check: `git stash push -- BE/app`, run both new files, `git stash pop`. On base:
20 of 37 fail (8 epoch-file guards and 3 HITL guards for behavioural reasons, the rest
because the API is new); on the branch all 37 pass. The guard fixtures use
`monkeypatch.setattr(..., raising=False)` only so that they can run on the base.

Runs (env `env5.sh`: PostgreSQL `studymap5_test`, Redis db 5, `SKIP_MODEL_LOAD=1`):

- New files: `test_mr_r3_cache_epoch.py` + `test_mr_r3_hitl_regression.py`: **37 passed**.
- Related existing: `test_llm_cache.py`, `test_single_flight.py`, `test_mr_pr1a_correctness.py`,
  `test_hitl_graph.py`, `test_hitl_fail_closed.py`, `test_query_resume_endpoint.py`,
  `test_cache_ownership.py`, `test_mr_r3_authorized_scope.py`, `test_mr_pr4_graph_eval.py`,
  `test_conversation_cache_safety.py`, `test_overload.py`: **181 passed**.
- Full backend suite on the branch (commit with code + tests): **3716 passed, 102 skipped,
  0 failed**. Base `1596267` with the same env: 3679 passed, 102 skipped, 0 failed
  (+37 = the two new files). An earlier run showed 2 failures in source-inspection tests
  (`inspect.getsource` reads the file on disk) because `main.py` was edited while the suite
  ran; they pass when re-run and in the final run.

### Follow-up to review PR #308 (P2-1, P2-2, P2-3)

Base for this follow-up: `1489a5dfd84e685689c9788de996058474e7f1e5` (PR #308 head).
Changes: `BE/app/domains/cache/llm_cache.py` only (epoch helpers); no change to `main.py`.
Eight new tests in `test_mr_r3_cache_epoch.py`, all Redis on (local Redis db 5, random
namespace), plus one fakeredis test that is skipped because fakeredis is not installed:

| Test | Guards | On `1489a5df` |
|---|---|---|
| `test_epoch_counter_reset_never_revives_an_old_token[evict_epoch_keys]`, `[flushdb]` (FLUSHDB only on a non-zero db) | P2-1 | **fail** ×2 ("token from before the reset revived": L1 hit) |
| `test_epoch_counter_reset_on_fakeredis_never_revives_an_old_token` | P2-1 | SKIPPED (fakeredis not installed) |
| `test_redis_read_failure_means_no_cache_read_or_write[read_error]`, `[unavailable_window]` | P2-2 | **fail** ×2 (local token `l<boot>.0.0` instead of None) |
| `test_redis_bump_failure_means_no_cache_until_the_bump_is_replayed` | P2-2 | **fail** (local token `l<boot>.1.1`) |
| `test_busy_marker_has_a_ttl_even_if_the_process_dies_after_incr` (EXPIRE fails after INCR) | P2-3 | **fail** (TTL -1) |
| `test_closing_a_window_never_deletes_another_workers_marker` (worker B's INCR placed between A's DECR and DEL) | P2-3 | **fail** (B's marker deleted) |
| `test_busy_marker_always_has_a_ttl_under_concurrent_begin_end` (8 threads × 40, timing-based) | P2-3 | **fail** in the one run made |

Guard check: `git stash push BE/app/domains/cache/llm_cache.py`, run the file, `git stash pop`:
8 failed, 24 passed, 1 skipped; on the branch 32 passed, 1 skipped.

Tests adjusted: the "another worker" helper in this file now bumps both the old counter key
and the hash field (`_other_worker_bump`), and `test_invalidate_all_never_resets_an_epoch`
no longer pins the token text. The Redis doubles in `test_llm_cache.py` and
`test_single_flight.py` gained `hsetnx` / `hmget` / `hincrby`. The `be` fixture in
`test_mr_pr1a_correctness.py` now pins Redis off: with `REDIS_URL` set (env5.sh), an
earlier test's Redis error left the real client's unavailable window open, and under P2-2
the epoch is then None, so its L1 assertions failed in the full run only.

Full backend suite after the follow-up (env5.sh): **3724 passed, 103 skipped, 0 failed**
(+8 passed, +1 skipped against the 3716 / 102 of `1489a5df`).

One existing test changed: `tests/test_single_flight.py` fixture patches
`main._hitl_active` to False, because coalescing is now bypassed when HITL is on and the
code default of `HITL_ENABLED` is on.

## Limitations

- **Redis down at invalidation time.** The deleting process stops caching (None tokens)
  and replays its bump on its next `read_epoch` that reaches Redis. Two gaps remain: (1) if
  that process exits before Redis comes back, the bump is lost; (2) another worker that
  reads Redis after it recovers but before the replay sees the old token. In both cases an
  entry from before the delete (another worker's L1, or an L2 entry) can be served until its
  TTL (L1 30 min, L2 48 h, retrieval 1 h). The delete itself is never blocked.
- **Redis configured but down = no caching.** While the epoch cannot be read, L1 is off
  too (every query runs the graph). This trades hit rate for correctness during an outage;
  latency under it was not measured: **NOT RUN** (no load test in scope).
- **Redis reset (restart without persistence, FLUSHDB, eviction).** Covered by the nonce:
  old tokens never become current again. A reset of only the busy marker reopens reads
  during an open window; the closing bump still invalidates what is written meanwhile.
- **Busy marker TTL.** A soft delete slower than 60 s reopens reads before it finishes; the
  closing bump still invalidates anything written meanwhile. A process that dies between
  open and close keeps every worker's cache closed for at most the TTL.
- **Lua required.** The busy marker uses `EVAL`; a Redis without scripting (or a proxy that
  blocks it) makes `begin_invalidation` fail, which marks Redis unavailable, so caching
  stops for 60 s (fail-closed). Not tested against such a server.
- **Per-scope epoch** is exposed and tested, but every current invalidation also moves the
  corpus epoch (a stem can be owned by several users), so today it adds no selectivity.
- **Cost with Redis on:** reading the epoch is one `GET` (busy marker) plus one `HMGET`
  (two more calls only when the nonce is created). A cache-miss query still reads the epoch
  about 12 times, one of them under `_query_cache_lock` (review P2-4, not addressed here).
  Not measured. Redis is off in production.
- **Hit-rate cost:** every invalidation now orphans every L1/L2 entry (already true for L1 in
  Round 2). No hit-rate measurement was run: **NOT RUN** (no production traffic, by brief).
- Multi-turn follow-ups and `source_context_hash` are unchanged.

## What stays off in production

`REDIS_URL` empty and `HITL_ENABLED=0` in `.env.example.aws`; neither is changed. No
production model loader, tracing, CI workflow, index or data was touched.
