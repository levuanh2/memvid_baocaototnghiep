# Round 3 — closing the two strict xfails of the independent QA suite (2026-12-13)

Base: integ `dc6e739c` + PR #301 head `1f19aadf` (merge `3e255587`), branch
`fix/mr-r3-xfail-closure`. Details: `docs/research/modular-rag/round3/XFAIL-CLOSURE.md`.
No production flag changed (Redis, HITL, RAG_EVIDENCE_SET, RAG_EVIDENCE_GATE as before).

## CACHE-RACE-01 — a store paused across `invalidate_all()` resurrected the old answer

- **Symptom:** `semantic_store` paused in the embedding call, `invalidate_all()` ran, the
  store resumed and a later lookup hit the pre-invalidation answer.
- **Root cause:** (1) `invalidate_all()` (`llm_cache.py`) only deleted keys and never moved
  the epoch: a purge, not a fence. (2) `_key_versions` gives a key without `epoch` /
  `index_version` the live values, and `semantic_store` read them AFTER the embedding, so
  even a bumped epoch was invisible to such a key.
- **Real impact:** no route-level reproduction. The only production caller of
  `invalidate_all()` is `main.invalidate_query_caches`, which bumps first, and every
  production key (`main._make_query_cache_key`) carries `epoch` and `index_version`.
  The gaps were in the library contract (direct callers, tests, future jobs).
- **Fix:** `invalidate_all()` bumps the corpus epoch before the key scan;
  `semantic_store` pins `epoch` / `index_version` before embedding when the key lacks them.
- **Prevention:** an invalidation API moves the version before it deletes; a write reads
  its versions before any slow step, never after.
- **Regression tests:** `tests/test_codex_races.py::test_invalidation_during_embedding_prevents_late_redis_write`
  (xfail removed), `tests/test_mr_r3_xfail_closure_cache.py`.

## EVIDENCE-CONSUMER-01 — out-of-scope chunks reached the generator with the gate off

- **Symptom:** with a retriever that ignores its scope, the private chunk reached
  `summarize_results` and the answer was cached, with RAG_EVIDENCE_SET on or off;
  RAG_EVIDENCE_SET=1 only logged `evidence_scope_violation` and set `evidence_set=None`.
- **Root cause:** the scope was enforced only on the request (CheckSources) and in the
  retriever itself; nothing checked the retriever's OUTPUT before ContextBuilder.
- **Fix:** `query_scope.evidence_scope_violations` checks every retrieved stem against
  AuthorizedScope whenever the route enforces a scope. RetrieveFAISS fails closed with the
  CheckSources INVALID_SCOPE payload (403, no generation, no answer or retrieval cache
  write); an out-of-scope Memory Tree candidate is dropped before its generator and the
  checked hybrid path runs.
- **Not enforced:** auth off with a public scope (public corpus). The one-shot legacy
  Memory Tree adapter (no production caller) generates before the check; its answer is
  discarded, not published or cached.
- **Regression tests:** `tests/test_codex_security_hitl.py::test_failed_scope_projection_cannot_reach_generator`
  (xfail removed), `tests/test_mr_r3_xfail_closure_evidence.py`.
