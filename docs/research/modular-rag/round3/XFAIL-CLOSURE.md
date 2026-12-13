# Round 3 — closure of the two strict xfails (CACHE-RACE-01, EVIDENCE-CONSUMER-01)

| Item | Value |
|---|---|
| Branch | `fix/mr-r3-xfail-closure` (PR into `integ/modular-rag`) |
| Base | `origin/integ/modular-rag` `dc6e739c` (after #317) merged with PR #301 head `1f19aadf` → `3e255587` |
| Commits | `484e3cf5` cache fix, `c04c1842` evidence fix, `c87e2f4f` test contract update, docs commit on top |
| Flags | unchanged: Redis, HITL, `RAG_EVIDENCE_SET`, `RAG_EVIDENCE_GATE` keep their defaults |
| Verdict | both findings closed: the invariant each xfail named is proven by a test that fails with the fix reverted. Remaining risks below are narrower and named. |

The two markers were the only lines of #301's files touched besides one assertion in a
#308 test and one in a PR-R3-02 test (both explained below).

## CACHE-RACE-01

**Test:** `BE/tests/test_codex_races.py::test_invalidation_during_embedding_prevents_late_redis_write`.
It pauses `semantic_store` inside `encode_query_cached`, calls `llm_cache.invalidate_all()`,
releases the store, then requires `semantic_lookup` to miss.

**Root cause** (base `dc6e739c`, `BE/app/domains/cache/llm_cache.py`):

1. `invalidate_all()` only ran a SCAN/DEL over the namespace and skipped epoch keys. It
   never moved the epoch, so it was a purge, not a fence: a store paused across the scan
   wrote back into the live bucket after the scan had passed.
2. `_key_versions()` gives a key without `epoch` / `index_version` the LIVE values, and
   `semantic_store` called it after the embedding. A key without those fields therefore
   adopted whatever epoch was live after the invalidation, so even a bumped epoch could
   not fence it.

The #301 review's probe (`rv-301-probes/test_probe_cache_race.py`) showed both: purge-only
hit with and without an epoch-bearing key; bump-then-purge missed only for an
epoch-bearing key. The xfail reason ("no shared invalidation epoch") was stale: the
shared epoch exists since #308.

**Runtime callers** (grep over `BE/app`, `BE/scripts`, `BE/evaluation`):

| Caller | Order | Key |
|---|---|---|
| `main.invalidate_query_caches` (`main.py:452`), called from document soft delete, bulk soft delete, `delete_source`, `delete_source_v2` (+ failed / rollback) | `bump_epoch()` then L1 clear then `invalidate_all()` | `main._make_query_cache_key` always carries `epoch` and `index_version` |
| `main._query_cache_quiesced` | `begin_invalidation` / `end_invalidation` (no `invalidate_all`) | same |
| `main._set_cached_query` → `semantic_store` | only call site of `semantic_store` | same; `_cache_key_is_current` also refuses a key with `gen` and no `epoch` |

No admin endpoint, job or script calls `invalidate_all()` or `semantic_store()` directly.
**Real impact:** no route-level reproduction; the production order and key shape were
already safe. The defect was in the library contract (any direct caller or future job).

**Fix** (`484e3cf5`):

- `invalidate_all()` calls `bump_epoch()` before the scan (`llm_cache.py:1028`). In
  `invalidate_query_caches` this is a second bump; epochs only need to move.
- `semantic_store` reads `_key_versions()` before the embedding and pins `epoch` /
  `index_version` into the parsed key when it lacks them (`llm_cache.py:855`). The
  existing post-embedding check and post-write undo (#308) now compare against those.
- #316's read confirmation (`accept_candidate`, `retrieval_get` recheck) is untouched.

**Tests:** `BE/tests/test_mr_r3_xfail_closure_cache.py` (10 cases, FakeRedis always, local
Redis db 4 for two cases) plus the de-xfailed QA test.

| Case | Guards | Fails when reverted |
|---|---|---|
| `test_purge_only_fences_an_epoch_bearing_store` | gap 1 | bump removed |
| `test_epochless_store_pins_versions_before_embedding[bump_only, bump_then_purge]` | gap 2 | pin removed |
| `test_epochless_store_pins_index_version` | gap 2 (reindex) | pin removed |
| `test_real_redis_purge_during_embedding_is_never_served[False, True]` | both, real Redis | `False`: either half; `True`: bump |
| QA `test_invalidation_during_embedding_prevents_late_redis_write` | both | either half |
| `test_route_invalidation_with_production_key_is_never_served` | route contract (review P2-3) | passes on base too (regression only) |
| `test_control_*` (3) | a hit is reachable with no invalidation and after one | positive controls |

Negative control run (same 16 tests, `llm_cache.py` swapped): bump removed → 5 failed;
pin removed → 5 failed; base `llm_cache.py` → 8 failed; fixed → 16 passed.

`BE/tests/test_mr_r3_cache_epoch.py::test_invalidate_all_never_resets_an_epoch` asserted
token equality across `invalidate_all()`. Its purpose is ABA protection (never back to
an earlier token). It now asserts the same nonce, `g` advanced by exactly one, and a token
different from every earlier one; it still fails if the state hash is reset.

**Remaining window (not linearizable):**

- The fence holds for stores and lookups that read their versions before the bump
  reaches Redis. A store that passed its post-embedding check before the bump writes into
  the OLD bucket; the post-write recheck deletes the entry and alias, and even if that
  undo fails no key built after the bump computes that bucket. The orphaned entry (and its
  id in the ids set) stays until TTL: storage, not correctness.
- A lookup that passed `accept_candidate` just before the bump returns an answer that was
  current at its check. #316 is a check-then-return at the API boundary, not an atomic
  compare-and-read; nothing here makes invalidation and lookup linearizable.
- If the Redis bump fails, this process marks Redis unavailable (no cache reads or writes
  from it) and replays the bump on its next `read_epoch`; other workers keep the old epoch
  until then, so with several workers and a transient Redis error the fence is
  best-effort for them (same property as #308's `bump_epoch`).
- `retrieval_put(..., version=_LIVE)` (default) still validates against the version live
  at put time. Its only caller (`query_graph` RetrieveFAISS) always passes the version read
  before retrieval; a new caller using the default would reopen this class of race for the
  retrieval cache.

## EVIDENCE-CONSUMER-01

**Test:** `BE/tests/test_codex_security_hitl.py::test_failed_scope_projection_cannot_reach_generator`.
`RAG_EVIDENCE_SET=1`, protected scope `["a"]`, a stub retriever that ignores scope and
returns a `private` chunk; the summarizer must not be called.

**Root cause:** the scope was enforced on the request (`check_sources_node` →
`query_scope.check_state_scope`) and inside the real retrievers, but nothing checked the
retriever's OUTPUT before ContextBuilder / GenerateAnswer. With `RAG_EVIDENCE_SET=1` the
projection (`rag_adapters.project_evidence`) detected the violation, logged
`evidence_scope_violation` and returned `evidence_set=None`, but the legacy lists still
fed generation and Finalize cached the answer.

**Gate ON/OFF and legacy path** (the #301 review probe, generator calls / cache writes;
base `f0a9044c` ≈ this base for these paths):

| Tree | GATE=0 SET=0 | GATE=0 SET=1 | GATE=1 SET=0 | GATE=1 SET=1 |
|---|---|---|---|---|
| base (no gate code) | 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| #318 head `610bdc7f` | 1 / 1 | 1 / 1 | 0 / 0 | 0 / 0 |
| this branch | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |

So the legacy path with `RAG_EVIDENCE_SET` unset leaked too; the fix covers it.

**Fix** (`c04c1842`, small and local to ease the #311 merge):

- `query_scope.evidence_scope_violations(state, stems, auth_required=...)`: counts stems
  outside `AuthorizedScope` whenever `check_state_scope` enforces a scope (auth on, or a
  non-public cache scope). A stem passes if `AuthorizedScope.allows` accepts it or it is
  the production retriever's timestamp alias of an allowed stem
  (`hybrid._chunk_visible_for_sources` rule), so a scope-respecting retriever is never
  flagged. Empty / non-string stems and an unparsable scope count as outside.
- RetrieveFAISS: an out-of-scope retrieval is never written to the retrieval cache; after
  retrieval (live or retrieval-cache hit) any violation returns the same INVALID_SCOPE
  payload as CheckSources (403, `answer=None`, `cache_write_allowed=False`, retrieved lists
  cleared, `runtime_path="invalid_scope"`). `_route_pre_retrieval` sends it to Finalize
  (no review: there is no answer), which writes nothing. Log: fixed reason
  `scope_evidence_outside` and a count; the code is added to the #317 `log_privacy`
  allowlist. No stem or text is logged.
- Memory Tree (production two-phase path): a candidate whose nodes or evidence chunks
  include an out-of-scope stem is dropped before `answer_from_memory`, and the
  scope-checked hybrid path runs.
- One-shot legacy Memory Tree adapter (`query_with_memory_tree`, used only when the two
  phase functions are not wired; `main.py:2061` and `wiring.py` wire them): the answer is
  discarded when its evidence is out of scope.

**Why fail closed for hybrid and fall back for Memory Tree.** Hybrid follows the existing
scope handling: CheckSources answers INVALID_SCOPE/403 for any scope failure, the evidence
projection voids the whole set on one violation, and the #311 gate maps out-of-scope
evidence to INVALID_SCOPE. A retriever that broke its contract once is not trusted for the
rest of its ranking, so its in-scope chunks are not salvaged. Memory Tree already drops
out-of-scope nodes/evidence and returns "no candidate" (`tree.find_memory_candidates`), and
the graph's documented reaction to no candidate is the hybrid path; the hybrid path is
itself checked, so nothing out of scope reaches a generator either way.

**Tests:** `BE/tests/test_mr_r3_xfail_closure_evidence.py` (22 cases) plus the de-xfailed
QA test. Guards: the 4-way GATE×SET matrix, mixed in/out chunks, no retrieval-cache write,
poisoned retrieval-cache hit, explicit-pick scope with another owned stem, HITL on (no
review pause), Memory Tree candidate and node-summary cases, one-shot memory answer, and
the log metadata. With `query_graph.py` and `log_privacy.py` from base `3e255587` all 14
guards plus the QA test fail (15 failed) and the 9 controls pass. Positive controls: in-scope retrieval generates and caches
(SET 0/1), timestamp aliases (including a double suffix only the retriever's base alias
accepts), an in-scope Memory Tree candidate uses the memory generator, and a property test
that every stem `hybrid._chunk_visible_for_sources` shows for selected ⊆ scope passes.
Removing the alias branch fails 3 controls; removing the cache-put guard fails 1 guard.

`BE/tests/test_mr_pr3_adapters.py::test_out_of_scope_is_non_fatal_and_redacted` pinned the
old graph behaviour (out-of-scope chunk still in `retrieved_chunks`). `c87e2f4f` keeps the
projection's own contract (non-fatal, redacted) as a unit check and asserts the new graph
contract. This is the "behaviour replaced by a reviewed contract" part and needs review.

**Interaction with #311 / #318.** Trial merge of this branch with `final/mr-r3-evidence-gate`
`5477f4ab`: no conflict (the only overlap, a module-level helper, was moved into
`query_scope.py`). On the trial tree, the closure, QA, gate, gate-delivery, gate-detection
and evidence-consumer tests: 469 passed, 7 xfailed (the 7 are #318's own documented
citation-detection limits). With the gate on, the retrieval check fires before the gate
preflight; both return INVALID_SCOPE.

**Remaining risk / not covered:**

- Auth off with a public scope is not enforced: the corpus is public and
  `check_state_scope` keeps the pre-Round-3 meaning of a selection there. A scope-ignoring
  retriever under auth off can still mix other public documents into an answer cached
  under the picked sources (correctness, not confidentiality).
  `test_auth_off_public_corpus_is_not_enforced` pins this boundary.
- The one-shot Memory Tree adapter still calls its generator before the check (no
  production caller).
- The check is on source stems. A chunk whose `video_stem` is right but whose text belongs
  to another document (index corruption) is not detected here.
- Answer-cache entries written before this fix by a scope-ignoring retriever are not
  purged by it (none expected in production: the real retrievers filter by scope, and
  Redis is off).

## Test runs

All with `/home/claude/venvs/env4.sh` (PostgreSQL db `studymap4_test` migrated to head,
Redis db 4), in `BE/`, `python -m pytest -q --timeout=60 --timeout-method=thread -p no:cacheprovider`.

| Tree | Scope | Result |
|---|---|---|
| base `3e255587` | QA races + security + cache epoch | 65 passed, 1 skipped, 2 xfailed |
| `c04c1842` | full backend | 1 failed (`test_out_of_scope_is_non_fatal_and_redacted`, old contract), 4136 passed, 103 skipped |
| `c87e2f4f` (code identical to the docs commit) | full backend | **4137 passed, 103 skipped, 0 failed, 0 xfailed, 0 XPASS**, exit 0, 240 s |

Not run here: least-privilege PostgreSQL, frontend, Playwright (no code there changed);
no benchmark or retrieval-quality measurement (none is claimed).

## Independent review (Claude, fresh context) at `03c3f7de`

Verdict APPROVE, no P0/P1. Full backend on `03c3f7de`: 4137 passed, 103 skipped, 0 xfailed. Each fix reverted makes its tests fail (4, 5 and 16 failures). Trial merge with the #311 branch is clean. Open P2 items found by that review, not fixed here:

- P2-1: a transient Redis error on the new bump inside `invalidate_all()` also skips the key purge for direct callers (`invalidate_query_caches` already behaved this way).
- P2-2: with the #311 gate on, an out-of-scope Memory Tree candidate falls back to hybrid instead of returning #311's 403 INVALID_SCOPE; nothing leaks, only a warning log line records it.
- P2-3: a poisoned retrieval-cache entry returns 403 on every identical query until its TTL ends.
- P2-5: answer-cache entries and HITL checkpoints written before this fix are not re-checked against the picked sources.
