# Round 3 PR-R3-02 — the query graph never received an AuthorizedScope (2026-12-12)

- **Symptom:** `RAG_EVIDENCE_SET=1` projected evidence only when `state["authorized_scope"]`
  existed, and only the evaluation adapter set it. `/query` never did, so the projection was
  dead code in production and nothing in the graph checked that `selected_sources` stayed
  inside what the route had verified.
- **Root cause:** Round 2 PR-2 froze the contract and PR-3 the adapters, but route wiring was
  deferred (ROUND3-READINESS "Route wiring of AuthorizedScope").
- **Fix:**
  - `app/domains/auth/query_scope.build_query_scope` is the single construction point. `/query`
    calls it right after `_resolve_owned_query_sources` (auth, ownership, requested-vs-owned)
    and puts `scope.to_dict()` in the initial state. A client `authorized_scope` field is ignored.
  - `check_sources_node` calls `check_state_scope` before cache, Memory Tree or FAISS. It fails
    closed (403, `scope_status: INVALID_SCOPE`, no cache write) when: auth is on (env flag or a
    non-public `cache_scope`) and the scope is missing or public; the scope's user differs from
    `cache_scope`; a selected source is outside the scope; a protected scope arrives with an
    empty filter (empty = whole corpus to every retriever); the sentinel arrives with a
    non-empty scope.
  - Empty scope (user owns nothing) and explicit all_sources are different shapes:
    `stems=(), all_sources=False` allows nothing; protected `all_sources=True` allows the listed
    owned stems only; public all_sources (auth off) is the corpus, as before.
  - `/query-resume` re-reads the checkpoint scope and refuses (409 `scope_revoked`, job stays
    interrupted) if the scope is another user's, or any scoped or evidence stem is no longer
    owned. A pre-Round-3 checkpoint without a scope resumes only while its evidence is owned.
  - The evaluation adapter builds its scope through the same factory.
- **Regression:** `tests/test_mr_r3_authorized_scope.py` (factory, graph fail-closed cases,
  two users and several sources per user through the route, forged client scope, resume
  policy). `tests/test_mr_pr3_adapters.py` fixtures now pass a route-shaped state.
- **Prevention:** a module that needs the scope reads `state["authorized_scope"]`; it never
  rebuilds one from `selected_sources`.
- **Review fixes (independent review, 2026-12-12):** auth off keeps the pre-Round-3
  behaviour for odd `sources` entries (no 403; the public scope is not enforced); a
  "nothing picked" scope re-checks only evidence on resume, so deleting an unrelated own
  source no longer blocks review; an empty scope answers "not found" in CheckSources
  without calling any retriever. Known limits kept: the single-flight cache serve in
  `main.py` runs before the graph check and is safe only because its key carries the
  same user scope as the graph's; a revoked resume leaves the job interrupted (reject
  also refused, since a rejected payload still lists sources).
- **Delta review fix:** a "nothing picked" Memory Tree pause keeps the full owned-stem
  check on resume, because node summaries in its prompt are not in the evidence lists.
