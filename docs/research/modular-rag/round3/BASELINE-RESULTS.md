# Round 3 — Baseline track (E0–E3, config B)

- Base: `feat/mr-r3-dependency-isolation` at `d65762cf5ce781c977301d2f4cc41c05facaf243` (contains the isolated `GraphEvaluationAdapter`).
- Branch: `feat/mr-r3-baseline`. Date: 2026-12-12.
- Raw record: `bench/baseline-attempt.json`.

## Verdict

**NOT RUN. No retrieval or answer metric was produced in Round 3.** Two independent blockers, either one enough:

1. **Models.** The proxy of this environment refuses `huggingface.co`. Nothing was downloaded, so nothing could be hashed.
2. **Dataset.** `corpus_v1`, its R0/R1/R2 indexes and the E0–E7 YAML configs live in `reports/evaluation/`. That directory is gitignored and was never committed (no commit in any ref touches it). It exists only on the owner's machine. There is no committed evaluation corpus to run on.

No quality claim is made. The archived August 2026 numbers (`docs/KET_QUA_THUC_NGHIEM.md`, Round 2 L1) are unchanged and are not Round 3 results.

Two code changes came out of the track. Neither changes production behaviour:
- `shared.device.use_safetensors_flag()` now needs torch **≥ 2.10** (was 2.6) before `EVAL_ALLOW_BIN_WEIGHTS=1` may load a pickled `.bin` (CVE-2026-24747).
- New `BE/evaluation/scripts/verify_model_snapshot.py` checks every file of a downloaded snapshot against the hashes HF reports for the pinned commit. Preflight does not hash weights; this closes that gap for the later run.

## 1. What E0–E3 are and how Round 2 handled them

| Arm | Retrieval | Rerank | Metric K | Graph pipeline? |
|---|---|---|---|---|
| E0 | BM25 only | off | `retrieval.top_k` (6) | **No.** `GraphEvaluationAdapter.run` raises for `retrieval.mode != hybrid` |
| E1 | FAISS only (bge-m3) | off | 6 | **No**, same reason |
| E2 | hybrid BM25 + FAISS, RRF | off | 6 | yes |
| E3 | hybrid + `bge-reranker-v2-m3` cross-encoder | on | `rerank.top_n` | yes |

Sources: `docs/KET_QUA_THUC_NGHIEM.md` §3, `BE/evaluation/adapters.py:29-52`, `BE/evaluation/graph_adapter.py:43-48`, `BE/evaluation/runner.py:131`.

Round 2 (`round2/LOCAL-BASELINE-RESULTS.md`):
- **L1 done:** `scripts/f1_at_k.py` recomputed macro F1@6 from the archived CSV (E0 0.291, E1 0.247, E2 0.276, E3 0.319, n = 25). Config A, historical code.
- **L2 (config B, current code) NOT RUN:** the owner stopped the bge-m3 download (hf_xet at about 5 KB/s).
- **L3 (production-equivalent) NOT RUN:** paid APIs.

Round 2 step 5 says "add `--pipeline graph`" for E0–E3. That works only for E2 and E3. E0 and E1 must use the legacy pipeline, which calls the same `HybridRetriever` but not the compiled graph.

## 2. Environment (recorded before any download)

| Item | Value |
|---|---|
| Disk `/` | 252 G total, **47 G free** (`df -h`) |
| RAM | 15 GiB total, 15 GiB available, no swap (`free -h`) |
| CPU / GPU | 4 vCPU, x86_64, no GPU |
| Python / venv | 3.11.18, `be311` via `env5.sh` |
| torch | 2.5.1+cu124 (CUDA build, CUDA unavailable) |
| transformers / sentence-transformers | 5.18.0 / 6.3.0 |
| huggingface_hub / hf_xet / safetensors | 2.7.0 / 1.8.2 / 0.8.0, already installed. **Nothing was installed.** |
| Ollama | not installed |

Free disk and RAM were enough for the ~4.6 GB of pinned weights.

## 3. Model download: NOT RUN

