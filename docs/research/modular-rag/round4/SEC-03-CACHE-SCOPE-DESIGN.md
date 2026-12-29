# SEC-03 Typed cache scope: design and isolated fixture

Status: **PROPOSED, design only, with an isolated synthetic fixture.** Owner of this proposal: Claude Duet (TASK-QUEUE SEC-03, Master SPEC #320). It follows the SEC-04 identity design in Draft #325. Revised after review at `2ea47a5d` (Personal Dot SEC-PD-010): isolated revision and evidence tests, re-run negative controls. Earlier revision after review at `5af43a19` (Dot Business SEC-BIZ-335-01): current authoritative revision as a read and write invariant. Earlier revision after review at `fcdac246` (Personal Dot SEC-PD-009, Dot Business 7703268451): immutable generation evidence snapshot, explicit legacy profile, unverified evidence, bucket is not authorization. Dot Business reviewed SEC-04 §2g at `679515b5` and asked for SEC-03 to proceed as a separate lane: a cache-scope design plus an isolated fixture, with typed principals and no anonymous enablement. This PR changes no runtime code, no flag, no deployment, no cache entry and no production data. Anonymous delivery stays off. Production is NO-GO.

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
   - `legacy_open`: an isolated single-tenant compatibility profile. It is selected only by an explicit deployment profile (`single_tenant_legacy`), never by auth being off. Auth off selects nothing: with no explicit profile there is no scope and nothing is cached. A public (anonymous) request never gets `legacy_open`, under any profile (OD-R4-03); it gets `public(registry_revision)` under the enforced profile or is refused. No other kind can reach the legacy bucket.
   - `public(registry_revision)`: SEC-04's trusted public registry, carrying its authoritative revision.
   - `account(user_id)`: one verified user.

   There is no default and no fallback. A missing, empty or unknown scope builds no key, so nothing is read, written or coalesced. Every `or "public"` above becomes an error path that fails closed.
2. **An injective tag.** `v2 \x1f kind \x1f <byte length>:<value>`. The kind is part of the tag and the value is length-prefixed, so no account id can encode to another kind's tag, whatever it contains.
3. **Versioned transition by storage namespace.** Typed keys live under their own key namespace (for example `…:sc2:` and `…:ret2:` next to today's `…:sc:` and `…:ret:`), not only a new hash input. Old entries are never migrated or rewritten. They stop being reachable and expire by their TTL. The epoch state gets its own field names under the new namespace.
4. **The public scope moves with the registry.** The public tag carries the registry's authoritative revision (SEC-04 §2b). Every publish or withdrawal moves it, so the live public scope never finds an entry made before the change.

   **Current-revision invariant (read and write).** On every public `put` and every public `get`, the server reads the registry's authoritative revision at that moment, and the operation goes ahead only if the scope's revision equals it. An outdated revision, a revision ahead of the registry, or a registry the server cannot read admits nothing and reuses nothing, even when every document identity in the entry still matches. There is no last-known-revision fallback. The request's scope is never the source of truth for the current revision; the server is. Account and legacy entries do not depend on this revision.
5. **An immutable generation evidence snapshot.** When retrieval reads evidence, the server captures an `EvidenceSnapshot`: `(doc_id, visibility_revision, content_hash)` for every document read, the registry revision it was read under, and whether the capture is complete. It is built by the server only, never from request input, and never changed afterwards. On publication to the cache the snapshot is **compared, not replaced**: a public entry is stored only if the target scope is current (item 4), the snapshot was taken under that same registry revision, and every document is still public at exactly the captured revision and content. Current revisions are never sampled to relabel an answer. So an answer generated before a withdrawal, a re-publication, a content change or any other registry revision change cannot be stored as if it came from the new revision. It is served only if the scope is still current and the same comparison still holds at hit time.

   A missing, empty or incomplete snapshot is **unverified**. It is not proof of an evidence-free answer, and it is never stored or served under the public scope.
9. **A bucket partitions reuse; it does not authorize.** The bucket, the tag and single-flight only decide which entries can be reused together. Every hit, in every kind, still runs the caller's own document authorization over the entry's snapshot, and a hit with no authorization decision is a miss. A public hit also needs the snapshot comparison above.
10. **Cache or follower eligibility does not replace the SEC-04 delivery lease.** An entry that passes items 5 and 9, and a single-flight follower that receives a leader's result, are only eligible. Sending any of it to a client is a delivery under SEC-04 and needs a lease per unit at that time (CL-ASC-004, Q5). This PR implements no lease at hit time.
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

**Typed contracts** (45 cases, plain Python):
- tags are injective over adversarial ids: `"public"` and its case and space variants, the route's no-user sentinel, separators, an id that spells a typed tag, digit ids, and combining characters;
- kinds never share a tag, even when values match (`account("7")` vs `public(7)`);
- a missing or untyped scope raises and builds no key, and malformed scopes are rejected;
- a string scope can spell a typed tag byte for byte, which is why a namespace is needed;
- no typed bucket equals any string-scheme bucket for any value, including forged tags;
- the public bucket moves with the registry revision;
- single-flight never coalesces across scopes;
- a public hit needs the same evidence identity: withdrawal, and re-publishing after it, both turn the old entry into a miss, even for a caller holding the old revision;
- an unchanged snapshot is admitted and stored exactly as captured, not re-sampled;
- an answer generated before a registry change is refused under the new revision, for three changes: withdraw then re-publish, a content change, and an unrelated publication that only moves the registry revision;
- a current public read and write are admitted;
- an outdated revision reuses nothing and admits nothing, even with unchanged document identities, and a fresh answer under the current revision is admitted again;
- the current-revision predicate alone, with the registry held fixed: true for the current revision, false one below and one above;
- with a trusted test double that holds the documents and the snapshot fixed and moves only the authoritative revision, a revision ahead of or behind the registry alone refuses both put and hit reuse on a non-empty bucket, after a positive control at the same scope;
- with the authoritative revision held fixed, an evidence change alone refuses a hit, so the evidence comparison is not redundant with the revision check;
- an unavailable registry admits and reuses no public entry, with no last-known fallback, while account entries still work;
- a missing, incomplete or empty snapshot is unverified and never stored publicly, and a snapshot cannot be built outside the server;
- a bucket hit does not authorize: a caller who lost access to the evidence misses, and a hit with no authorization decision misses in every kind;
- auth off never selects `legacy_open` for a public request, under any profile, and `legacy_open` comes only from the explicit single-tenant profile and is reachable from no other kind;
- non-public evidence is never stored publicly;
- account and legacy entries are never served to the public scope or to another account;
- job owners are typed: anonymous principals never share ownership, and a public job needs its capability.

**Negative controls** (one change to the prototype, run, restore). All rows were re-run at this head with bytecode caching off (`PYTHONDONTWRITEBYTECODE=1`, `python -B`, `__pycache__` removed between runs). Earlier runs reused stale bytecode when a mutation had the same size and modification second as the restored file, so the earlier `>=` row was wrong; this table replaces it.

| Mutation | Cases that fail |
|---|---|
| kind dropped from the tag | 4 |
| no length prefix in the tag | 1 |
| missing scope defaults to `legacy_open` | 6 |
| no storage namespace | 1 |
| anonymous principals share ownership | 1 |
| public scope without a revision | 3 |
| put re-samples current revisions instead of keeping the snapshot | 1 |
| put skips the snapshot-revision match | 1 |
| missing snapshot treated as an evidence-free answer | 2 |
| incomplete snapshot accepted | 1 |
| bucket hit treated as authorization | 1 |
| no profile (auth off) falls back to `legacy_open` | 2 |
| public request under the legacy profile gets `legacy_open` | 1 |
| snapshot can be built from outside the server | 1 |
| no current-revision check on public `get` | 4 |
| no current-revision check on public `put` | 4 |
| unavailable registry falls back to the last known revision | 1 |
| current check accepts any revision at or above the registry's (`>=`) | 2: `test_current_public_predicate_with_registry_fixed[1-False]`, `test_noncurrent_revision_alone_refuses_put_and_hit[1]` |
| current check accepts any revision at or below the registry's (`<=`) | 4 |
| no evidence comparison on a public hit | 1: `test_evidence_change_alone_refuses_a_hit_at_the_current_revision` |

## 4. Not claimed, and next steps

- No production exposure is claimed. No real data or real cache is used, and no fixture collision is used as evidence of one.
- No runtime change and no cache migration. Moving the app to typed scopes is a later, separate PR for Dot Business to plan. It touches `llm_cache`, `main.py` and `query_graph.py` together, and it needs the SEC-04 registry revision to exist first.
- The characterization cases are expected to change when that PR lands. They pin today's behaviour, not the target.
- The snapshot, its comparison and the profile selection are fixture contracts. Where the app takes the snapshot (retrieval) and how it carries it to the cache write is part of the later runtime PR.
- Still open from SEC-04: a lease at hit time, gthread termination, multi-host fencing, and the deployment's connection budget.
