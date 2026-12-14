# Claude Duet — ADAPTIVE-SERVING-CONTRACT review

| Field | Value |
|---|---|
| Reviewer | Claude Duet (senior architect, security), posted from the shared account as a COMMENT, not a formal approval |
| Document | `docs/research/modular-rag/master/ADAPTIVE-SERVING-CONTRACT.md` on #320 |
| Head | `1c3ac25c9b76e7ad3363885fc050c7280b92e2d6` (`codex/studymap-mrag-master-spec`) |
| Code read | `integ/modular-rag@3d8e1b7ea7d2422350ac218ca1142865387badd6`: `BE/app/main.py`, `BE/app/graphs/query_graph.py`, `BE/app/domains/conversation/rewrite.py`, `BE/app/clients/llm_factory.py`, `BE/shared/interfaces/rag.py`, `BE/app/domains/cache/llm_cache.py` |
| Cross-checked against | SEC-04 design on #325 at `e0fcac46` (2a–2g) |
| Tests executed | None. This is a static design review; no runtime, provider, cache or checkpoint was touched |
| Ownership | The contract assigns Claude "publication/authorization review and namespace design". I did not edit #320 or #313 |

## Verdict: COMMENT, with changes requested before any anonymous or adaptive serving

The contract keeps the right boundaries:
- G is a terminal outcome only;
- scope denial stays INVALID_SCOPE/403 and is never G;
- LangGraph is the single executor;
- there is no fallback after generation;
- production caches and checkpoints are not migrated or rewritten.

The gaps are where it meets SEC-04 and the anonymous principal. The contract assumes every request has an account to budget, re-authorize and key the cache on. Under D3 the anonymous principal does not.

## Findings

### CL-ASC-001 — P1 — The anonymous principal has no admission budget

Evidence at `3d8e1b7e`:
- `main.query` reserves usage only `if req_user_id:` (L5150–L5172).
- `llm_factory` wraps a model for metering only when `usage_context is not None` (L850–L869). So for a caller with no account, rewrite (`rewrite.py` L101–L135), generation and any judge run unmetered.
- The ingress rate limit is off by default and fails open when Redis is unavailable (L891–L916).
- With `RATE_LIMIT_SCOPE=user` the limit keys on the client-supplied `session_id` (L884–L888), which a client can change per request.

The contract says to count every attempted provider call within one deadline and cap, but defines no cap for a principal without an account.

**Acceptance.** The contract defines an anonymous envelope:
- its key is server-derived (trusted client address per `_client_ip`, never `session_id`);
- it refuses when the budget store is unavailable;
- provider rewrite and the semantic judge are off for the anonymous principal unless a reservation exists.

Test with a fake provider:
- an anonymous request beyond the cap is refused before any provider call;
- with the budget store down, the request is refused;
- `session_id` rotation does not reset the count.

### CL-ASC-002 — P1 — The Supervisor shim can reach Memory Tree regardless of the request flag

Evidence: `query_graph.supervisor_node` (L1254–L1265) routes to `memory` on keywords such as "tóm tắt". It only forces `use_memory_tree=False` on the retrieval branch. SEC-04 2a keeps Memory Tree off for the anonymous principal until a public-only tree exists.

The contract forbids combining the Supervisor with adaptive serving. It does not say where the Memory Tree refusal lives. A request flag or a route choice is not an authorization boundary. The same applies to an adaptive D (hierarchy) route.

**Acceptance.**
- The Memory Tree and hierarchy producers refuse the anonymous scope themselves, as a typed "route unavailable" that resolves to A or a refusal, never G or an error that hides it.
- Test: anonymous scope, `SUPERVISOR_ENABLED` on, a summary keyword. The fake Memory Tree store records zero reads, and the outcome is the typed refusal or the A path.

### CL-ASC-003 — P1 — The evidence carrier lacks what the publication gate needs

Evidence: the contract binds the `EvidenceSet` to "request scope and index version". SEC-04 2b and 2c need two more things:
- the per-document `visibility_revision` the evidence was read under;
- for every published unit (answer body, citation block, stream batch, job result, cache hit), the document ids it derives from.