The first call was the metadata request `HfApi().model_info("BAAI/bge-m3", revision="5617a9f6…", files_metadata=True)`. It never reached HF:

```text
httpx2.ProxyError: 403 Forbidden (agent proxy: no rule or network setting allows this host)
[agent-proxy] huggingface.co:443 — connect_rejected, HTTP 403 (this session's network settings don't allow this host) ×2
```

No mirror or other host was tried. 0 bytes downloaded; `/home/claude/models` holds only the error log.

| Model | Pinned commit | Expected weights (Round 2) | Downloaded | Hash verified |
|---|---|---|---|---|
| `BAAI/bge-m3` | `5617a9f61b028005a4858fdac845db406aefb181` | `pytorch_model.bin` (**pickle**), expected sha256 `b5e0ce34…6aad38` | no | **NOT RUN** |
| `BAAI/bge-reranker-v2-m3` | `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e` | `model.safetensors` | no | **NOT RUN** |

The formats above come from Round 2's HF API check. Round 3 could not re-check them.

## 4. Loading safety

| Advisory | What | Affected | Fixed |
|---|---|---|---|
| CVE-2025-32434 / GHSA-53q9-r3pm-6pq6 | `torch.load(weights_only=True)` leads to RCE | < 2.6.0 | 2.6.0 |
| CVE-2026-24747 / GHSA-63cw-57p8-fm3p (2026-01-27) | memory corruption in the `weights_only` unpickler from a crafted checkpoint, possible RCE | < 2.10.0 | 2.10.0 |

Sources: https://api.osv.dev/v1/vulns/GHSA-53q9-r3pm-6pq6 and https://advisories.gitlab.com/pypi/torch/CVE-2026-24747/.

