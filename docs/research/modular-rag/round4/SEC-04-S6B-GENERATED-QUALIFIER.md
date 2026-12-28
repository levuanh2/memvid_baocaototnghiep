# SEC-04 S6b — isolated generated-result qualifier

Lead assignment [#325 8156476622](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#issuecomment-8156476622), exact base `b812921fb814f1387c75cfb1e24fbf2ceb49702c`. READ-PD-001/002 are addressed first in this candidate; see the read-producer contract. **Default off, no product route, no new public endpoint.**

## One-shot source carrier

The qualified candidate is a deliberately narrow, in-process retrieval/generation/serialization pipeline, not the existing product query graph. It accepts an immutable validated question, explicitly selected canonical document UUIDs (nonempty, sorted, unique; at most 128), and bounded top-k. Missing or nonpublic selection is refusal, never implicit all-corpus, stem-derived or legacy selection. The question is already trimmed, nonempty, at most 512 characters; ASCII C0/DEL are rejected. No request object/headers/WSGI or provider credentials cross the interface.

1. **Retrieval:** get the actual authoritative PostgreSQL publication projection and its stored manifest from `PublicPublication.current_projection`. Validate that the manifest matches the complete trusted snapshot/store; resolve the exact requested document/revision/generation scope, then use the isolated in-memory keyword projection (not persisted BM25/dense). The immutable internal carrier contains the exact authoritative manifest, scope, complete selected chunk dependency tuple, and the ranked context subset. The set of chunk IDs must equal all selected chunks in the manifest, every row must match its content identity, context must consist only of exact members, and each selected document must have evidence. Refuse no-hit, empty evidence, missing/duplicate/mismatched source, or invalid scope before generation.
2. **Generation:** one explicitly injected trusted callable receives the question and immutable ranked context, not the store, transport, graph state, or authority to supply a proof. Its only accepted return is bounded nonempty text. The original carrier accompanies the generated value; no callback-provided proof/citation set or body is accepted. Failure or malformed generation refuses, no legacy/cache/HITL retry or fallback. This is a trusted callable, not a Python sandbox; the candidate is not qualification of a real provider or semantic claim support.
3. **Serialization:** produce bounded JSON bytes with plain-text answer and canonical context chunk UUIDs (input provenance only, not verified citations/semantic correctness). These bytes carry the same original scope, authoritative manifest digest and complete selected source rows in `PublicReply`. No authority is reconstructed from response strings, caller IDs, a checkpoint or a newer snapshot. No independently deserializable carrier or stored result mechanism is installed.
4. **Transport grant:** `PublicReply` alone never authorizes egress. The existing isolated Gunicorn boundary commits a grant for each response unit and rechecks exact current generation, manifest and source identity. The generated-result joined tests only use the pre-existing test-fixture root with a fixed synthetic query and trusted fake generator. No generated producer is reachable on the product API or named public-read routes. Withdrawal before the first committed grant refuses without sending any body; a committed grant holds effective withdrawal until actual boundary receipt/fence, even when the withdrawn document was not passed to the top-one generator. After withdrawal, the same explicit selection refuses. No legacy publication call is involved.

The existing authenticated application, registry guard, query graph/job/SSE/HITL/history/cache and other result surfaces are unchanged/unqualified; all corpus-data legacy anonymous routes stay denied. The production query graph still has no public projection adapter/manifest-backed egress contract, and its S5 gate-on path still withholds. This qualifier intentionally does not modify the old evidence gate or substitute registry generation for mixed-index freshness. Product integration, shared verification/claim support, real provider qualification, actual async persistence, dense/BM25, operator role deployment, S6c/S7 and release gates require separate reviewed work.

## Acceptance

Real disposable PostgreSQL fixture uses 2 authorized documents with five distinct chunks and a private control with two chunks. The generator's input contains exactly one matching public chunk, but the result's evidence retains all five authorized IDs; manifest membership and exact canonical selected source identities hold. Refuse missing/private/empty scope, no-hit, mismatched manifest/omitted sibling, malformed output, controlled provider failure and default-off without reading. Real loopback Gunicorn 27.0.1 sync/gthread fixture checks withdrawal during generation before grant (no data, no lease) and during a committed grant (full source-document lease even for the non-displayed document, withdrawal held until actual DB ACK/cohort; after private commit request refuses). The new generated path remains test-only, no real model/API, no production or deployment, no defense pin change. No independent verdict claimed by author receipts.

### S6B-GEN-PD-001 causal receipt

The stale-generation joined test independently observes four fixed synthetic
events: successful generator return, successful serialization with the exact
old carrier/payload and full source IDs, actual boundary grant invocation with
that same old generation/manifest/document/chunk set, and the real grant's
explicit refusal. The parent has already verified the newer generation and
effective withdrawal; the stale HTTP response must contain zero bytes and the
ledger must contain zero leases. A generation exception or fixture deadline
alone cannot satisfy these oracles. Afterward the same trusted generator and
boundary must succeed on the current explicit surviving-document scope,
matching its exact new manifest and complete chunk IDs with an actual ACKed
lease. The held-grant case separately verifies its successful original grant
and receipt. These observations are test-only, fixed synthetic values; the
runtime qualifier/transport/ledger contracts are unchanged.
