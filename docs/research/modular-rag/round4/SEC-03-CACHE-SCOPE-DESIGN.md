# SEC-03 Typed cache scope: design and isolated fixture

Status: **PROPOSED, design only, with an isolated synthetic fixture.** Owner of this proposal: Claude Duet (TASK-QUEUE SEC-03, Master SPEC #320). It follows the SEC-04 identity design in Draft #325. Dot Business reviewed SEC-04 §2g at `679515b5` and asked for SEC-03 to proceed as a separate lane: a cache-scope design plus an isolated fixture, with typed principals and no anonymous enablement. This PR changes no runtime code, no flag, no deployment, no cache entry and no production data. Anonymous delivery stays off. Production is NO-GO.

Code references are to `integ/modular-rag` at `3d8e1b7ea7d2422350ac218ca1142865387badd6`.

## 1. What the code does today

The answer cache, the retrieval cache, single-flight, the per-scope epoch and the conversation hash all key on a **string** scope:

| Place | What it uses |
|---|---|
| `app/main.py` L5149 (`/query`) | `req_user_id or "\x00__no_user__"` under enforcement, else `"public"` |
| `app/main.py` `_cache_scope_for` L476–481 | same rule |
| `app/main.py` `_make_query_cache_key` L389, L397; `_cache_key_is_current` L445 | `str(cache_scope or "public")` |
| `llm_cache._scope_tag` L271–272 | `sha256(str(cache_scope or "public"))[:16]` (epoch field) |
| `llm_cache.read_epoch` / `bump_epoch` L309, L352 | `str(cache_scope or "public")` |
| `llm_cache._bucket_id` L446–470 (answer cache, single-flight, conversation hash) | `str(cache_scope or "public")` as the first hashed part |
| `llm_cache._retrieval_key` L933–947 | `str(cache_scope or "public")` as the first hashed part |
| `query_graph.py` L413, L456, L575, L883 | `state.get("cache_scope") or "public"` |
| `query_scope.check_state_scope` L103, `evidence_scope_violations` L151 | `"public"` means "nothing to enforce" when auth is off |
| `app/main.py` L2519, L5301 | `source_context_hash(...)` with no scope, so the default `"public"` |

The rows that are owned are protected elsewhere: `AuthorizedScope.from_authorized` (`shared/interfaces/rag.py` L66–68) rejects the user id `"public"`. The route also builds that scope before any cache key is made. Conversation turns are filtered by user and session owner. **Nothing here claims that any deployment served data across scopes.** The open points are design gaps:

- **G1. Separation is by value, not by type.** A missing scope (`None`, `""`) and the literal `"public"` hash the same everywhere (`_scope_tag(None) == _scope_tag("") == _scope_tag("public")`). The cache layer accepts any string, so it depends on every caller having built `AuthorizedScope` first.
- **G2. One literal means two things.** Today `"public"` is the flag-off shared scope, a single-tenant dev mode with no ownership. SEC-04's trusted public registry is a different scope: only documents that are public now, at a known revision. An anonymous public path that reused `"public"` would share buckets, epochs and single-flight leaders with whatever flag-off mode wrote, including entries computed over documents that are private under enforcement.
- **G3. No versioned transition.** Switching modes leaves old entries reachable whenever the rest of the key matches. A typed tag alone is not enough: the string scheme accepts any string, and a user id can spell a typed tag byte for byte (`"v2\x1fpublic\x1f1:7"`). The fixture shows this.
- **G4. Evidence identity is not on the entry.** A cached public answer does not record which documents it came from, or at which visibility revision. Epoch bumps invalidate whole scopes, and SEC-04 needs per-document withdrawal to hold even for a hit.
- **G5. Job owners compare raw ids.** `_query_job_owner_ok` (L1815–1833) returns `j.get("user_id") == user_id`. Two anonymous callers both have `None`, so they would be the same owner. This is today's flag-off behaviour, and it is CL-ASC-005 for any anonymous path.
- **G6. Unscoped conversation hash.** `source_context_hash` is called without a scope at L2519 and L5301. That is safe today because turns are owner-filtered, but it is inconsistent: a scope-free hash would be shared by every anonymous session.

## 2. Design

1. **A typed scope with three closed kinds.**
   - `legacy_open`: flag off, single tenant.
   - `public(registry_revision)`: SEC-04's trusted public registry, carrying its authoritative revision.
   - `account(user_id)`: one verified user.

   There is no default and no fallback. A missing, empty or unknown scope builds no key, so nothing is read, written or coalesced. Every `or "public"` above becomes an error path that fails closed.
2. **An injective tag.** `v2 \x1f kind \x1f <byte length>:<value>`. The kind is part of the tag and the value is length-prefixed, so no account id can encode to another kind's tag, whatever it contains.
3. **Versioned transition by storage namespace.** Typed keys live under their own key namespace (for example `…:sc2:` and `…:ret2:` next to today's `…:sc:` and `…:ret:`), not only a new hash input. Old entries are never migrated or rewritten. They stop being reachable and expire by their TTL. The epoch state gets its own field names under the new namespace.
4. **The public scope moves with the registry.** The public tag carries the registry's authoritative revision (SEC-04 §2b). Every publish or withdrawal moves it, so the live public scope never finds an entry made before the change.
5. **Evidence identity on public entries.** A public entry stores `(doc_id, visibility_revision)` for each document its answer used. It is stored only if all are public at write time, and served only if all are still public at those exact revisions. Under SEC-04, a hit is a delivery, so it still needs a lease per unit at hit time (CL-ASC-004).
6. **Single-flight uses the typed bucket.** Leaders and followers coalesce only under the same typed key. A follower never takes a result across kinds, accounts or registry revisions.
7. **Typed job owners.** An account principal owns by verified user id. A public principal has no identity, so two of them are never the same owner, and a public job is reached only through a capability minted at creation (stored as an HMAC). HITL and resume stay off for anonymous callers until CL-ASC-005 is designed.
8. **Conversation scope.** Conversation hashes take the typed scope too. A public principal keeps no conversation state.

## 3. Isolated fixture (synthetic, no app wiring)

`BE/tests/_sec03_scope.py` is a test-only model of the design: `CacheScope`, `scope_tag`, `bucket_id` with the namespace, a shape of today's `legacy_bucket_id`, a fake registry, a typed cache, single-flight and typed job owners. It is not imported by the app.

`BE/tests/test_sec03_cache_scope.py` has two parts.

**Characterization of `3d8e1b7e`** (imports `llm_cache`, so it runs in CI; it skips locally where numpy is missing and fails collection on Actions if numpy is missing):
- a missing scope and `"public"` give the same `_scope_tag`;
- the flag-off scope and an anonymous scope that reused `"public"` give the same `_bucket_id`;
- the cache layer accepts the raw id `"public"`, while `AuthorizedScope` rejects it.

**Typed contracts** (25 cases, plain Python):
- tags are injective over adversarial ids: `"public"` and its case and space variants, the route's no-user sentinel, separators, an id that spells a typed tag, digit ids, and combining characters;
- kinds never share a tag, even when values match (`account("7")` vs `public(7)`);
- a missing or untyped scope raises and builds no key, and malformed scopes are rejected;
- a string scope can spell a typed tag byte for byte, which is why a namespace is needed;
- no typed bucket equals any string-scheme bucket for any value, including forged tags;
- the public bucket moves with the registry revision;
- single-flight never coalesces across scopes;
- a public hit needs the same evidence identity: withdrawal, and re-publishing after it, both turn the old entry into a miss, even for a caller holding the old revision;
- non-public evidence is never stored publicly;
- account and legacy entries are never served to the public scope or to another account;
- job owners are typed: anonymous principals never share ownership, and a public job needs its capability.

**Negative controls** (one change to the prototype, run, restore):

| Mutation | Cases that fail |
|---|---|
| kind dropped from the tag | 4 |
| missing scope defaults to `legacy_open` | 6 |
| no storage namespace | 1 (transition) |
| no evidence check on hit | 1 |
| anonymous principals share ownership | 1 |
| public scope without a revision | 3 |

## 4. Not claimed, and next steps

- No production exposure is claimed. No real data or real cache is used, and no fixture collision is used as evidence of one.
- No runtime change and no cache migration. Moving the app to typed scopes is a later, separate PR for Dot Business to plan. It touches `llm_cache`, `main.py` and `query_graph.py` together, and it needs the SEC-04 registry revision to exist first.
- The characterization cases are expected to change when that PR lands. They pin today's behaviour, not the target.
- Still open from SEC-04: a lease at hit time, gthread termination, multi-host fencing, and the deployment's connection budget.
