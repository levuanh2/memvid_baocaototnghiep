# Round 2 evaluation integrity (EVAL-01, EVAL-05)

## EVAL-01: adapter failures were scored as retrieval misses

**Root cause.** `evaluation/runner.py` caught each adapter exception, wrote it to the trace, then calculated retrieval metrics from the empty `final_evidence_ids` and wrote a normal aggregate. The command exited successfully. A broken provider or missing dependency could therefore look like poor model quality.

**Fix.** The runner performs dependency, Python, model, provider, dataset, corpus, and index identity checks before question one. Per-question adapter failures produce a document-safe `error_summary.json`, `INVALID` status, and a nonzero exit. Errored questions receive no metric row; no official aggregate is written. The results aggregator skips every new run whose status is not `SUCCESS` and legacy runs with trace errors. Questions with no gold evidence remain completed questions and are counted as `n_no_gold` rather than errors.

**Regression.** `BE/tests/test_evaluation_integrity.py` covers adapter exception, preflight stop, no-gold query, paid-provider refusal, hash mismatch, and aggregation exclusion. Run it with the prepared evaluation venv.

## EVAL-05: two different values were both named dataset_hash

**Root cause.** Dataset freeze hashes sorted `*.jsonl` names and SHA-256 values with `name:digest\n` separators. The old run manifest used `content_hash()` over root `*.json*`, including JSON manifests, with a different concatenation. Both algorithms yield different digests for the same current dataset. This is not proof of changed data.

**Fix.** Future run manifests put the frozen `dataset_manifest.json` value in `dataset_hash`, label its algorithm, and retain the legacy calculation as `dataset_content_hash`. Preflight recalculates the frozen hashes and checks the approved corpus identity. Original archived artifacts remain untouched; see `docs/research/modular-rag/round2/EVALUATION-INTEGRITY.md` for exact digests.
