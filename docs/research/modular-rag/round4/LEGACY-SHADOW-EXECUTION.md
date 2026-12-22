# B5 — Offline legacy-only shadow execution

The shadow evaluator invokes the existing in-memory legacy plan and one legacy
fixture callback for each input; the wrapper returns its outcome unchanged. It executes no suggested route and configures no
provider, retrieval service, model, index, human review, or serving change.
Classifier failures, malformed decisions, and timing failures do not replace or
retry legacy work. A legacy failure propagates normally before any observation.

The observation carries only the would-route, actual route A, a fixed reason
code, the router version, and best-effort shadow compute time in milliseconds.
It excludes query/rewrite text, document IDs, answers, and exception messages.
Timing excludes legacy execution. An unavailable timing is not recorded as
zero. There is no telemetry sink or provider call in the wrapper.

```sh
cd BE
python -m unittest -v evaluation.test_round4_shadow_execution
python -m evaluation.round4_shadow_execution_eval
```

The CLI reports aggregate route counts, reasons, callback counts and timing for
the declared-primary development subset, the separate all-development run with
unknown-scope fallback, and the synthetic fixtures. Historical gold-derived
scope was quarantined; see the [scope correction](DEVELOPMENT-SCOPE-CORRECTION.md).
No held-out query is evaluated. Existing labels are not changed. This is a
development execution check, not a measure of answer quality, latency in
serving, or rollout readiness. Keep it outside the Round 3 release.
