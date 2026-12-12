# PR-4: graph evaluation must isolate transitive stores

Injecting a retriever and generator alone does not make a graph evaluation isolated. The graph also logs to SQLite, caches retrieval and answers, checkpoints every step, updates job/token stores, and creates usage contexts. Keep production defaults as the same objects, and inject no-op or in-memory equivalents in the evaluation adapter. A negative control should remove one override and confirm a sentinel production store is reached.

Retrieval has a transitive store: `HybridRetriever` reads `chunk_text_store`, whose path comes from vectorstore module globals and may create `chunks.sqlite`. A real graph evaluation therefore needs a private copy of the evaluation index, with those paths bound to that copy for the run. This scoped global binding is suitable only for sequential evaluation; concurrent runs need a proper retriever-level dependency seam.

Preflight must finish before the graph adapter is constructed. An eval run with Memory Tree enabled requires a caller-provided isolated callback until tree and chunk-text paths have their own dependency seams. Do not silently fall back to a different method and call the result graph parity.
