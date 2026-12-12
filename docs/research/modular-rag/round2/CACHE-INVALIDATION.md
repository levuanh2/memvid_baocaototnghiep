# Round 2 — Cache invalidation (PR-1a)

PR [#285](https://github.com/levuanh2/memvid_baocaototnghiep/pull/285). Findings GEN-05, GEN-06, RET-04, SEC-08.

## Production cache state (read-only EC2, 2026-12-11)

`REDIS_URL` is empty. Only the L1 in-process exact cache is active: OrderedDict, 200 entries, TTL 1800 s, one gunicorn process (`-w 1 -k gthread --threads 4`).

## What changed

| Layer | Before | After |
|---|---|---|
| L1 key | question + scope + flags | + `index_version()` + process cache generation |
| `index_version()` | mtime/size of `index.json` | + `memory/memory_index.json` + `memory/memory_trees.json` |
| `DELETE /sources/<id>` (FE route) | no invalidation | `invalidate_query_caches("delete_source")` |
| `delete_source_v2` | Redis only | success, failure, and again after the `.bak` rollback |
| Soft delete (`api_documents_delete`, bulk) | none | `invalidate_query_caches(...)` |
| Write of an answer computed before a change | allowed | refused inside the L1 lock (`_cache_key_is_current`) |
| Answer with no evidence ids | cached | not cached |

`invalidate_query_caches(reason)` bumps the generation, clears L1, calls `llm_cache.invalidate_all()` (Redis no-op in production) and logs the reason.

## Ceilings (documented, not fixed)

- The generation is per process. More gunicorn workers would need a shared epoch (Redis).
- **Redis L2 is not safe to enable.** Its buckets do not include the generation, and the stale check runs before `semantic_store` instead of inside it. A soft delete leaves `index.json` unchanged. Precondition for `REDIS_URL`: generation in `_bucket_id` / `_retrieval_key` plus a re-check in `semantic_store`. This matches the brief: do not enable Redis while a bypass is open.
- Soft delete has a micro-window between `soft_delete()` and the invalidation in which an L1 hit can still be served.
- Every upload changes `index.json`, so all L1 entries become misses after an upload. Accepted: correctness over hit rate.

## Evidence

`test_mr_pr1a_correctness.py`:
- every delete route calls invalidation with its reason (including bulk and both v2 failure reasons);
- an answer computed before invalidation is not written;
- the key changes when a Memory Tree file changes;
- an empty-evidence answer is not cached.

All fail on `dd3427e1`. The D1 "Cache L1" production test case (0 provider calls) is in OWNER-DECISIONS.md and has **not** been run.
