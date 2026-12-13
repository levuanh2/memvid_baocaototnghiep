# Architecture review — initial delta

No Master SPEC verdict. #311 introduces a deterministic proof/publication boundary and a second check at delivery; this is a concrete module boundary, not proof that the entire deployed system is Adaptive Modular RAG.

`VERIFIED_PROVENANCE` is a structural claim, not entailment, completeness, or answer truth. Preserve the authoritative rejection across cross-module handoff (SI-PD-001). For the SPEC, require explicit owner for each cross-module state transition and measure routing separately from retrieval, generation, and publication buffering. Compare time to first useful text, end-to-end wall time, and fallbacks on paired workloads. No performance impact claimed here.

## Release architecture follow-up

[Findings and acceptance criteria](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6321143525) at integration `9918580a12f42c095ad89358e33b65ac34862681`. ARCH-PD-001: auth-off public mode is not approved for a shared/private corpus; separate explicit public-only stores, typed scopes and validators before any such rollout. ARCH-PD-002: keep checked plain text with separate structured citations. Retain exact publication version and validation across delivery and history; safe typed math/Markdown rendering and bounded expansion will require its own tested contract, not an implicit ReactMarkdown path. No feature flag or production access.

## Proposed serving and the offline seam

[#320](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6321668943) adds guardrails: immutable/versioned evidence carrier, authorize before cache/route, bind eligibility, run legacy once in shadow, preserve closed transition and resume budgets. SEC-04 remains a hard gate, and R6 checked rendering stays literal until typed lineage/allowlist is proven. [R4-PD-004](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313#pullrequestreview-6321668050) is an offline boundary mismatch, not a serving claim: shape-check the reranker result before set operations, capture a contentless INVALID_RERANK without fallback/generation/G, and preserve ordinary reordered tuples and typed stops.
