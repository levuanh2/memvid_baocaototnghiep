# SEC-04 · Auth-off document authorization (design proposal)

Status: **PROPOSED, design only, revised for Personal Dot SEC-PD-004 and SEC-PD-005, then redesigned in 2c for owner decision Q5 (no grace window); the 2c redesign waits for Dot Business review; implementation gated by 5a.** Owner of this proposal: Claude Duet (TASK-QUEUE SEC-04, #320 at `2b968e6c`). Implementation waits for design review by Dot Business and Personal Dot. Nothing here changes a flag, a deployment or production data.

AS-IS: `integ/modular-rag@9918580a12f42c095ad89358e33b65ac34862681`.
Owner decision: OD-R4-03 / D3, recorded by the owner on [#320](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#issuecomment-7678461342).

## 1. Problem, from the code

With `AUTH_PROTECT_APP_APIS` off (the default in `BE/.env.example` L414), the app runs in an "open mode" in which authentication being off also switches authorization off:

| Path at `9918580a` | Open-mode behavior |
|---|---|
| `main._resolve_owned_query_sources` L1731-L1757 | Client source list passes through unchecked; nothing picked → every registry stem (`owned_stems` returns all rows when protection is off). |
| `main._load_source_registry` L1377-L1389 | A database error returns `{}`; in open mode that becomes `[]`, which every retriever reads as "whole corpus". This is fail-open. |
| `query_scope.build_query_scope` L75-L81 | Public scope with `all_sources = not picked`; client stems are not ownership-checked. |
| `AuthorizedScope.allows` (`shared/interfaces/rag.py` L86-L94) | Public `all_sources` allows any stem: the scope is the corpus. |
| `query_scope.check_state_scope` L105-L119 | No scope → `(None, None)`; public scope → accepted with no source check. |
| `query_scope.evidence_scope_violations` L138-L153 | Always 0 when not enforced, so the Evidence Safety Gate never sees out-of-scope evidence. |
| `main._ensure_owned_sources` L1760-L1774 | Summary and mind-map source gate is a no-op. |
| `documents.repository.ensure_anonymous_user` L88-L110 | Every open-mode upload is owned by one system "Anonymous" user, so all anonymous uploads share one owner. |

`main.py` alone has 99 `_auth_protect_enabled()` call sites, so open mode is a whole-app mode, not a retrieval switch. D3 needs authorization that does not depend on that mode.

## 2. Target contract

1. **Authentication and authorization are separate.** "Auth off" only means the caller has no identity. It never grants access.
2. **Anonymous principal.** A request without an authenticated user is the anonymous principal. Its grant is the set of documents the server marks explicitly public, nothing else.
3. **Explicit public registry.** Public visibility is a server-owned property of a document (`documents.visibility = 'public'`, set only by an authorized operator path, never by a client field on upload or query). Default for every row, existing and new, is private.
4. **Enumerated public scope.** The anonymous scope lists the public stems: `AuthorizedScope(user_id=None, source_stems=<public stems>, all_sources=<nothing picked>, auth_protected=False, cache_scope="public")`, and `allows()` checks membership for every scope. No scope shape means "whole corpus".
5. **Fail closed on unknown.** Registry unreadable, visibility unknown, scope missing or unparseable, picked stem not public → empty scope or a typed `INVALID_SCOPE`/403, never a widened search. An empty filter never reaches a retriever.
6. **Same enforcement for both principals.** `check_state_scope`, `evidence_scope_violations`, the Evidence Safety Gate and resume re-check run for the anonymous scope exactly as for a user scope. Enforcement must not depend on `RAG_EVIDENCE_GATE`, provenance, router or verifier flags.
7. **Segregated stores, not only cache keys.** Every store an anonymous answer can draw evidence from has a public-only identity separate from the private one: document catalog, chunk index, keyword index, Memory Tree, summaries, mind maps and every cache. A typed cache key alone is not separation. Section 2a lists the producers and consumers, and section 2b how results bind to one visibility revision.
8. **Evaluation isolation.** Local evaluation uses its own corpus whose rows are explicitly public in that isolated store, with a scope recorded in the run manifest. No evaluation run reads the application corpus through open mode.
9. **Private behavior unchanged.** Authenticated, protected paths keep today's semantics byte for byte.

## 2a. Public store, index and catalog identity

Today one store serves every principal. The chunk index is a single `INDEX_DIR/index.faiss` + `index.json` (`app/main.py` L186-L191), Memory Tree is a single `MEMORY_DIR/memory_index.faiss` / `memory_trees.json` (L7270-L7272), and the cache version is one global `index_version()` built from file stat (`domains/cache/llm_cache.py` L178-L210). A filter on that shared index is a scope check, not separation, so OD-R4-03 ("store/index/cache public tách private") needs its own identities.

**Anonymous evidence producers** (found by reading at `9918580a`; S6a starts with a test that inventories them, so this list can grow):

| Producer | Code at `9918580a` | Public-only identity |
|---|---|---|
| Query graph retrieval (dense + keyword) | `/query` L5075, `query_graph` | public chunk index + keyword index built only from public rows |
| Memory Tree path (`use_memory_tree` defaults to true, L5088) | `MEMORY_DIR` files above | **off for the anonymous principal** until a public-only Memory Tree exists; the production tree is not rebuilt or relabelled (owner constraint) |
| Single-flight follower and answer cache (legacy fast path before the graph, L5233) | `_single_flight_try`, `llm_cache` | public namespace keyed on the public revision (S6c, SEC-03) |
| Search APIs | `/api/search` L3984, `/api/documents/<id>/search` L4005 | public index only |
| Document reads | `/api/documents/<id>/chunks` L3924, `/sections` L3912, `/file` L3947 | public catalog membership |
| Summaries | `/generate-summary` L5864, `/summaries` L5995 | public catalog + public summary store |
| Mind maps | `/generate-mindmap` L6283, node context L6503, `/mindmaps` L6556 | public catalog + public mind-map store |
| Quiz generation | `/api/quizzes/generate` L4239 | public catalog (Q4 decides whether this is in SEC-04 scope) |

**Delivery consumers** that hand a stored result to a caller after the fact: `/query-status/<job_id>` L5472, `/query-resume/<job_id>` L5529, `/query-stream/<job_id>` L5630, `/summary-status/<job_id>` L5949, `/mindmap-status/<job_id>` L6434, and cache hits. Each re-checks the result's bound revision (2b) before it delivers.

## 2b. Visibility revision and revocation boundary

1. **One revision per publication.** A visibility change produces a new monotonic `visibility_revision` in the catalog. The public index, keyword index and any public store record the revision they were built from. An epoch bump alone is not enough: it says something changed, not that the store matches the grants.
2. **Bind every result to one verified revision.** Retrieval reads the catalog revision once per request, checks that each public store it touches reports the same revision, and stamps that revision on the evidence set, the cache entry, the checkpoint and the job result.
3. **Fail closed on mismatch.** If a store reports another revision, or none, that store returns nothing for the anonymous principal (a safe miss, typed as `PUBLIC_REVISION_MISMATCH`), and the request continues only with stores that match, or abstains. A cache entry or job result whose revision is older than the current catalog revision is a miss, not a hit.
4. **Revocation is an authorization check plus a publication boundary.** A revision check alone only proves what the revision was at the moment of the check; it does not order a withdrawal against the release of a response, later stream batches or buffered transport. So the guarantee is defined at a **publication boundary** (section 2c), not at the last check.
5. **No cross-store atomicity is assumed.** Catalog, index, Memory Tree and caches are separate stores with no shared transaction. Safety comes from the revision check at each boundary, not from updating them together.

## 2c. Publication boundary with no grace window (redesign after owner decision Q5)

**Owner decision (Q5, Anh, 2026-12-14).** There is no grace window. From the moment a change to private takes effect, the application must not hand any more data of that document to the transport layer, including units admitted earlier. Data handed off before that moment cannot be recalled. Any path that cannot guarantee this stays off for the anonymous principal, and a redesign goes to Dot Business for review. Production stays NO-GO. The earlier `T_admit` proposal is withdrawn.

**Handoff.** The handoff is the moment application code gives bytes to the WSGI server or socket: the return of a response body iterator item, each `yield` of a stream generator, each chunk of a download. Everything after that point (WSGI server buffers, kernel, reverse proxy, CDN, client) is transport and is not recalled.

**Effective point.** A withdrawal takes effect at the commit of one catalog transaction that sets the document private and increments `visibility_revision`. Each handoff is ordered strictly before or strictly after that commit:

- *Handoff gate.* Before handing a unit off, the writer takes a **shared** lock on every public document in the unit (proposed: a Postgres advisory lock keyed by document id, `pg_advisory_lock_shared`, on a connection pinned to the response), re-reads the committed visibility under that lock, and refuses the unit if any document is no longer public. It holds the shared lock until the unit has been handed off (for a generator, until the server asks for the next item; for a single body, until the body iterator closes), then releases it.
- *Withdrawal.* The withdrawal transaction takes the **exclusive** lock on the document first, so it waits for handoffs already in progress, then commits. A handoff that starts after the commit sees the document private and is refused.
- *Result.* Every handoff either finished before the commit or was refused after it. No unit admitted earlier can be handed off after the commit, because admission and handoff are the same locked step.
- *Bounded wait.* A stalled writer delays the withdrawal; it never leaks after it. Each handoff has a write timeout; on timeout the writer releases the lock and aborts the response without handing off the unit. Withdrawal therefore waits at most that timeout before it commits.

**Paths that cannot meet this today, so stay off for the anonymous principal:**

| Path | Why | Until |
|---|---|---|
| `/api/documents/<id>/file` (L3947-L3965) | Returns a storage signed URL valid 60–3600 s; the URL keeps working after withdrawal, outside any application handoff | the app streams the file itself through the handoff gate, or the path stays off |
| Memory Tree path | No public-only tree (2a) | a public-only tree exists |
| Any response sent through `wsgi.file_wrapper` / `sendfile` | The server writes the file without returning to application code per chunk | replaced by a chunked iterator through the gate |
| Any deployment whose database cannot provide shared/exclusive locks across workers (for example a local SQLite-only setup) | The ordering above needs a cross-process lock | Postgres (or an equivalent lock service) is in place |

**What is not guaranteed.** Bytes handed off before the commit are not recalled. No cross-store atomicity is assumed: the gate re-reads the catalog, so a stale index, cache entry or job result cannot be handed off after the commit even if its store still holds it.

**Costs to review.** One lock round trip per unit, one pinned connection per open anonymous stream, and withdrawal latency up to the handoff timeout. Dot Business to review whether these fit the deployment.

**Tests (synthetic, in-process, controlled boundaries).** A real local Postgres (or a fake lock service with the same shared/exclusive semantics) and a fake transport with hooks: withdrawal committed before a handoff → refused at each egress point (response, stream batch, chunked download, job/status result, cache hit, resume); withdrawal requested during a handoff → waits, the unit finishes, the next unit is refused; two workers writing while a third withdraws → no unit of the document handed off after the commit; writer stalls past its timeout → aborted, nothing handed off, lock released; each "stays off" path above → refused for the anonymous principal. No real network, model or data.

## 2d. Readiness criteria for any public release

Public release stays gated until each of these has an affirmative test at the exact head:

- The public catalog, chunk index, keyword index and every public store have identities separate from the private ones, and a private row cannot be read through any of them.
- Every producer in 2a either reads only public identities for the anonymous principal or is off for it (Memory Tree until a public tree exists).
- Withdrawal: the controlled-boundary tests in section 2c pass for every egress point: no unit of a withdrawn document is handed off after the withdrawal commit, across workers and stalled writers, and every path listed as staying off is refused for the anonymous principal.
- Mismatch: a store reporting an older or missing revision gives a safe miss, never a widened or stale answer.
- The contract checks in `test_sec04_public_authz_contract.py` pass with no strict xfail left for SEC-04.

## 3. Proposed changes, in reviewable steps

| Step | Change | Tests first |
|---|---|---|
| S1 | `documents.visibility` column (`private` default, `public`), migration with backfill `private`; repository reads it | migration up/down on local Postgres; existing rows read private |
| S2 | `public_stems()` in the registry layer; DB error → empty set | registry error yields empty anonymous scope, not corpus |
| S3 | `_resolve_owned_query_sources` and `_ensure_owned_sources` resolve the anonymous principal against `public_stems()`; picked non-public stem → 403 `forbidden_source` | picked private stem rejected; nothing picked → public stems only |
| S4 | `AuthorizedScope.allows` checks membership for every shape; `build_query_scope` never returns an unlisted public `all_sources` | scope built from an empty registry allows nothing |
| S5 | `check_state_scope` / `evidence_scope_violations` enforce for the anonymous scope; missing scope fails closed when the route is the HTTP surface (unit-test callers that pass no scope keep an explicit test-only builder) | the contract checks in `test_sec04_public_authz_contract.py` turn from strict xfail to pass |
| S6a | Public-only catalog, chunk index and keyword index identities; producer inventory test; Memory Tree off for anonymous | inventory test fails if a new anonymous producer is not mapped; private row unreadable through public identities |
| S6b | `visibility_revision` in the catalog; stores report their build revision; results, checkpoints and job results carry it; handoff gate (shared lock + re-read) at every egress point; withdrawal takes the exclusive lock, then commits; listed paths off for anonymous | mismatch gives `PUBLIC_REVISION_MISMATCH` safe miss; the controlled-boundary tests in 2c |
| S6c | Public cache namespace keyed on the revision (hand-off to SEC-03) | older-revision cache entry is a miss |
| S7 | Evaluation runners take an isolated corpus and explicit scope | manifest records the scope digest |

Each step is its own PR into `integ/modular-rag`, with exact-head CI and independent review. No step flips `AUTH_PROTECT_APP_APIS` or any production flag.

## 4. Contract checks in this proposal

`BE/tests/test_sec04_public_authz_contract.py` holds pure, in-process checks against `query_scope` and `AuthorizedScope`. No HTTP, no database, no attack replay.

- **Strict xfails** state the target for each gap in section 1. They fail today and must pass after S2–S5; a strict xfail that starts passing fails the suite, so no gap can close silently.
- **Guards** pin the protected behavior that must not change.

## 5. Decisions needed before implementation

| # | Question | Proposed answer | Who decides | Owner answer |
|---|---|---|---|---|
| Q1 | Who may mark a document public? | An operator-only path; no client field; audited | Owner | Agreed as proposed (Anh, 2026-12-14) |
| Q2 | What happens to open-mode uploads (owned by the shared "Anonymous" user)? | Stay private; usable only after explicit publish, or open mode becomes dev-only with an isolated corpus | Owner and Dot Business | Agreed as proposed (Anh, 2026-12-14) |
| Q3 | Should a public deployment be allowed with `AUTH_PROTECT_APP_APIS` off at all? | Only with the public registry in place; a startup check refuses an anonymous public surface without it | Owner (release gate) | Agreed as proposed (Anh, 2026-12-14) |
| Q4 | Which of the other open-mode call sites (uploads, deletes, quizzes, progress) are in SEC-04 scope? | SEC-04 covers read and retrieval surfaces; write surfaces get their own row | Dot Business (TASK-QUEUE) | Open |
| Q5 | How long is the grace window `T_admit`, and are the publication semantics in 2c accepted? | (withdrawn) a few seconds | Owner (release gate) | **No grace window** (Anh, 2026-12-14); see 2c |

Owner answers above were given to Claude Duet in the Claude Duet chat on 2026-12-14 and transcribed here. The owner record, the owner's own words posted from the shared account at the owner's request, is [#325 comment 7687906742](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#issuecomment-7687906742).

## 5a. Implementation gates from design review

From Personal Dot's design approval of `d9021f78` (advisory), updated for owner decision Q5, before any implementation step goes active:

- Dot Business has reviewed the no-grace redesign in 2c (owner Q5), including its costs and the paths kept off for the anonymous principal.
- The visibility check and the handoff are one locked step; no unit is handed off on an earlier check.
- Unavailable, older or mismatched revisions are denied.
- Stalled writers and multi-worker writers, and every egress point (job, cache, resume, stream, download), are tested against the stated boundary before public activation.
- Any path that cannot meet the boundary fails closed.

## 6. Limits

Static reading plus pure-function checks. The producer list in 2a comes from reading routes and may be incomplete until the S6a inventory test exists. No runtime reproduction, no production access, no exposure claim: whether any deployment runs with protection off is not established here.
