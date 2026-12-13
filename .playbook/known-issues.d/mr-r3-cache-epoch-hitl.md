# Round 3 PR-R3-07 — cache epoch for Redis L2, soft-delete window, HITL cache bypass (2026-12-12)

Base: `15962674` (`origin/integ/modular-rag`). Branch `feat/mr-r3-cache-epoch`.
Regression tests: `BE/tests/test_mr_r3_cache_epoch.py`, `BE/tests/test_mr_r3_hitl_regression.py`.
Design and evidence: `docs/research/modular-rag/round3/CACHE-CONSISTENCY.md`, `HITL-REGRESSION.md`.
Redis and HITL stay off in production config; nothing here turns either on.

## CACHE-E1 — Redis answer bucket and retrieval key had no generation

- **Symptom (Redis on only):** after a soft delete, an L2 answer or retrieval entry computed
  from the deleted document stayed reachable whenever the `invalidate_all()` key scan missed
  it (Redis error, scan race, another namespace writer), for up to the TTL (48 h / 1 h).
  A query paused between `_set_cached_query`'s generation check and `semantic_store`
  wrote its pre-delete answer into the live bucket (Round 2 ceiling, review agy P2-1a).
- **Root cause:** `_bucket_id` (`llm_cache.py:251` on base) and `_retrieval_key` (`:666`) used
  the LIVE `index_version()` and no generation; a soft delete does not change `index.json`.
  `semantic_store` (`:626`) recomputed the bucket at write time instead of using the key's.
- **Fix:** an epoch token per cache scope plus a corpus epoch (`read_epoch`, `bump_epoch`),
  in Redis when Redis is on (INCR, shared by workers) and in process otherwise. It is part of
  every answer bucket and retrieval key. `semantic_store` and `retrieval_put` take the epoch
  and index version the query STARTED with, refuse when either changed, and build the bucket
  from those same values, so a write that races past the check lands in a bucket no reader
  computes. `invalidate_all()` skips epoch keys (a reset counter would revive old tokens;
  an external reset is handled by the nonce, CACHE-E5).
- **Prevention:** a cache write carries the versions read at lookup time and is checked
  against the live ones at write time; never recompute a write key from live versions.

## CACHE-E2 — a slow retrieval repopulated the retrieval cache with deleted chunks

- **Root cause:** `retrieve_faiss_node` called `retrieval_cache_put` after the retriever
  returned; the key used the version live at put time (`query_graph.py:499` on base).
- **Fix:** the node reads `data_version(scope)` (index version + epoch) before retrieving and
  passes it to both get and put (7th positional argument, so the evaluation adapter's
  `lambda *args` doubles still work). `retrieval_put` refuses a version that is no longer live.

## CACHE-E3 — per-process generation: other workers and restarts

- **Root cause:** `_query_cache_gen` (`main.py:314`) is per process and starts at 0. With Redis
  and several workers, worker B's delete never invalidated worker A's L1. After a restart, a
  paused HITL checkpoint's key (`gen` 0, unchanged `index.json` after a soft delete) looked
  current again, so approving it could cache an answer citing a document deleted meanwhile.
- **Fix:** the L1 key carries the epoch too (`_make_query_cache_key`), and
  `_cache_key_is_current` / `_get_cached_query` check it. The local token has a boot nonce, so
  no pre-restart key is current. A route key with `gen` but no `epoch` (pre-Round-3
  checkpoint) is never current: it can neither read nor write.

## CACHE-E4 — soft-delete micro-window served the deleted document's answer

- **Root cause:** `api_documents_delete` committed `_docs.soft_delete()` (`main.py:3095`) and
  only then called `invalidate_query_caches` (`:3096`); same for bulk (`:3524-3525`). A read in
  between hit L1.
- **Fix:** `_query_cache_quiesced(scope)` brackets the mutation: `begin_invalidation` bumps
  the epoch and marks a change in progress (local counter + Redis key with a 60 s safety TTL),
  L1 is cleared; `read_epoch` returns None inside the window, which no key matches, so nothing
  is read or written. `end_invalidation` bumps the epoch again BEFORE closing the window. A
  failing mutation still closes it (`finally`).
- **Ceiling:** hard deletes (`delete_source`, `delete_source_v2`) are not bracketed; they rewrite
  `index.json`, which changes the index version in every key immediately.

## CACHE-E5 — review of PR #308: epoch reset (ABA), local fallback in an outage, busy-marker races