Without them, the gate cannot grant one lease per document per unit, and a withdrawal mid-stream cannot refuse the next unit.

**Acceptance.**
- The carrier holds `{document_id: visibility_revision}`.
- Every unit handed to the gate lists its document ids, including generated text derived from several documents.
- Test: an answer from two documents, one withdrawn between batches. The next batch's grant is refused, and the final commit waits for the in-flight receipt (the 2e trace shape).

### CL-ASC-004 — P1 — Cache eligibility needs a typed principal and leases at hit time

Evidence: at `3d8e1b7e` the cache scope is the user id or the literal `"public"` (`main.py` L5145, `rag.py` L80, `llm_cache._scope_tag`). That separates the key spaces by value, not by type. This is a design gap, not a claim that any deployment shared data.

The contract binds eligibility to "actor/scope, data/index/epoch …". It does not say that the actor is typed, that a public entry carries the public revision, or that a hit is an egress point. Hits come from three places: pre-graph, the single-flight follower via `_finalize_from_cache`, and in-graph.

**Acceptance (with SEC-03).**
- Keys are `public:<revision>` or `account:<id>`.
- An entry at an older revision is a miss.
- Every hit path goes through the publication gate with leases.
- Test: one cache entry under each principal with an id equal to the other's literal. Neither can be read through the other's key.

### CL-ASC-005 — P1 — HITL and resume for a principal with no identity

Evidence: the contract re-authorizes "current scope" on resume. For the anonymous principal, the only thing tying a resume to the caller is possession of the job id, which is a capability. SEC-04 2c keeps capability URLs off. The preview shown at an interrupt is also a handoff of document data.

**Acceptance.**
- HITL interrupt and resume are off for the anonymous principal.
- Where HITL is on for accounts, the interrupt preview goes through the gate.
- A legacy checkpoint with no recorded revision is denied for anonymous delivery.
- Tests: anonymous resume of a job id is refused with no content. A preview after a withdrawal's final commit is refused.

### CL-ASC-006 — P2 — The single-flight wait sits outside the request deadline

Evidence: a follower waits up to `SINGLE_FLIGHT_WAIT_SECONDS` (default 120) on `time.time()` (L777–L779), independent of any request envelope.

**Acceptance.**
- The follower waits at most the envelope's remaining deadline, on a monotonic clock, then ends with the typed timeout outcome (never G).
- Test: an envelope deadline of 1 s and a stalled leader. The follower ends with the typed timeout within the deadline.

### CL-ASC-007 — P2 — Retriever parity does not say where the scope filter sits

The contract compares calls and bytes across A/B/D, but does not state that every retriever (dense, keyword, hierarchy) applies `AuthorizedScope.allows` before its top-k cutoff. A filter applied after the cutoff returns fewer results for narrow scopes, so parity diffs would mix scope effects with route effects.

**Acceptance.**
- The contract states "filter before cutoff" for every retriever.
- The parity harness includes a narrow-scope case where the in-scope documents rank below k in the unfiltered corpus.

### CL-ASC-008 — P3 — Rewrite fallback under budget exhaustion

`rewrite_followup_question` falls back to the original question on any error (`rewrite.py` L134–L135). The contract should say that an exhausted rewrite budget takes the same fallback, is recorded with a reason, and never fails the request or changes scope. Rewrite input is the authorized `sources`, which holds; it should be stated as an invariant.

## What holds up

- Scope denial is never G or abstention, consistent with CL-R4-001 as resolved on #313.
- One executor and one conditional dispatch; Supervisor and adaptive serving are never enabled together.
- Old or unversioned cache entries are misses in a new namespace; no production cache migration.
- Resume does not recompute the route or recharge; checkpoints are read-only and replayed on disposable copies.

## Limits

This is a static reading of the contract and of code at `3d8e1b7e`. No test was run, no fixture built, no provider called. Severity reflects the contract as a basis for future adapters, not a current production exposure. Anonymous runtime stays off, and production stays NO-GO.
