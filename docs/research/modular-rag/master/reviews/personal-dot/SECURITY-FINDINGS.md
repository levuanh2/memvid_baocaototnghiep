# Security and correctness findings

## SI-PD-001 — terminal scope rejection loses its status in composition

**Blocking correctness / fail-closed contract.** #319 integration plus #311 composed tree `169fa9eff820642c1a19e4298e597b7a955d9a5c`. Static inspection of the rejection, finalization, and publication calls plus an offline, synthetic component check of an **already-rejected terminal state** found 403 becomes 200 / INSUFFICIENT_EVIDENCE. A genuine empty result still gets 200. This is not evidence of data disclosure, production exploitability, or full route behavior.

Verification scope: fixed terminal result, no retrieval, no confidential data, no network. Acceptance: preserve authoritative INVALID_SCOPE/403 through finalization and delivery in both flag modes; normal empty evidence stays distinct at 200. No answer/citation publication and no cache/history persistence on rejection. Require independent fixed-outcome route checks on the same refreshed head.
