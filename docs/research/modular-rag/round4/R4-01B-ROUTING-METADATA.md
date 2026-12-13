# R4-01b — Offline metadata contract

Draft #313 only. Routing rules and the decision pipeline version are unchanged.
`RouteDecision` now exposes closed `Intent` and `QueryComplexity` values and a
router version. Complexity is a structural observation (simple, complex,
ambiguous, unknown); it cannot change routing, privacy boundaries or quota.

An already-admitted offline caller may supply an immutable
`AdmittedQueryMetadata(deadline_monotonic_s=...)`. The finite absolute timestamp
belongs to the admitting caller's monotonic clock domain. The router echoes it
without reading a clock to create or extend a deadline. Missing metadata remains
null. The router does not enforce a sync timeout or grant a budget; enforcement
belongs to the separate coordinator. Do not populate this type from raw query
text or untrusted HTTP parameters.

`run_legacy_with_shadow` and the earlier `run_shadow` entry point now share the
same one-callback executor. The legacy callback runs first and once, and its
original result/error is returned. A B/D/G recommendation still never runs
another plan. The shadow observation exposes intent, complexity, optional
admitted deadline and nullable, closed `ShadowFallbackReason`:

- `null`: prediction valid; actual A is the configured shadow behavior, not a
  fallback or evidence that A beat the candidate.
- `invalid_input` or `classifier_error`: shadow recommendation itself fell back
  to A, with safe unknown intent/complexity and no deadline emitted.
- A failed observation clock only makes elapsed time unavailable; it does not
  create a route fallback.

Fixed enums and validated numeric metadata only; no query, evidence, answer,
exception text, IDs, or policy decisions exposed beyond the existing fixed
metadata. No provider, retrieval, serving code, held-out sample, or production
integration was added.

## Verification

From `BE`:

```sh
python -m unittest discover -s evaluation -p 'test_round4*.py' -q
```

89 tests passed, including examples of all A/B/D/G routes with and without
caller-supplied deadlines, rejection of malformed metadata, one-callback
shadow execution and sanitized fallback. The backend CI entry point runs that
same suite. A case-by-case comparison with base `8331959b` verified identical
prior decision fields across all 150 scope-corrected development cases and 14
synthetic cases. No quality or rollout claim.
