# Security and correctness findings

## SI-PD-001 — terminal scope rejection loses its status in composition

**Blocking correctness / fail-closed contract.** #319 integration plus #311 composed tree `169fa9eff820642c1a19e4298e597b7a955d9a5c`. Static inspection of the rejection, finalization, and publication calls plus an offline, synthetic component check of an **already-rejected terminal state** found 403 becomes 200 / INSUFFICIENT_EVIDENCE. A genuine empty result still gets 200. This is not evidence of data disclosure, production exploitability, or full route behavior.

Verification scope: fixed terminal result, no retrieval, no confidential data, no network. Acceptance: preserve authoritative INVALID_SCOPE/403 through finalization and delivery in both flag modes; normal empty evidence stays distinct at 200. No answer/citation publication and no cache/history persistence on rejection. Require independent fixed-outcome route checks on the same refreshed head.

## SI-PD-001 closure — exact integration

At `9918580a12f42c095ad89358e33b65ac34862681`, identical tree to #311 merge head `323aadb69c8050e1a3fa427ee3b491a7e326607f`, both authoritative terminal markers independently stayed INVALID_SCOPE/403 after publication; ordinary empty evidence stayed INSUFFICIENT_EVIDENCE/200. Rejection was fixed status/error only. This closes the original component-level defect. See [scoped closeout review](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322#pullrequestreview-6321096340); full transport behavior is CI/author evidence, not independently rerun here.

## SEC-PD-002 / SEC-PD-003

[Defensive review](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6321143525): connection-string logging and raw Redis/queue exceptions are present in code; fix before affected Redis paths are enabled with real credentials. No production log or exposure tested. The reserved-word namespace is rejected by Protected AuthorizedScope; three reserved forms and normal UUID/public separation were checked without network. The string helper still shares the same namespace contract; prefer versioned disjoint namespaces before identity adapters expand. No active collision demonstrated.

## Current delta

- SEC-PD-002: [#324](https://github.com/levuanh2/memvid_baocaototnghiep/pull/324#pullrequestreview-6321667616) removes URI/exception content on the touched Redis/queue paths; six independent isolated controls passed. Fixed on PR, not yet integrated, with no claims about historical logs or unrelated fields.
- SEC-PD-003: [R3-PD-002](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322#pullrequestreview-6321668463) asks the closeout ledger to state sentinel hardening versus an observed collision. Review basis is reserved ID rejection, scope creation before cache keying and UUID-backed account IDs. Acceptance: label reachability unverified and keep typed, versioned namespace separation as a follow-up. This is independent of SEC-04 authorization.

## SEC-PD-004: public corpus boundary in the proposed SEC-04 design

[Design review](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6322231327): §2.7 and S6 describe cache namespace isolation but do not implement the public-only storage/index requirement from OD-R4-03. Static check only. Acceptance: specify isolated storage/index/catalog identities; bind grant, evidence and served result to a checked visibility revision, including revocation and safe version-mismatch behavior. No claim about runtime exposure or cross-store atomicity. [#322](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322#pullrequestreview-6322232198) now correctly distinguishes possible namespace collision from verified ingress reachability; SEC-03 remains open.

## SEC-PD-005: publication and revocation ordering

[#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6322837776) now separates public identities and binds visibility revisions (resolving the previous separation gap). Static review only: §2b.4's last recheck alone does not establish the stated post-commit publication guarantee. Acceptance: define and order the app publication boundary for response, status, resume, stream batches and downloads, explicitly state already-released/in-flight limits and require affirmative tests. Public rollout remains blocked; no runtime incident, atomicity or credential claim.

## SEC-PD-005 design resolution only

[#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6323500663) specifies one bounded admission per publication unit, refusal of new admissions after revocation commit and completion after the bound. Transport already handed off is outside the guarantee. Implementation still needs owner-accepted grace and semantics, an expiry tied to the authoritative snapshot and bounded handoff, fail-closed checks and independent cross-egress coverage. No runtime exposure or closure claim.

## SEC-PD-006 · no-grace handoff authority

[#325 design review](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6324947797): the new owner decision supersedes the earlier grace proposal. The design must prove a valid lock through publication, deny on lost authority and distinguish a per-writer timeout from an end-to-end withdrawal bound. No security reproduction or production testing.

[#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#pullrequestreview-6325172039) replaces session locks with durable leases, but the zero-grace guarantee still needs a check at the true handoff boundary. A precheck and same-thread execution do not independently establish a hard bound. Keep unproven egress off for anonymous; no runtime reproduction.
