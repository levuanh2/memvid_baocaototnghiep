# SEC-04 · Auth-off document authorization (design proposal)

Status: **PROPOSED, design only, revised for Personal Dot SEC-PD-004 and SEC-PD-005, then redesigned in 2c for owner decision Q5 (no grace window) and Personal Dot SEC-PD-006 (lease-based handoff, then release receipts at the outermost boundary and fencing instead of a clock deadline, then completion vs cancellation, owned boundaries and isolated fixture evidence for Dot Business at `0ff1289c`, see 2e, and worker incarnations for Personal Dot SEC-PD-007, then Postgres ordering and the Gunicorn adapter for Dot Business at `31452c67`, then a joined Gunicorn gthread and PostgreSQL trace and causal wording for Dot Business at `30561df7`, then closeout contracts in 2f and the application driver and pool adapter design in 2g for the owner brief of 2026-12-14, then the bounded anonymous budget, exact-owner reconciliation and adapter tests in 2g for Dot Business and Personal Dot at `e0fcac46`); the 2c redesign waits for Dot Business review; implementation gated by 5a.** Owner of this proposal: Claude Duet (TASK-QUEUE SEC-04, #320 at `2b968e6c`). Implementation waits for design review by Dot Business and Personal Dot. Nothing here changes a flag, a deployment or production data.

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

## 2b. Document visibility revision, catalog generation and revocation boundary

**Design delta, 2026-12-24:** Claude lead [#325 8023981094](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#issuecomment-8023981094), Business [8023536363](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#issuecomment-8023536363), Personal Dot [8023596536](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#issuecomment-8023596536). S1 adds the private-default visibility column only; S2 brings forward the minimal unassigned revision and separate catalog generation. No publication writer, public index or anonymous path is enabled in S2.

1. **Separate identity and generation.** `documents.visibility_revision` is a nullable BIGINT (no default; NULL = unassigned); a public row requires an assigned revision. The stable key is `(document_id, visibility_revision)`, never a filename, timestamp or metadata surrogate. A separate persisted catalog singleton `public_generation` starts at 0, with no updates in S2. It is monotonically advanced, never reused or reset, by a future trusted audited publication/withdrawal transaction in the same database transaction as *every* effective public projection membership or content/revision change. Revisions for a document are never reused; overflow, missing/malformed singleton, uncertain commit or inability to serialize a change fails closed, not wraparound/reuse. `max(visibility_revision)` over currently public rows is explicitly forbidden: a non-max row can change or disappear without changing the maximum; even globally allocated row revisions cannot prevent the maximum decreasing on removal. Generation 0 is a valid empty initial catalog observation, not public authorization; a nonempty projection at generation 0 is inconsistent. Unknown/unreadable generation is distinct from valid empty, and neither grants access.
2. **Trusted snapshot and immutable manifest.** S2 reads the persisted catalog generation and eligible `(document_id, visibility_revision)` set in one PostgreSQL snapshot (a single statement retaining the generation even if the eligible list is empty, or an explicitly fixed transaction snapshot; two READ COMMITTED SELECTs are not sufficient). Missing, duplicate, ambiguous or unreadable input yields an empty denied scope; canonical stems are derived from verified rows only for legacy lookup and never authorize by themselves. A future public projection build binds the exact generation and immutable verified set of stable document IDs/revisions (canonical deterministic ordering, digest over this set, no question/path content), with the corresponding public store identity; every evidence set, cached result, checkpoint and job result carries the matching manifest identity and generation. An epoch bump alone does not attest the grants or the store. No actual public store/manifest is enabled by S2, and S6a–S7 still apply.
3. **Fail closed on mismatch.** Any store, result or delivery whose generation, manifest identity or bound document revision is absent, invalid or different from the authoritative snapshot safe-misses (`PUBLIC_REVISION_MISMATCH`); no widening or stale result. Revalidate at admission/publication and enforce leases at each egress (2c), not merely one earlier observation. For compatibility, any remaining notation `public_revision` denotes this independently persisted `public_generation`, not a per-row aggregate. Synthetic design/contract cases: change or remove a non-max row, remove the max row and the last row, republish, valid empty generation 0 vs unknown, stale/missing manifest and concurrent publication. Each effective changed projection gets a distinct, strictly increasing generation, all old/mixed manifests miss; two-session snapshot controls must observe a wholly old or wholly new generation/set, never a mixture.
4. **Revocation is an authorization check plus a publication boundary.** A revision check alone only proves what the revision was at the moment of the check; it does not order a withdrawal against the release of a response, later stream batches or buffered transport. So the guarantee is defined at a **publication boundary** (section 2c), not at the last check.
5. **No cross-store atomicity is assumed.** Catalog, index, Memory Tree and caches are separate stores with no shared transaction. Safety comes from the revision check at each boundary, not from updating them together.

## 2c. Publication boundary with no grace window (redesign after owner decision Q5)

**Owner decision (Q5, Anh, 2026-12-14).** There is no grace window. From the moment a change to private takes effect, the application must not hand any more data of that document to the transport layer, including units admitted earlier. Data handed off before that moment cannot be recalled. Any path that cannot guarantee this stays off for the anonymous principal, and a redesign goes to Dot Business for review. Production stays NO-GO. The earlier `T_admit` proposal is withdrawn.

**Handoff.** The handoff is the moment the outermost WSGI component gives bytes to the WSGI server: the return of a response body item, each `yield` of a stream generator, each chunk of a download iterator. Everything after that point (WSGI server buffers, socket, kernel, reverse proxy, CDN, client) is transport and is not recalled. Middleware that buffers items between the application and the server would move the handoff out of application control, so the publication gate (below) must be the outermost WSGI layer, and a startup check refuses an anonymous public surface if anything wraps it.

**Effective point.** A withdrawal takes effect at the commit of the catalog transaction that sets the document private, advances that document's `visibility_revision` and advances the persisted catalog `public_generation` atomically (the *final commit* below). The final commit is allowed only once every lease granted for the document has a receipt (`acked` or `ended`) or its holder has been fenced (all defined below). Until then the document is `withdrawing`: no new unit starts, and the change is not reported as in effect. Q5 is read as zero grace *after* the final commit: no unit of the document is handed off once that commit exists. It is not a deadline for reaching the commit; how long a document stays `withdrawing` is a deployment property (below), never a reason to finalize early.

**Publication primitive: leases with release receipts at the boundary** (revised again for Personal Dot SEC-PD-006 at `4473be99`). The `4473be99` version relied on a deadline checked in application code before the handoff. That check is not enforced at the WSGI acceptance boundary: a thread can be descheduled for any length of time between the check and the handoff, so a clock margin does not prove that no unit is handed off after the final commit. This version does not rely on that check for correctness. It orders every handoff before the final commit by a receipt that can only be written once that unit's handoff has happened (`acked`) or once no further handoff is possible (`ended`), or by a fence:

- *Lease grant.* Before each unit, the gate inserts in one short transaction a lease row `(lease_id, document_id, holder = the worker's random instance id, granted_at = db_now())` for every public document in the unit. The insert succeeds only if the document is still public and not marked `withdrawing` (the document row is read `FOR SHARE`). If the grant fails or the database is unreachable, the gate aborts the response or stream and hands off nothing.
- *Handoff.* The gate yields the unit to the WSGI server. The gate is a wrapper iterable at the outermost layer, so this `yield` (or the return of the body item) is the handoff itself.
- *Receipts: clean completion and cancellation are different* (revised for Dot Business at `0ff1289c`). A lease leaves `outstanding` in exactly two ways, each written by the gate itself:
  - `acked`: the server resumed the gate's iterator (its next `next()` call) after the unit was yielded. On a supported adapter (below) the server writes each item before it asks for the next one, so `acked` means that unit was taken.
  - `ended`: the gate's own generator has been finalized (by the server's `close()`, by an exception thrown in, or by a refused grant) in the same thread that iterated it. A finalized generator cannot yield again, so `ended` proves the response can never hand off another unit. It does **not** prove that the last yielded unit was taken; that unit was handed off before the receipt or not at all, which is all the final commit needs.
  - Anything else leaves the lease `outstanding` until a trusted fence: `close()` from another thread, finalization the gate cannot observe in the iterating thread, a receipt write that fails, a worker that hangs or dies. `close()` alone is never read as "all items were taken".
- *Fencing* (revised for Dot Business at `0ff1289c` and Personal Dot SEC-PD-007). The supervisor issues each worker a random incarnation id when it spawns it. The id is never reused and does not depend on the pid or the host's boot id, since a pid can be reused and a boot id does not tell worker lifetimes apart. The lease row records that id as its holder. A fence is lease-specific: it is recorded once per incarnation, by the supervisor that spawned that exact incarnation and has reaped it, and it covers exactly the leases that incarnation held outstanding at that moment. A later worker with the same pid has a different id, so its leases are never covered. A repeated fence for the same incarnation is rejected, an unknown id or a live worker is not a fence, and a receipt is accepted only from the incarnation that holds the lease and only while the lease is outstanding (a late or foreign receipt is recorded and ignored). Any doubt leaves the lease outstanding, which keeps blocking the final commit. A dead process hands off nothing more.
- *Withdrawal.* (1) Mark the document `withdrawing` and commit: from now on no new lease is granted. Advance catalog generation in that same trusted transaction because the eligible projection for new admissions excludes the withdrawing document; this does not claim the final withdrawal is effective. (2) Wait until every lease for the document has a receipt or a recorded fence. (3) Final commit: set private, increment `visibility_revision` and advance catalog generation in the same transaction. No revision or generation reuse. Every unit was handed off before its receipt or before its holder died, so before step 3; the next unit needs a new lease, which step 1 refuses. No unit is handed off after the final commit, without any assumption about clocks or scheduling.

**What each failure does, kept apart.**
- *No database when a unit starts:* no lease is granted, so nothing is handed off. This is the fail-closed guarantee.
- *Database lost while a lease is held:* the unit already granted may still be handed off; this is safe because withdrawal cannot have reached step 3 (its receipt or fence is missing). The gate cannot write the receipt, so it aborts the stream. The lease blocks the final commit until the database returns and the lease is released or fenced. This is a delay of withdrawal, not a weaker guarantee.
- *Writer hangs or is killed:* same as above. Withdrawal waits for fencing.

**Withdrawal latency is a deployment requirement, not a proved bound.** In the normal case withdrawal finishes once in-flight units are released. With a hung writer it finishes only when the supervisor has confirmed that worker's end and fenced it, which depends on how the deployment ends stuck workers and on the database being reachable. Gunicorn's worker timeout is not a per-request completion promise: under the `sync` worker it ends a stuck worker, under `gthread` it does not end a stuck request thread (2e). Those are deployment properties to configure and test, not something this design proves. The earlier claim of a hard bound of `L` plus two transactions is withdrawn. A lease age can still trigger the fencing request (`db_now() − granted_at > L`), but it only affects when fencing is asked for, never correctness.

**Boundaries the gate owns, and everything else off for the anonymous principal** (revised for Dot Business at `0ff1289c`).

| Mechanism | Status for the anonymous surface |
|---|---|
| Ordinary iterable body (list of units) through the gate | Supported on a supported adapter |
| Streamed generator body through the gate | Supported on a supported adapter |
| Adapter: stdlib `wsgiref` (threaded) | Demonstrated in 2e (reference server for the evidence, not a deployment target) |
| Adapter: Werkzeug dev server (threaded) | Demonstrated in 2e where Werkzeug is installed (CI); counts only once those cases pass at the exact head |
| Adapter: Gunicorn sync worker | Candidate: cases in 2e run under a real Gunicorn arbiter where Gunicorn is installed (CI); counts only once they pass at the exact head |
| Adapter: Gunicorn gthread worker (production's `BE/Dockerfile`) | Candidate, same condition, plus the joined trace with a local PostgreSQL store in 2e. Gunicorn's timeout watches the worker's main loop, not a request thread, so a hung writer is **not** fenced by timeout: withdrawal stays pending until the worker process dies. Anonymous delivery on gthread stays **off** until the deployment can authoritatively end and fence that exact worker incarnation (Personal Dot, review 6325979225); the worker timeout alone is not that evidence |
| Any other Gunicorn worker class (gevent, eventlet, tornado, ASGI) | **Unsupported, off** |
| WSGI `write()` callable returned by `start_response` | **Off**: the gate's `write()` refuses |
| `wsgi.file_wrapper`, `sendfile`, any server-managed file output | **Off**: the gate removes `wsgi.file_wrapper` from the environ |
| Redirects (3xx) and any `Location` header, signed URLs, other capability URLs | **Off**: the gate refuses the response with 403 and no document data |
| A body item that is not a gated unit | **Off**: the gate ends the response; nothing of it is handed off |
| Middleware or a proxy layer that buffers outside the gate | **Off**: startup check refuses the anonymous surface |
| Any route serving document data to anonymous without the gate | **Off** (S6a producer inventory) |

**Where the authoritative evidence comes from** (for Dot Business at `31452c67`). Worker incarnation: the Gunicorn arbiter issues a random id in its `pre_fork` hook for the worker it is about to fork, and records it; the worker reads it after `post_fork`. Lifecycle confirmation: the arbiter's `child_exit` hook, which Gunicorn calls after its own `os.waitpid` has reaped that worker, records the fence for exactly that id. Server-side acceptance: a wrapper on Gunicorn's own `Response.write` commits the event after the write returns. Finalization: the database commit that sets the document private. In a multi-host deployment each host's arbiter fences only its own workers; a host that is lost entirely has no arbiter to confirm, so its leases stay outstanding until an operator confirms the host is gone, and that confirmation process is a deployment requirement, not shown here.

**Requirements on the deployment, to check before enabling any anonymous path.** The gate is the outermost WSGI layer. Every worker reaches the same database. The process supervisor can confirm a worker's termination by its unique instance id, from its own reaping of that process, and record it. If any of these does not hold for a path, that path stays off for the anonymous principal.

**Paths that cannot meet this today, so stay off for the anonymous principal:**

| Path | Why | Until |
|---|---|---|
| `/api/documents/<id>/file` (L3947-L3965) | Returns a storage signed URL valid 60–3600 s; the URL keeps working after withdrawal, outside any application handoff | the app streams the file itself through the handoff gate, or the path stays off |
| Memory Tree path | No public-only tree (2a) | a public-only tree exists |
| Any response sent through `wsgi.file_wrapper` / `sendfile` | The server writes the file without returning to application code per chunk | replaced by a chunked iterator through the gate |
| Any deployment without a shared database that every worker reaches (for example a local SQLite-only setup) | Leases must be visible to every writer and to withdrawal | Postgres (or an equivalent) is in place |

**What is not guaranteed.** Bytes handed off before the commit are not recalled. No cross-store atomicity is assumed: the gate re-reads the catalog, so a stale index, cache entry or job result cannot be handed off after the commit even if its store still holds it.

**Costs to review.** One short write transaction per unit (lease insert, and the receipt as a delete), a lease table that needs an index and cleanup, a fencing hook in the process supervisor, and a withdrawal that can stay `withdrawing` while a hung writer waits to be fenced. Dot Business to review whether these fit the deployment.

**Tests (affirmative, with the real primitive).** Run locally against a real Postgres and the real WSGI adapters (Werkzeug and a Gunicorn worker, sync and threaded), with controlled hooks (a pause between grant and `yield`) only to place events, never a fake lock. Order is established causally from the database, never by comparing clocks: the server-side acceptance of each unit is committed after the server's own write returns, every event is the last write of its transaction under one serializing lock, so the event sequence follows commit order, and a test passes only if every acceptance comes before the final commit in that sequence:
- withdrawal finalized before a grant → refused at each egress point (response, stream batch, chunked download, job/status result, cache hit, resume);
- withdrawal started during a stream → the in-flight unit is taken by the server, the next grant is refused, the final commit waits for the receipt;
- writer paused by a hook between grant and `yield` for longer than any lease age → the final commit still waits; no unit taken after it;
- database session killed mid-stream (`pg_terminate_backend`) → no further unit, withdrawal waits until the lease is released or fenced;
- worker killed (`SIGKILL`) and worker hung → withdrawal finishes only after the supervisor's fence is recorded;
- two worker processes streaming the same document → no unit taken after the final commit;
- a buffering middleware placed outside the gate → startup check refuses the anonymous surface.
An independent reviewer runs these. No real network, model or data. Passing them supports enabling a path; it does not replace the deployment requirements above.

## 2d. Readiness criteria for any public release

Public release stays gated until each of these has an affirmative test at the exact head:

- The public catalog, chunk index, keyword index and every public store have identities separate from the private ones, and a private row cannot be read through any of them.
- Every producer in 2a either reads only public identities for the anonymous principal or is off for it (Memory Tree until a public tree exists).
- Withdrawal: the controlled-boundary tests in section 2c pass for every egress point: no unit of a withdrawn document is handed off after the withdrawal commit, across workers and stalled writers, and every path listed as staying off is refused for the anonymous principal.
- Mismatch: a store reporting an older or missing revision gives a safe miss, never a widened or stale answer.
- The contract checks in `test_sec04_public_authz_contract.py` pass with no strict xfail left for SEC-04.

## 2e. Isolated fixture evidence (synthetic, for Dot Business at `0ff1289c`)

`BE/tests/_sec04_publication_fixture.py` is a test-only model of 2c (stdlib only): an outermost gate, a lease store, a supervisor and a recording wrapper on the server's socket file. `BE/tests/test_sec04_publication_fixture.py` runs it against real loopback servers with invented payloads. Nothing here is product runtime, nothing is enabled, and no hostile reproduction is attempted.

**How order is established.** One store holds the document state, the leases and one event log. In the SQLite store every write runs in `BEGIN IMMEDIATE`; in the PostgreSQL store (`_sec04_pg_store.py`, joined cases) each transaction's last statement inserts its event after taking one transaction-scoped advisory lock held until commit. Either way events are written one transaction at a time and the log's `seq` follows commit order. The server-side `server_accept` event is committed inside the server's own write call, after the bytes were written to its socket file, so `server_accept.seq < finalized.seq` implies the write happened before the final commit. No two clocks are compared.

| Test | Shows |
|---|---|
| `test_ordinary_response_is_accepted_then_acked_before_finalize` | accept < `acked` < final commit; after the commit a new request gets 403 and no data |
| `test_stream_withdrawal_mid_stream_refuses_next_grant` | finalize is `pending` while unit 1 is granted; unit 1 is taken, unit 2's grant is refused, no accept after the commit |
| `test_withdrawal_stays_pending_while_grant_outstanding` | a pause between grant and `yield` keeps finalize `pending` for as long as it lasts |
| `test_client_disconnect_closes_iterator_and_ends_lease` | a client reset makes the server close the iterator: `ended`, then finalize succeeds |
| `test_explicit_early_close_ends_lease_in_iterating_thread` | early `close()` gives `ended`, and the closed gate cannot yield again |
| `test_close_from_another_thread_leaves_grant_outstanding` | a cross-thread `close()` is not a receipt; finalize stays `pending` |
| `test_unmediated_paths_are_refused` (4 cases) | `write()` callable, redirect with `Location`, `wsgi.file_wrapper`, raw bytes: 403, no data, no lease |
| `test_killed_worker_blocks_finalize_until_trusted_fence` | `SIGKILL`ed child worker: pending while alive, pending for an unknown instance id, finalized only after the supervisor reaps that instance and fences it |
| `test_sec04_pg_lease_ordering.py` (3 tests, real PostgreSQL) | a throwaway local cluster (`initdb`, Unix socket only, invented rows): a withdrawal waits on the lock of an open grant (`pg_stat_activity` shows `Lock`), then finalize stays pending until the lease is acked; a grant after the withdrawal commits inserts nothing; a grant blocked behind an open withdrawal re-reads the row and inserts nothing |
| `test_sec04_gunicorn_adapter.py` (4 tests, real Gunicorn arbiter) | sync and gthread: withdrawal pending while a grant is open, unit 0 taken before the final commit, unit 1 refused; sync: a hung worker is killed by Gunicorn's timeout, reaped and fenced, and a new incarnation starts; gthread: a hung request is not fenced by timeout and stays pending until the worker is killed |
| `test_sec04_gunicorn_pg_joined.py` (4 tests, joined trace) | the same store in a throwaway local PostgreSQL cluster: on `wsgiref` and on a real Gunicorn `gthread` worker (`-w 1 --threads 4`, as `BE/Dockerfile`), one trace shows grant of unit 0 → withdrawal starts → finalize refused while the lease is outstanding → Gunicorn's write of unit 0 → `acked` → grant of unit 1 refused → final commit, with no acceptance after it and the lease held by the arbiter-issued incarnation; gthread hung request: pending past the worker timeout, fenced by `child_exit` only after the worker dies; the ordinary trace also checks the committed row (`private`, revision 1 → 2). SEC-PD-008: the store reports `finalized` only when its own `UPDATE … RETURNING` moved the row from `withdrawing`; without a withdrawal, or on a repeat, it reports `noop` and changes nothing (same check for the SQLite store) |
| `test_fence_covers_only_the_exact_incarnation_across_restart` | SEC-PD-007: after a restart, fencing the old incarnation covers only its lease; the new incarnation's grant still blocks the final commit; a repeated fence is rejected; a late receipt and a foreign receipt are ignored |

The server cases run on `wsgiref` and Werkzeug (Werkzeug is skipped where it is not installed). Local result: 12 passed, 4 Werkzeug cases skipped, repeated runs stable. Negative controls, each restored afterwards: finalizing with outstanding leases fails 4 tests; acking before the handoff fails 7; treating a cross-thread close as `ended` fails 1; fencing without reaping fails 1; fencing by anything other than the incarnation, accepting a receipt from another holder, or accepting a repeated fence each fails the restart test.

PostgreSQL cases: 3 passed locally on PostgreSQL 16; negative controls fail them (grant without `FOR SHARE`: 2; finalize ignoring outstanding leases: 3; lease insert without the state re-check: 2). Gunicorn cases: Gunicorn is not installed in the author's environment, so they run only where it is installed (CI); their result counts only from a run at the exact head. Joined cases: the `wsgiref` + PostgreSQL case passed locally; negative controls fail it (finalize that ignores outstanding leases, `acked` written before the `yield`, grant without the state check). The PostgreSQL, Gunicorn and joined modules skip locally when their dependency is missing but fail collection on GitHub Actions (`_sec04_ci.require`), so a green CI run means every case in them ran.

**Limits.** The lease store in the Gunicorn adapter cases is SQLite and in the joined cases a local PostgreSQL driven through `psql`, not the application's driver or pool; neither covers `pg_terminate_backend` or a lease store under load. Multi-host fencing is not shown. In the Gunicorn cases every worker event carries the id of the arbiter that started it, and the harness reads only its own arbiter's workers; that is test attribution, not production fencing proof. The killed-worker case uses `wsgiref` in a child process. This is evidence for the design's ordering rules on these adapters, not for any deployment.

## 2f. Closeout contracts (for Dot Business and Personal Dot review)

Each contract names who owns the state, the invariant, what happens on failure, and the test that has to pass before the contract counts. "Fixture-proved" means proved only on the synthetic fixture in 2e; nothing here is product runtime.

| Contract | Owner of the state | Invariant | On failure | Proof needed | Status |
|---|---|---|---|---|---|
| **Trusted public registry** | `documents.visibility`, nullable `visibility_revision` and persisted `public_generation` in the application database; publication fields only written by the future audited operator path (Q1) | S1 private default; S2 restricts ordinary app INSERT to an explicit column list excluding visibility/revision, with both read-only for UPDATE, existing rows private + unassigned. Registry returns one verified generation + stable ID/revision projection; derived stems are not a grant. Operator publication and withdrawal remain S6b; S2 has no public rows in practice. | Registry unknown, unreadable, duplicate or ambiguous → empty denied scope, never the corpus | S1 migration test, S2 role/ORM upload and snapshot/error tests; S6b inventory of audited operator writers | Designed |
| **Public/private scope separation** | `AuthorizedScope` built only by the trusted builder; the scope carries a typed principal (`public` or `account:<id>`) and verified public generation/ID/revision membership | Anonymous scope derives legacy stem selection from unique public identity; stem membership alone cannot authorize evidence; `allows()` is membership for every shape, no shape means "whole corpus" | Missing or unparseable scope → `INVALID_SCOPE`/403 on the HTTP surface | five runtime strict xfails remain strict until S5 graph/evidence enforcement is present | Designed; xfails in place |
| **Authoritative document revision and catalog generation** | Nullable `visibility_revision` per document plus a separately persisted singleton `public_generation`, NOT MAX over public rows; only future trusted publication/withdrawal transactions advance them | Every effective projection change has a unique increasing generation; public projection manifest binds that generation + exact stable document-ID/revision set; every public store/cache/checkpoint/result binds the manifest, delivery revalidates identity, generation and leases | Unknown, mismatched or stale generation/manifest/revision → `PUBLIC_REVISION_MISMATCH` safe miss | S2 snapshot/empty/error contract; S6b projection change, concurrency, manifest and mismatch cases in 2b | Designed |
| **Withdrawal lifecycle** | the document row: `public` → `withdrawing` → `private` and persisted generation | Mark (commit, advance generation as new-admission membership changes), wait for every lease to have a receipt or fence, final commit sets `private`, increments document revision and advances generation atomically; single guarded final transition (SEC-PD-008) | Any doubt leaves the lease outstanding, so the document stays `withdrawing` | 2e joined trace and the state-machine tests | Fixture-proved (single host) |
| **Publication lease** | lease table in the application database | One lease per public document in each unit, granted under `FOR SHARE` only while the row is `public`; released by `acked`/`ended` from the holder, or by a fence | Grant fails or outcome unknown → no handoff (2g) | 2e; app driver/pool cases in 2g | Fixture-proved through `psql`; app driver/pool adapter tested on a local `_test` database (2g); not wired into the app |
| **Worker lifecycle** | the process supervisor | Holder is a supervisor-issued incarnation id; a fence comes only from the supervisor that reaped that exact incarnation, once | Hung `gthread` request thread is not fenced by timeout, so gthread anonymous delivery stays off until the deployment can end and fence the exact incarnation | 2e Gunicorn cases; a deployment check | **Open** for gthread (Personal Dot 6325979225) |
| **Cache namespace** | cache keys and epochs (`llm_cache`, retrieval cache, single-flight) | A public entry is keyed on the typed public principal, the persisted `public_generation` and bound verified manifest; an account entry on `account:<id>`; the two key spaces cannot meet by construction (see note below) | An entry built at an older revision is a miss; a cache hit is an egress point and needs leases for every document in it | SEC-03 typed-key tests; S6c older-revision miss test | Hand-off to SEC-03 |
| **Source revocation** | the catalog and every derived store | Withdrawal and deletion of a source take effect at the gate, not at the derived stores: derived chunks, summaries, mind maps, quiz items and cached answers are delivered only through the gate, which re-reads the row and needs a lease | Derived store not yet rebuilt → it still holds data, but the gate refuses it, so a stale store is a cost, not an exposure | S6a producer inventory; the egress list in 2c | Designed |
| **Fail closed** | every boundary above | Unknown is never public: no registry, no revision, no scope, no lease, no database, unknown commit outcome, unsupported adapter or wrapping middleware → nothing handed off to the anonymous principal | Typed error or empty result | the "off" rows in 2c and the failure cases in 2g | Designed; partly fixture-proved |

**Note for SEC-03.** At `3d8e1b7e` the cache scope string is the user id or the literal `"public"` (`shared/interfaces/rag.py` L80, `llm_cache._scope_tag`), so the two key spaces are separated by value, not by type. That is a design gap to close with a typed key (`public:<revision>` vs `account:<id>`); it is not evidence that any deployment served data across scopes, and no collision with real data is claimed.

## 2g. Lease store through the application's own database driver and pool (adapter design)

The 2e evidence drives PostgreSQL through `psql`. The application talks to it through SQLAlchemy 2 with psycopg 3 (`app/db/__init__.py`: `pool_pre_ping`, `pool_size=5`, `max_overflow=5`, `pool_recycle=1800`, and `prepare_threshold=None` on the transaction pooler port 6543). The adapter keeps the same SQL and the same ordering rules, with these choices:

1. **Own short transactions, never the request's session.** Each grant, receipt and fence is its own `engine.begin()` block on a pooled connection. It never joins an ORM session that a request holds open, so a long request cannot keep a `FOR SHARE` lock, and a request rollback cannot undo a receipt.
2. **Transaction-pooler safe.** Only transaction-scoped locks (`FOR SHARE`, `FOR UPDATE`, `pg_advisory_xact_lock`) are used. No session advisory lock, no `LISTEN`/`NOTIFY`, no server-side prepared statement, so it works behind a transaction pooler. Withdrawal waits by polling with backoff.
3. **Bounded waits.** Each grant sets `SET LOCAL lock_timeout` and `statement_timeout`. A grant blocked behind a withdrawal's `FOR UPDATE` times out and is treated as refused.
4. **A separate, bounded anonymous admission budget** (revised for Dot Business advisory on `e0fcac46`). The lease store has its own engine on the same URL: `pool_size` small (2 in the tests), `max_overflow=0`, a finite `pool_timeout` (1 s in the tests), `pool_pre_ping`, `application_name=sec04_anon_lease`. It never borrows the application's engine and never overflows, so per process it holds at most `pool_size` connections, and per host at most `pool_size × workers`; that total has to fit inside the database's connection limit next to the application's own `(5 + 5) × workers`. This separation is an invariant of the design, not an implementation choice. A checkout that times out, or a store that cannot be reached, is a refused grant: nothing is handed off and the response aborts, and new anonymous requests are refused, never queued without bound.
5. **Unknown commit outcome** (revised for Personal Dot review 6327375447). If the grant's `COMMIT` was sent and its result is not known (connection lost, reply lost), the gate cannot tell whether the lease row exists. It treats the grant as refused and yields nothing, so the claim is non-yieldable by construction, and the worker records the exact lease id with the holder that sent the `COMMIT`. An unresolved claim is never treated as finished or as fenced. It leaves the unresolved set only when the database confirms it is closed: no row (the grant never committed), its own holder's `ended` written under `FOR UPDATE` on that exact lease id, or the row already in a recognized terminal state (`acked`, `ended`, or `fenced` by the supervisor's fence of that exact incarnation). The holder is compared before the state, so a row that is already non-outstanding still has to belong to the same holder, and an unrecognized state keeps the claim open (for Dot Business at `679515b5`). A timeout, an unreachable pool, a replaced connection or a fence of any other incarnation leaves it open. Until it is closed the document cannot finalize, which delays withdrawal and never weakens it. A failure before `COMMIT` is sent is an ordinary rollback and leaves nothing behind.
6. **Receipt write failure.** Same as 2c: the stream aborts, and the lease blocks finalization until a later receipt or a fence.
7. **Backend killed mid-stream** (`pg_terminate_backend` on the pooled connection): the next grant fails on that connection; `pool_pre_ping` replaces it on the next checkout. No unit is handed off without a new committed lease.
8. **Fork safety.** Under Gunicorn's pre-fork model the engine is created after `post_fork` (or disposed in it), so no pooled connection is shared across worker processes.

**Adapter and tests (added, local, isolated, synthetic).** `BE/tests/_sec04_sa_store.py` is the adapter (SQLAlchemy 2 and psycopg 3, the URL from `app.db.database_url()`, so the app's guard and driver conversion apply). `BE/tests/test_sec04_app_pool_lease.py` runs it on a throwaway local cluster reached over TCP on 127.0.0.1 as `sec04_lease_test`, set as `TEST_DATABASE_URL` only for that module (never the CI service database, never `DATABASE_URL`). Fourteen cases:
- the URL is the app's own (guard, `postgresql+psycopg`, `_test` database);
- the 2e withdrawal trace through the fixture gate with this store (same causal assertions as 2e);
- a grant behind a row held `FOR UPDATE` is refused by `lock_timeout` within 2 s, with no lease;
- pool settings: `pool_size` 2, `max_overflow` 0, `pool_timeout` 1 s, an engine separate from `get_engine()`, `prepare_threshold=None` on `:6543`;
- both pooled connections held: the grant is refused after about 1 s, other store calls raise, and the application's own engine still serves;
- 6 threads × 15 grants never show more than 2 backends with the store's `application_name`;
- every store backend terminated: the next grant runs on a replaced connection;
- connection killed before the server commits: refused, unresolved, no row, resolved to a no-op, withdrawal finalizes;
- reply lost after the server commits: refused (no data), lease outstanding, withdrawal `pending`, a fence of another incarnation covers nothing, terminated backends and an exhausted pool leave the claim open, the claim's own `ended` receipt closes it, then the document finalizes to revision 2;
- the same claim with the worker gone before its receipt: only its own fence closes it;
- a receipt that cannot be written raises (the gate's stream aborts) and the lease keeps holding withdrawal;
- an unresolved claim is closed only under its own holder: an entry under another holder leaves the lease outstanding, a closed lease under another holder is not accepted, and an unrecognized state keeps the claim open;
- with the anonymous pool held at capacity and four threads still asking for grants (all refused), eight concurrent write transactions through the app's `session_scope()` all commit, each well inside 5 s;
- after a grant, its own backend holds no advisory lock and `lock_timeout`/`statement_timeout` are back to 0 (`SET LOCAL` only).

Negative controls run locally, each a one-line change to the adapter, then restored: `max_overflow=5` (6 cases fail); the app's own engine used for anonymous leases (8 fail); unknown commit treated as success (4 fail); no `lock_timeout` (1 fails); receipt errors swallowed (1 fails); fence covers any holder (2 fail); unresolved ids dropped without a receipt (1 fails); `pool_timeout=30` (3 fail, one by timeout); reconcile ignores the holder (1 fails); reconcile drops a claim when the store is unreachable (1 fails); reconcile accepts any non-outstanding row before comparing the holder (1 fails). Still open: the gate inside the application process under Gunicorn `gthread` with this store, multi-host fencing, and the deployment's connection budget.

These are adapter tests for review. They do not wire the gate into `app.main`, change a flag or enable the anonymous surface.

## 3. Proposed changes, in reviewable steps

| Step | Change | Tests first |
|---|---|---|
| S1 | `documents.visibility` column (`private` default, `public`), migration with backfill `private`; schema only, no authorization reader | migration up/down on local Postgres; existing rows read private, runtime UPDATE forbidden |
| S2 | After S1 integration and this design review: nullable BIGINT `visibility_revision` (NULL unassigned, public requires non-null); persisted catalog generation singleton 0, read only at runtime. No publication writer or generation advance yet. Replace documents table-wide app INSERT with reviewed explicit column list excluding `visibility` and `visibility_revision`; both read-only for UPDATE. Classify new catalog table explicitly; registry SELECT returns generation + public document IDs/revisions from one snapshot, stems derived only, ambiguity/error → denied empty | Upgrade/downgrade, old rows private + NULL, positive ordinary ORM `create_pending` under app role, negative explicit INSERT naming either publication field and UPDATE denied, existing grant verifier rejects residual table-wide INSERT; generation-0 empty vs unknown, same-snapshot two-session positive/negative controls, duplicate/invalid/missing generation/row fails closed. No serving/runtime flag. |
| S3 | `_resolve_owned_query_sources` and `_ensure_owned_sources` resolve anonymous selection against trusted S2 identity/revision scope; picked non-public document → 403 `forbidden_source`; no picks enumerate only the verified public projection | picked private document rejected; nothing picked → public identities only; duplicate/ambiguous stem cannot grant |
| S4 | `AuthorizedScope.allows` checks membership for every shape; `build_query_scope` never returns an unlisted public `all_sources` | scope built from an empty registry allows nothing |
| S5 | `check_state_scope` / `evidence_scope_violations` enforce for the anonymous scope; missing scope fails closed when the route is the HTTP surface (unit-test callers that pass no scope keep an explicit test-only builder) | the contract checks in `test_sec04_public_authz_contract.py` turn from strict xfail to pass |
| S6a | Public-only catalog, chunk index and keyword index identities; producer inventory test; Memory Tree off for anonymous | inventory test fails if a new anonymous producer is not mapped; private row unreadable through public identities |
| S6b | Audited operator-only publication/withdrawal transaction changes document visibility/revision and advances the S2 persisted catalog generation atomically for each effective projection change. Immutable verified projection manifest, stores report matching build generation/manifest; results/checkpoints/jobs carry it; lease per unit at every egress via outermost gate, `acked`/`ended` receipts and supervisor fences; withdrawal mark/wait/final commit, listed paths off for anonymous | Non-max change/removal, max/last removal, re-publish, empty, concurrent publication monotonic/no reuse, old/mixed/missing manifest safe miss (`PUBLIC_REVISION_MISMATCH`), controlled-boundary tests in 2c |
| S6c | Public cache namespace keyed on the revision (hand-off to SEC-03) | older-revision cache entry is a miss |
| S7 | Evaluation runners take an isolated corpus and explicit scope | manifest records the scope digest |

Each step is its own PR into `integ/modular-rag`, with exact-head CI and independent review. S2 starts after S1's actual integrated SHA is verified and this design delta independently reviewed. No step flips `AUTH_PROTECT_APP_APIS` or any production flag. S1/S2 downgrade can discard the new classification/revision/generation fields; before any public activation, require a reviewed disposition/recovery policy that preserves the safety invariant rather than silently dropping or reusing publication identity.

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
- Every handoff happens under a lease granted by the outermost-layer gate; the final commit waits, for every lease, for an `acked` receipt (the server resumed the iterator after taking the unit), an `ended` receipt (the gate's generator was finalized in the iterating thread, so it can never yield again; this does not say the last unit was taken), or a recorded fence. No clock deadline is relied on for correctness.
- A failed grant hands off nothing; a lost database during a held lease aborts the stream and delays withdrawal. The two are tested separately.
- Withdrawal latency, clock continuity and supervisor timeouts are deployment requirements, checked per deployment, not claimed as a proved bound.
- The affirmative checks in 2c run locally with the real lease table, the real WSGI adapters and controlled timing, and are run by an independent reviewer. The synthetic fixture in 2e is a first step, not a substitute.
- Only the mechanisms marked supported in 2c are used for anonymous delivery; every other mechanism stays off.
- Holders are supervisor-issued, non-reused incarnation ids; fences are lease-specific; restart, stale fence and stale or foreign receipt checks pass with the real supervisor before an egress path is enabled (SEC-PD-007).
- Unavailable, older or mismatched revisions are denied.
- Stalled writers and multi-worker writers, and every egress point (job, cache, resume, stream, download), are tested against the stated boundary before public activation.
- Any path that cannot meet the boundary fails closed.

## 6. Limits

Static reading plus pure-function checks. The producer list in 2a comes from reading routes and may be incomplete until the S6a inventory test exists. No runtime reproduction, no production access, no exposure claim: whether any deployment runs with protection off is not established here.
