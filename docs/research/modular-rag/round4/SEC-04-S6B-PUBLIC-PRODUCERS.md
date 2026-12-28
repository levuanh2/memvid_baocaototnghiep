# SEC-04 S6b — public-only read producer binding candidate

Lead assignment: [#325 comment 8153800760](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#issuecomment-8153800760).
Base `23e7ff862148141e81d3df583bed96cb6e5e46b4`. Default off. The owner’s zero-grace withdrawal contract and the prior boundary's receipt/fence contract remain unchanged. This is a dedicated, isolated serving candidate, not a public activation or an assertion that existing product endpoints are qualified.

## Producer and route qualification

| Operation | Dedicated candidate path (GET only) | Authoritative dependency set |
| --- | --- | --- |
| Catalog | `/sec04/public/catalog` | Every selected public document and its complete chunks |
| Chunk page | `/sec04/public/documents/<canonical UUID>/chunks?limit=100&offset=0` | Every chunk of the requested public document, including rows not displayed |
| Keyword read | `/sec04/public/keyword?q=...&top_k=6` | All eligible documents and their chunks, not just the displayed hits |

These paths deliberately have **new, narrower namespaced JSON contracts**; they do not impersonate the old Flask API, use legacy FAISS IDs, return account metadata, or promise the existing frontend is compatible. Catalog exposes only canonical document ID and public canonical stem. Chunk identifiers are canonical database UUID strings, not positional IDs. Keyword read uses the verified isolated Unicode postings, not persisted BM25 or dense retrieval. The full comparison/count/pagination dependencies are leased even for a one-row or zero-hit page. A valid empty catalog or selected document without chunks cannot be represented by the current chunk-evidence-only lease; it is refused rather than manufacturing a chunk or returning an unleased data response. This conservative availability limit is open for a typed document-level contract in later reviewed work.

The dedicated outermost dispatcher has no fallback to Flask. New or unknown paths deny. All existing corpus routes in the S6a inventory retain their denial: job/poll/SSE/HITL, stored answers and history, legacy catalog/chunks/search, file/signing, summaries, map/quiz/learning/account data and Memory Tree remain unqualified. The existing app's authenticated behavior and S5 admission checks are not changed. The candidate does not connect a real anonymous client to a legacy producer or claim full graph/job/cache producer enablement. Those existing producers require an appropriate independent complete-source contract before qualification; never infer it from citations.

The actual read factory is the concrete `PublicReadProducer`, injected by the dedicated Gunicorn hooks only on explicit enablement. It exclusively calls `PublicPublication.current_projection()` (the complete authoritative, verified read of immutable public rows and current stored manifest); it cannot dispatch to arbitrary app handlers. This is a trusted server-side constructor and code path, not a sandbox for arbitrary Python. Arbitrary injected factories remain solely for the original root transport fixture, and cannot handle the named read paths. Both the hook and the read producer default off. No default configuration imports these hooks.

## Request and egress contract

S6B-BND-PD-002: no WSGI environ, socket, input stream, headers, start_response, request object or transport callback crosses into the producer. The boundary checks qualified concrete Gunicorn Response/socket/protocol before parsing; only the immutable typed operation, canonical UUID, bounded page/offset or decoded query/limit goes to the producer. The parser rejects bad methods/mounts, nonempty body or transfer coding, unknown routes/parameters, duplicates, malformed percent/UTF-8, out-of-range values and ASCII C0 controls (U+0000–U+001F) or DEL (U+007F). Raw query strings containing these controls refuse; decoded keyword queries are also checked **before** trimming, including tab/newline/control characters at either edge. Remaining surrounding whitespace recognized by Python `str.strip()` (e.g. ordinary space and nonbreaking space) is removed; interior whitespace is preserved. This is not a blanket Unicode control-category filter. Header values are not producer input.

The producer builds bounded fixed JSON units (maximum 128 x 65536 bytes) from the authoritative projection and exact full dependency set, never independently supplied output and provenance. Each unit still requires a fresh committed generation lease; scope and manifest freshness must pass the existing PostgreSQL grant. The real-read boundary refuses missing selected-document evidence before refresh/grant. The existing transport write/receipt and withdrawal-finalization cohort checks are not weakened. No new raw file, redirect, stream, model or provider path.

## Remaining gates

Persisted dense/BM25 artifacts, public graph/job/cache/HITL/history generation and delivery, product API compatibility/ingress, operator role and supervisor deployment, multi-host recovery, actual network/driver failures and pool/load bounds, S6c/S7 remain separate. No anonymous route or feature flag enabled, no production experiment, main merge, deploy, paid API or defense repin.

READ-PD-001/002 follow-up: the migrated-PostgreSQL multi-chunk fixture checks the independent canonical chunk-ID set for catalog, limited and beyond-end pages, top-one and absent-result keyword requests (3 + 2 public chunks, 2 private controls), not just document membership. The parser cases distinguish surrounding ordinary/Unicode whitespace from encoded ASCII control characters. No producer or route enablement.
