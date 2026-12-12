# Round 2 evaluation integrity

## Run outcome contract

| Status | Meaning | Official aggregate |
|---|---|---|
| `SUCCESS` | Every selected question completed without a system error. A valid question with `n_relevant=0` is counted as `n_no_gold`. | Yes: `aggregate.json` and compatibility `aggregate_metrics.json` |
| `PARTIAL` | The runner was interrupted after at least one completed question. | No |
| `INVALID` | Frozen identity/hash mismatch, or any per-question adapter error. | No |
| `FAILED` | Unexpected runner or infrastructure failure before any completed question. | No |
| `NOT_RUN` | A preflight prerequisite is unavailable, such as a package, cached model, or permitted provider; no question attempted. | No |

`run_status.json` records the state and counts. An adapter exception also produces `error_summary.json` with question ID, exception class, and a short generic message. The runner omits the exception string because it may contain retrieved document text. It does not score an errored question, and the CLI exits nonzero. The results aggregator accepts only `SUCCESS` for new runs; it rejects legacy traces containing errors.

Preflight checks importability (including `langchain_classic`), Python 3.11–3.12, the local Hugging Face cache with `local_files_only=True`, generator availability, paid-provider opt-in (`--allow-paid-provider`), frozen corpus/dataset/split/annotation hashes, representation manifest and artifact hashes, and the embedding provider/model/strategy triple. `HF_HUB_OFFLINE` and `TRANSFORMERS_OFFLINE` are forced before the production identity probe. A configured remote provider key requires explicit opt-in even when local Ollama is first, because the production provider list can fall back. This gate checks availability and identity; it does not claim a query executed successfully.

## EVAL-05 hash investigation

The current `reports/evaluation/datasets/corpus_v1` has 15 root JSONL files. Recalculation from those same files gives:

| Data | Freeze algorithm (`*.jsonl`, `name:digest\\n`) | Old run-manifest `content_hash(*.json*)` |
|---|---|---|
| Current `corpus_v1` | `7e9fe96fa1af82469e7016044b0c6035dd059602fbf9cb1b0a4eee1dfda375ae` | `0abdf63c13ae27a9f863185f477e8a0449c0fbf32b4da7278af79df971d8ce6c` |
| `_backup-20260825-125527` (four JSONL; incomplete pre-freeze copy) | `716c3809868970efe1b7245144f68509f5dbd063d0a861ad86ebccc6e4274923` | `e2ad01b95dbad24c36808e389c4193c9ecf8a984576097e9beeb062b89a9ad8e` |

The published `7e9fe96f…` matches the current frozen dataset manifest and the freeze algorithm. Archived R1 run manifests' `0abdf63c…` matches the old run algorithm on the same current files. The backup yields neither target hash. Therefore the discrepancy is an algorithm/name mismatch, not evidence that the current files changed after a run. Original artifacts were preserved. Future run manifests use `dataset_hash` for the frozen value and `dataset_content_hash` for the old algorithm, with an explicit algorithm label.

The stored `retrieval_results.csv` permits independent recalculation of the four published R1 retrieval F1 values. This does not independently reproduce the complete model run: it requires the original model caches, provider availability, index, and environment. The preflight gate now makes those prerequisites explicit.

## F1@6 recalculation

Run `python -m evaluation.scripts.f1_at_k reports/evaluation/results/retrieval_results.csv` with `BE` on `PYTHONPATH` (or run from `BE` and use an absolute CSV path). The script filters `*_R1` and `n_relevant>0`, groups each archived run separately, and bootstraps with `random.Random(20260811)` and 2,000 resamples via the existing `bootstrap_ci` function.

| Arm | Scored questions | Macro F1@6 | Harmonic of mean P@6 and mean R@6 |
|---|---:|---:|---:|
| E0 BM25 | 25 | 0.291319 | 0.305265 |
| E1 FAISS | 25 | 0.247033 | 0.260267 |
| E2 hybrid | 25 | 0.276044 | 0.292700 |
| E3 rerank | 25 | 0.318901 | 0.336343 |

Macro F1 first computes `2PR/(P+R)` per query and then averages. The harmonic of aggregate means first averages P and R, then computes `2 mean(P) mean(R)/(mean(P)+mean(R))`; it is a different statistic. The compact regression fixture reproduces the archived frequency distribution of P/R pairs for all 25 scored questions in each arm.
