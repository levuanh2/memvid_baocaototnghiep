# Round 2 evaluation integrity (EVAL-01, EVAL-05)

## EVAL-01: adapter failures were scored as retrieval misses

**Root cause.** `evaluation/runner.py` caught each adapter exception, wrote it to the trace, then calculated retrieval metrics from the empty `final_evidence_ids` and wrote a normal aggregate. The command exited successfully. A broken provider or missing dependency could therefore look like poor model quality.

**Fix.** The runner performs dependency, Python, model, provider, dataset, corpus, and index identity checks before question one. Per-question adapter failures produce a document-safe `error_summary.json`, `INVALID` status, and a nonzero exit. Errored questions receive no metric row; no official aggregate is written. The results aggregator skips every new run whose status is not `SUCCESS` and legacy runs with trace errors. Questions with no gold evidence remain completed questions and are counted as `n_no_gold` rather than errors.

**Regression.** `BE/tests/test_evaluation_integrity.py` covers adapter exception, preflight stop, no-gold query, paid-provider refusal, hash mismatch, and aggregation exclusion. Run it with the prepared evaluation venv.

## EVAL-05: two different values were both named dataset_hash

**Root cause.** Dataset freeze hashes sorted `*.jsonl` names and SHA-256 values with `name:digest\n` separators. The old run manifest used `content_hash()` over root `*.json*`, including JSON manifests, with a different concatenation. Both algorithms yield different digests for the same current dataset. This is not proof of changed data.

**Fix.** Future run manifests put the frozen `dataset_manifest.json` value in `dataset_hash`, label its algorithm, and retain the legacy calculation as `dataset_content_hash`. Preflight recalculates the frozen hashes and checks the approved corpus identity. Original archived artifacts remain untouched; see `docs/research/modular-rag/round2/EVALUATION-INTEGRITY.md` for exact digests.

## Review fixes (agy on 97787042)

- **P2-1a, paid rerank or gateway:** preflight refused only FPT, Gemini and Groq chat keys. With `RERANK_BACKEND=cohere` and `COHERE_API_KEY` set in the host env or `BE/.env`, a run passed preflight and called paid Cohere `/rerank`. `RERANK_BACKEND=none` silently disabled the YAML rerank arm. Fixes:
  - `check_provider` now also refuses `COHERE_API_KEY`, `RERANK_BACKEND` in {fpt, cohere, llm}, and any `LLM_GATEWAY_ADDR`;
  - the runner pins `RERANK_BACKEND=cross_encoder` whenever the config enables rerank.
- **P2-1b, check order:** the index identity check imported `llm_factory` (which loads `BE/.env`) before the provider check. An FPT key that existed only in `.env` therefore surfaced as INVALID ("identity differs") instead of NOT_RUN. Preflight now loads `.env` and checks providers first.
- **P2-2, interrupted runs:** a `KeyboardInterrupt` after earlier adapter errors wrote `n_errors: 0` and no `error_summary.json`. `errors` is now initialised before the `try`, and the interruption path writes both.

Regression: `tests/test_evaluation_integrity.py` (4 Cohere/rerank/gateway refusal cases, rerank pinning, check order, interruption error count).
