# Backend request thread audit

Scope: request handlers and the job threads they start in the single web
process. Gunicorn runs one `gthread` worker with `GUNICORN_THREADS=4` by default.
The main SQLAlchemy engine has `pool_size=5`, `max_overflow=5` (10 total), so
four request threads and background jobs can check out connections concurrently.
Each `session_scope()` creates a separate Session; no Session is shared.

| State (file:line) | Thread result | Protection / change |
| --- | --- | --- |
| `app/main.py:198` compiled graphs and HITL checkpointer | Safe | Built at import. Job state is keyed by unique `thread_id`; `SqliteSaver` owns a lock and uses `check_same_thread=False`. No change to resume protocol. |
| `app/main.py:234` jobs maintenance clock | Safe | Existing lock covers expiry check/update. |
| `app/main.py:304` query answer cache | Safe | Existing lock covers OrderedDict read, LRU move, insert, and eviction. |
| `app/main.py:310` rebuild jobs and `:322` query jobs (including HITL resume metadata) | Safe | Existing `jobs_lock` and `query_jobs_lock` guard mutations and snapshots. One process remains mandatory. |
| `app/main.py:4104` `_QUIZ_INFLIGHT` | Safe | Existing lock covers claim/release. One process remains mandatory. |
| `app/main.py:328` SSE slot pool | Fixed | A stream occupies a Gunicorn thread. At most two streams, and never all configured request threads, can stay open. Close and generator completion both release the slot once; excess streams return 503 and the FE polls status. |
| `app/domains/auth/grants.py:52`, `auth/gioi_han.py:42` | Safe | Existing RLocks protect grant store and rate limit map. |
| `app/domains/auth/tokens.py:22` fallback secret | Fixed | Lock prevents concurrent first requests from signing with different ephemeral secrets. |
| `app/db/__init__.py:23` engine and session factory | Safe | Existing initialization lock; pool size 5 + overflow 5. No SQLAlchemy Session singleton. |
| `app/domains/jobs/guided_store.py:21` guided engine | Fixed | Lock covers lazy initialization and reset. |
| `app/domains/jobs/jobs_store.py:11`, `domains/summary/store.py:13`, `domains/mindmap/store.py:12`, `domains/jobs/sessions_store.py:12` | Safe | Existing locks or per-call SQLite connections cover store operations. |
| `app/domains/vectorstore/chunk_text_store.py:15` shared SQLite connection | Fixed | One RLock now spans connection lookup and each complete SQL operation, including reads, writes, and reset. |
| `app/domains/vectorstore/store.py:363` FAISS cache key/value pair | Fixed | Lock publishes and reads the pair atomically; obsolete builds are not published after index change. |
| `app/domains/retrieval/search.py:19` retriever registry | Safe | Existing registry lock. |
| `app/domains/retrieval/hybrid.py:113` FAISS/BM25/chunk snapshot | Fixed | Per-retriever RLock spans each retrieval while lazy reload or index mutation occurs. |
| `app/domains/retrieval/rerank.py:262`, `domains/retrieval/nli.py:117`, `domains/ingest/late_chunk.py:342` | Safe | Existing lazy model locks protect initialization. |
| `app/clients/llm_factory.py:90`, `:876`, `:1165`, `:1236` provider/model/vector caches | Fixed | Shared RLock covers cache construction, model binding, OrderedDict lookup and eviction. Encoding runs outside the cache lock. |
| `app/domains/ingest/ingest_utils.py:75` semantic embedding model | Fixed | Lock prevents duplicate expensive initialization. |
| `app/domains/documents/repository.py:52` document and owner caches | Fixed | Existing lock protects maps; generation now prevents an in-flight pre-mutation read from repopulating a cache after invalidation. |
| `app/domains/documents/repository.py:70` anonymous user ID | Fixed | RLock serializes find-or-create and cache updates for anonymous-mode requests. |
| `app/domains/vectorstore/dong_bo.py:40` index sync TTL | Safe | Existing lock protects TTL check/update; later reset can only trigger an extra sync. |
| `app/clients/redis_client.py:28` Redis client | Safe for correctness | Redis client supports concurrent commands; races during fail-open reconnect can cause an extra failed cache attempt, caught by callers. Redis is not an authority for private user data. |
| `shared/config.py:240`, `domains/vision/transcribe.py:88`, `services/mindmap/export/capabilities.py:15` lazy immutable values | Safe for correctness | Repeated settings/JSON/availability initialization can duplicate work but publishes complete immutable results. Export callers receive deep copies. |
| `app/main.py:442`, `:706`, `domains/cache/llm_cache.py:100` metrics counters | Approximate | A simultaneous local `+=` may lose an observability increment. These counters do not gate auth, rate limiting, billing, HITL, or job state; no response data is keyed from them. |

SSE capacity: at the default four request threads, two can be held by streams,
leaving two for status, auth, and ordinary GETs. With the minimum supported
two threads, one can be held by SSE and one remains free. The frontend's
`streamSse()` marks non-2xx errors as connection loss and `shouldPollFallback()`
switches to `/query-status` polling.

Database round trips: `pool_pre_ping=True` remains because the remote Supabase
pooler's idle timeout is not established here; removing it could turn a stale
pooled connection into a user-facing 500. Combining sessions on hot endpoints
would change transaction boundaries and needs separate behavioral tests.