Base: `1489a5df` (PR #308 head). Found by the AI review `claude-review-pr308.md` (P2-1..P2-3),
P2-1 and P2-2 confirmed with a probe against a real Redis.

- **P2-1 root cause:** the Redis token `r<g>.<s>` came from two plain counters. A restart
  without persistence, `FLUSHDB` or `allkeys-*` eviction (the compose Redis runs
  `allkeys-lru`, no AOF/RDB) reset them, and as they climbed back an old token became
  current again: another worker's L1 served a deleted document's answer.
- **P2-1 fix:** nonce and counters in ONE hash `<ns>:<env>:epoch:state` (`nonce`, `g`,
  `s:<tag>`; `HMGET`, `HINCRBY`). A missing nonce is created with `HSETNX` and read back, so
  a reset always yields a new nonce. Token `r<nonce>.<g>.<s>`.
- **P2-2 root cause:** after any Redis error, `mark_unavailable()` made `get_redis()` return
  None for 60 s and `read_epoch` handed out the LOCAL token, which another worker's delete
  never moves.
- **P2-2 fix:** when Redis is configured (`REDIS_URL` set and cache enabled, or a test client
  injected) and the epoch cannot be read, `read_epoch` returns None (no cache read or write).
  A failed bump sets a pending flag that the next successful `read_epoch` replays first.
  Redis not configured: local tokens, unchanged.
- **P2-3 root cause:** `INCR` then `EXPIRE`, and `DECR` then `DEL`, were separate calls: a
  crash between the first two left a marker with no TTL, and a worker's `DEL` could delete
  a marker another worker had just raised.
- **P2-3 fix:** two Lua scripts (`INCR`+`EXPIRE`; `DECR` and `DEL` if <= 0).
- **Prevention:** a version counter in a store that can lose data must carry an identity
  that is lost with it (nonce in the same key). A shared-state guard must never fall back to
  a per-process value. Multi-step marker updates go in one script.
- **Regression tests (`BE/tests/test_mr_r3_cache_epoch.py`, all fail on `1489a5df`):**
  `test_epoch_counter_reset_never_revives_an_old_token` (evict, FLUSHDB),
  `test_redis_read_failure_means_no_cache_read_or_write` (error, unavailable window),
  `test_redis_bump_failure_means_no_cache_until_the_bump_is_replayed`,
  `test_busy_marker_has_a_ttl_even_if_the_process_dies_after_incr`,
  `test_closing_a_window_never_deletes_another_workers_marker`,
  `test_busy_marker_always_has_a_ttl_under_concurrent_begin_end`. A fakeredis variant is
  skipped when fakeredis is not installed.
- **Trap:** with P2-2, a test that relies on L1 while `REDIS_URL` is set inherits any open
  unavailable window from an earlier test and sees no caching. Pin Redis off in such a
  fixture (`test_mr_pr1a_correctness.py` `be`). Redis doubles need `hsetnx`/`hmget`/`hincrby`.
- **Still open:** a bump lost when the process exits before Redis returns, or read around by
  another worker before the replay (bounded by the entry TTL); P2-4 (round trips), P2-5
  (rejected cached answer stays cached), N1-N6. See CACHE-CONSISTENCY.md "Limitations".

## HITL-C1 (SEC-07) — single-flight served cached answers past ReviewGate

- **Symptom (HITL on + Redis on, e.g. the dev docker-compose defaults):** a second identical
  question was answered from cache with status `done`, never `interrupted`; a single-flight
  follower returned its leader's cached answer the same way.
- **Root cause:** `_single_flight_try` (`main.py:607`) runs BEFORE the graph and finalises a
  job from `_get_cached_query` (warm hit `:662-668`, follower `:702`, `:717`). In the graph a
  cache hit is routed to ReviewGate; this path never reaches the graph.
- **Fix:** `_hitl_active()` (flag as read now, or a compiled graph with a `ReviewGate` node;
  unreadable flag counts as on) makes `_single_flight_try` bypass (`bypass_hitl` metric).
  With HITL on every answer goes through the graph. Pending answers are never cached (Finalize
  runs only after ReviewGate) and rejected ones are not (`cache_write_allowed=False`); tests
  pin both, plus edit, cancel, duplicate resume and old checkpoints.
- **Prevention:** any path that answers without the graph must check `_hitl_active()`.

## Not fixed (owner decision)

- `shared/config.py` defaults `HITL_ENABLED` to **1** in code, and `docker-compose.yml` defaults
  it to 1 with Redis on. Production config (`.env.example.aws`) sets `HITL_ENABLED=0` and an
  empty `REDIS_URL`. This PR does not change any default.

## Test-harness trap found on the way

- `tests/_qg_build.StubChunk` is not a dataclass. With Redis on, `retrieval_put` raises on it
  and calls `mark_unavailable()`, so every later Redis assertion in the test passes vacuously.
  Redis-on graph tests use a real `RetrievedChunk` and assert `get_redis()` is still live.