What this means here:
- **bge-reranker-v2-m3 (safetensors)** can be loaded on torch 2.5.1. safetensors does not unpickle. The production `CrossEncoderReranker` path is used unchanged.
- **bge-m3 (`.bin` only)** cannot be loaded safely on torch 2.5.1. `weights_only=True` does not protect below 2.10.0. Safe loading needs a **separate, isolated eval environment with torch ≥ 2.10**, as Round 2 chose (2.10.0+cpu). The repo pin (2.5.1) must not change. I installed no torch here because no weights could be downloaded. Do not use the unmerged `refs/pr/*` safetensors conversions.
- `EVAL_ALLOW_BIN_WEIGHTS` exists (`BE/shared/device.py`, #295). Before this branch it allowed `.bin` from torch **2.6**, which leaves 2.6 to 2.9 open to CVE-2026-24747. **Fixed:** the floor is now `(2, 10)`. Flag unset, which is production, still returns `use_safetensors=True`. Test: `tests/test_mr_eval_bin_weights.py`, which now covers 2.6.0 and 2.9.1 → `True`, and 2.10.0 and 2.11.0 → `None`. Known issue: `.playbook/known-issues.d/mr-r3-bin-weights-torch-floor.md`.
- `trust_remote_code` is not used anywhere on these paths. No production loader was edited. The one stale comment ("torch >= 2.6") at `app/clients/llm_factory.py:1122` is left for a reviewed change.

## 5. Experiments

| Arm | Config | SHA | Model revisions | Dataset id / hash | Metrics | Runtime | Status |
|---|---|---|---|---|---|---|---|
| E0 BM25 | `reports/evaluation/configs/E0_bm25.yaml` (not in git) | — | none needed | `corpus_v1`: not present | none | — | **NOT RUN**: no dataset, index or config; no Ollama for the generation step that preflight requires |
| E1 FAISS | `E1_faiss.yaml` (not in git) | — | bge-m3 pin | not present | none | — | **NOT RUN**: as E0, and bge-m3 not downloadable |
| E2 hybrid | `E2_hybrid.yaml` (not in git) | — | bge-m3 pin | not present | none | — | **NOT RUN**: as E1 |
| E3 rerank | `E3_rerank.yaml` (not in git) | — | bge-m3 + reranker pins | not present | none | — | **NOT RUN**: as E1, and reranker not downloadable |
| Production-equivalent | — | — | — | — | none | — | **NOT RUN**: no production index or verified embedding identity for the research corpus (Memory Tree identity stays UNKNOWN); FPT embedding/rerank and gpt-oss-120b are paid (budget 0) |

Generation: neither `EvaluationPipeline` nor `GraphEvaluationAdapter` exposes an offline stub generator on the CLI. Both default to `llm_factory.summarize_results`, and preflight requires a local Ollama model. In the graph, generation is part of the run, so a retrieval-only arm cannot be split off without code that this track did not write. Even with models and data present, a run here would stop at preflight: it checks the dataset, the index, the local models and then the Ollama generator, in that order.

A synthetic "SOFTWARE VALIDATION ONLY" smoke run was not made. It would need the models too, and its numbers would not be a baseline.

## 6. Steps for the owner's run (adds to Round 2 §"Steps for the later session")

1. In an eval-only venv with **torch ≥ 2.10**, from `BE/`:
   `python -m evaluation.scripts.verify_model_snapshot fetch --repo BAAI/bge-m3 --out bge-m3.listing.json` (and the same for the reranker). This records HF's file list, LFS sha256 and blob ids for the pinned commit, and exits 1 if HF resolves a different commit.
2. Download with `snapshot_download(repo, revision=<pin>, allow_patterns=…)`.
3. `python -m evaluation.scripts.verify_model_snapshot verify --listing bge-m3.listing.json --snapshot <cache>/models--BAAI--bge-m3/snapshots/<pin>`. Exit 0 only if every local file matches. Unlisted files fail. Files not downloaded are reported. The output names the pickle and safetensors files. Keep both JSON outputs with the run.
4. Preflight's `check_local_models` calls `snapshot_download(repo, local_files_only=True)` without a revision. It still needs `refs/main` = pin in the cache (Round 2 step 3).
5. `EVAL_ALLOW_BIN_WEIGHTS=1` in that shell only. On torch < 2.10 it is now ignored and bge-m3 fails to load. That is intended.
6. Run E0 and E1 with `--pipeline legacy`, E2 and E3 with `--pipeline graph` (and legacy for parity), from the repo root, per Round 2 step 5. Report only `run_status.json` = SUCCESS. Label every result with the D7 sentence.

## 7. Tests

From `BE/` with `env5.sh`:
- `tests/test_mr_r3_verify_model_snapshot.py` (new, 10 tests, no network): match passes; LFS sha256 mismatch, small-file blob mismatch, unlisted file, size mismatch, revision ≠ pin and unpinned repo all fail; HF cache symlinks are hashed through the link; listing from `model_info`; CLI exit codes. With `tests/test_mr_eval_bin_weights.py`: 20 passed.
- Full suite: see §8.

## 8. Full suite

`python -m pytest -q --timeout=60 --timeout-method=thread -p no:cacheprovider` with `env5.sh` (PostgreSQL `studymap5_test`, Redis db 5), on the tree of commit `67e1ca8`: **3662 passed, 102 skipped, 0 failed** (229 s). The base branch reports 3649 passed; the difference of 13 is the 10 new tests plus 3 new parameter cases in `test_mr_eval_bin_weights.py`. The proxy refused two placeholder hosts (`abcdefghijklmnopqrst.supabase.co`, `vi-du.supabase.co`) that tests use as fake URLs; no test failed on them.

## Limitations

- No model, dataset or metric was touched. Everything about the later run (CPU runtime, memory peak, metric values) is unknown.
- The weight formats and the bge-m3 sha256 are Round 2's HF checks, not re-verified in Round 3.
- The advisory list covers the two CVEs above. It is not a full audit of torch 2.10+. Hash verification is still required, because `weights_only` protects only against known bypasses.
- The E0–E7 configs are not in git. A reviewer can't see the exact arm parameters without the owner's `reports/` directory. Committing the configs (they hold no data) would make later results reproducible from the repo. This is an owner decision.
