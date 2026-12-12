# PR-4: graph evaluation must isolate transitive stores

Injecting a retriever and generator alone does not make a graph evaluation isolated. The graph also logs to SQLite, caches retrieval and answers, checkpoints every step, updates job/token stores, and creates usage contexts. Keep production defaults as the same objects, and inject no-op or in-memory equivalents in the evaluation adapter. A negative control should remove one override and confirm a sentinel production store is reached.

Retrieval has a transitive store: `HybridRetriever` reads `chunk_text_store`, whose path comes from vectorstore module globals and may create `chunks.sqlite`. A real graph evaluation therefore needs a private copy of the evaluation index, with those paths bound to that copy for the run. This scoped global binding is suitable only for sequential evaluation; concurrent runs need a proper retriever-level dependency seam.

Preflight must finish before the graph adapter is constructed. An eval run with Memory Tree enabled requires a caller-provided isolated callback until tree and chunk-text paths have their own dependency seams. Do not silently fall back to a different method and call the result graph parity.

## Regression caught before review: import-time binding of DI defaults

- **Symptom:** `log_sink=log_node_event` and `retrieval_cache_get=llm_cache.retrieval_get` as parameter defaults froze the function objects at import time. The full suite failed after another test reloaded `llm_cache`.
- **Why it matters beyond tests:** in that state the isolation test's forbidden monkeypatch of `llm_cache.retrieval_get` could never fire, so isolation was not really proven.
- **Fix:** defaults are `None` and resolve to small wrappers that look up the global at call time, which is what the code did before the seam. Test: `test_default_sinks_are_late_bound`.
- **Rule:** a DI seam that must stay byte-identical to production defaults to `None` plus late lookup, never to a function object.
