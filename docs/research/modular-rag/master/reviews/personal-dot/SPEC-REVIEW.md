# Master SPEC review — REQUEST_CHANGES (research contract)

[Exact advisory review](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6320530078). PR #320 head `76a9fa1ddebc1b9bad5df804ae5ea79eea6b5843`, base `5eae795607ee0c4b841f2a98002d19f55b21fe3b`. Earlier “not on integration” recorded the checked integration snapshot only; the 13-document candidate is now visible on #320. This is not yet an implementation, rollout, or runtime approval.

## Findings

- **SPEC-PD-001 (P1), blinded holdout:** the builder and tracked manifest publish both candidate splits, including candidate answer/evidence, to shared tracked artifacts. No evidence about who read them. State that this is a previously committed, document-disjoint candidate test split; distinguish qualified evaluation from future blinded confirmation. Acceptance: align SPEC, roadmap, test strategy and release gates; for a blinded claim require fresh sources/questions, independent custody and immutable coverage/scope/model/index/metric freeze before unsealing. Use source document or connected-component clusters in uncertainty estimates.
- **SPEC-PD-002 (P1), RQ3 comparator:** register a prespecified, paired Fixed-D retrieval control alongside B on the independently scoped overview stratum, with hierarchy fallback recorded, or mark B–D as exploratory/deferred. The fixed-B versus adaptive contrast does not identify B versus D.
- **SPEC-PD-003 (P2), treatment:** latest #320 §3 and #313 `b705a878bc7443684fbb5ef74ed0b65b6e837e9a` already qualify the result as a verification-policy bundle. Align RQ3/4 wording and distinguish mandatory shared preflight from research treatment; any verifier-only contrast requires target-runtime paired parity, not just fixture parity.

## Engineering disposition

Minimal deterministic routing, interchangeable seams and legacy-only shadow are appropriate at this stage. Defer C/E and a learned router unless evidence warrants them. Scope stays authoritative, and citation provenance and semantic support are distinct. Do not close #311, claim latency, or change serving gates from docs validation. Read the linked review for pinned sources and acceptance detail.
