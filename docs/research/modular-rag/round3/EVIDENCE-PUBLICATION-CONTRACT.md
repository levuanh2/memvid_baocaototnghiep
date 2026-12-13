# Proposal for the #311 publication contract

Starting #311 head: `ae5ee60169bebcebcedcb687469f7b4db8d81069`. This is a
separate Codex proposal for independent Claude/agy review. Nothing here authorizes
merge or deployment. `RAG_EVIDENCE_GATE=1` is still opt-in; it is not set in a
production configuration. When off, ordinary legacy query behavior is retained.

## Client outcomes when verification is on

| Verdict | Released query result and nested status | Assistant history / answer cache |
| --- | --- | --- |
| VERIFIED_PROVENANCE | Generated answer and allowed structured evidence, 200. For Memory Tree, the answer label still identifies a summary. | Approved final answer only goes to history; no legacy answer cache write. |
| INVALID_SCOPE or gate fault | Fixed scope error, 403; no generated text, source names, or citations. | Neither. |
| STALE_EVIDENCE | Fixed retry instruction, 409; no automatic retry or second paid call. | Neither. |
| INSUFFICIENT_EVIDENCE | Fixed insufficiency notice, 200; no citation. | Neither. |
| UNVERIFIED | Fixed provenance error, 422; this proposal does not try to decide whether a particular unverified sentence is safe. | Neither. |

The query submission is still 202. Polling and SSE carry the nested result code;
they do not turn 403/409/422 into HTTP errors for the polling endpoint. Existing
clients can handle either an `answer` or `error`. A preview that fails the release
check is exposed to those clients as a terminal safe result, not a review prompt.
VERIFIED_PROVENANCE never means that claims or the answer itself are true. Treat
the structured evidence as authoritative. Checked answers use the server-owned
`checked_plaintext_v2` presentation contract: one bounded parser accepts the
paired square-bracket and parenthesized document/section annotations generated
by the existing adapters. Only parsed, matched evidence identities can become
structured citation chips. The backend detaches those annotations from plain
prose; the frontend renders prose literally and never interprets it as Markdown
or converts text into links or citations. Inert Markdown and math notation
(emphasis, code, strike, heading and table marks, `=`, `^`, common math symbols) is
published and shown literally; anything that could open a link, image, HTML element,
character reference or chip in any renderer (`[`, `]`, `{`, `}`, `<`, `>`, `&`, `\`,
`@`), any `#cite:` link and any other symbol falls back to the fixed UNVERIFIED
outcome instead of releasing questionable annotations. Citation-looking prose that the
detector finds (keyword, look-alike, locator, label or footnote forms; see
[EVIDENCE-SAFETY-GATE.md](EVIDENCE-SAFETY-GATE.md)) is withheld the same way. Ordinary
source descriptions in prose that it does not find are not citations and are not
semantic claims the gate can check. With verification off, the old Markdown/citation
behavior stays in place.

Two fixed server notices are not model text and survive strict publication (PR #318
review P2-4):

- CRAG's own "not found" notice (`evidence_gate.CRAG_NOT_FOUND_NOTICE`). The gate rule is
  unchanged (CRAG fallback is UNVERIFIED), but instead of the 422 error the result is the
  constant text with `evidence_status: UNVERIFIED`, no evidence, 200, not written to
  history or cache. A generation fallback (`gen_fallback`) stays the 422 error.
- The "documents still processing" notice (`PENDING_SOURCES_NOTICE`), re-created from
  the constant on VERIFIED and INSUFFICIENT results. Any other `processing_message`,
  `code` or `scope_status` value is still dropped. At delivery, a stored result without
  a release proof is served only when it equals one of the fixed outcomes by value.

## Where the contract runs

| Path | Required check or behavior |
| --- | --- |
| Hybrid and split Memory Tree retrieval | Scope/evidence/freshness preflight plus late verification of the final answer. Legacy one-shot Memory Tree adapter falls back to Hybrid when it cannot preflight independently. |
| SSE and token publication | Generation uses the non-streaming provider call. SSE sends progress/status but suppresses all unapproved token buffers, including legacy ones. First visible answer content arrives in the final checked result. |
| HITL review | Verify before interruption. The interrupt itself contains no generated text in this mode. The route rereads checkpoint evidence and checks live scope and freshness before releasing the preview; preview does not enter conversation history. |
| HITL resume | Existing resume scope checks plus fresh publication verification of the final approved/edited text; rejection is a fixed, non-persisted message. |
| Job polling / generic jobs endpoint / SSE result | Old jobs without this publication contract cannot release generated text in verification mode. Checked job results recheck scope and freshness when serialized; proof metadata stays server-side. |
| Conversation writes | Both history stores take only a checked final answer. Older conversation answers are not used as generation evidence under the gate. |
| Cache / single-flight | Verification mode skips legacy answer cache lookup/write and single-flight; an in-flight legacy follower is also denied. Retrieval cache is unchanged (its version token travels into the gate). |
| Errors and cancellation | Use fixed safe messages for blocked publication. Cancellation remains a terminal outcome. |

## Rollout limitations

- This is a last-check-before-delivery design, not an atomic transaction spanning
  ownership, Redis, SQLite, HTTP, and both history stores. It cannot retract data
  already delivered. Do not describe it as linearizable across concurrent deletion.
- In-scope retrieval still relies on the route's canonical-stem authorization rather
  than immutable tenant/document IDs. Live ownership is rechecked, but the system
  does not establish immutable source identity or semantic claim support.
- The LangGraph checkpoint is a private processing and HITL store. This patch does
  not change its retention policy or purge historical data. No generated answer that
  fails verification is written to conversation history or answer cache. New checked
  history stores plain prose only, not free-text citation markup or validated chips;
  already stored history is not re-validated. Jobs produced with the older release
  marker do not authorize publication in verification mode.
- Late-blocked drafts stay in the LangGraph SQLite checkpoint (review P2-2): when
  INVALID_SCOPE is found only after generation the draft and chunk text remain in
  checkpoint state. Not user-visible. Not fixed here.
- Chat-history replay (`/conversations/<id>/messages`) is not re-checked (review P2-3);
  the current FE does not render it.
- Regex cost: the chunk-tag parsers (`evidence_gate.strip_chunk_citation_prefix`,
  `main._CITE_PREFIX_RE`, `evidence_parity._CITE_PREFIX_RE`) bound the stem and the
  whitespace next to it; the unbounded form was cubic ("[Nguồn: " + 5000 spaces: about
  50 s). The answer scan is linear.
- Expect later first visible text and lower answer-cache reuse in strict mode.
  This proposal trades availability/latency for a provenance guarantee. Only
  synthetic latency/contract checks are in scope; no model quality or production
  performance claims.

## Integration and review

Apply this proposal as a descendant of the exact #311 head; do not apply it to
integration ahead of #311. Rehearse alongside log privacy (#317), which touches
some of the same graph and route code. Keep both the publication guards and safe
logging during conflict resolution. Re-run publication tests alongside the combined
backend and frontend query polling/SSE tests before an independent verdict. A draft
targeting #311's feature branch does not match current automatic PR CI base filters.
