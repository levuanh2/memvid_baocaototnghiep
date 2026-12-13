# Architecture review — initial delta

No Master SPEC verdict. #311 introduces a deterministic proof/publication boundary and a second check at delivery; this is a concrete module boundary, not proof that the entire deployed system is Adaptive Modular RAG.

`VERIFIED_PROVENANCE` is a structural claim, not entailment, completeness, or answer truth. Preserve the authoritative rejection across cross-module handoff (SI-PD-001). For the SPEC, require explicit owner for each cross-module state transition and measure routing separately from retrieval, generation, and publication buffering. Compare time to first useful text, end-to-end wall time, and fallbacks on paired workloads. No performance impact claimed here.
