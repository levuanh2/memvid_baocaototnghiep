# Round 2 — Local baseline results

**Status: NOT RUN.** The owner stopped the model download on 2026-12-12 and will run these steps later in a separate session (Claude Duet). No number in this file is a Round 2 result. The archived Round 1 numbers are unchanged (D7).

## What has to run

| ID | Run | Needs | Status |
|---|---|---|---|
| L1 | E0 BM25, E1 FAISS, E2 hybrid, E3 hybrid + rerank on `corpus_v1`, **config A** (archived, historical code) | archived CSV only | **done**: `scripts/f1_at_k.py` reproduces the archived macro F1@6 (E0 0.291319, E1 0.247033, E2 0.276044, E3 0.318901) |
| L2 | Same four arms, **config B** (current local code: integ + Round 2 PRs) | bge-m3, bge-reranker-v2-m3, Ollama `qwen2.5:7b-instruct` | NOT RUN |
| L3 | Config C (production-equivalent FPT stack) | paid budget | NOT RUN: no budget (D3). Estimate in OWNER-DECISIONS.md |
| L4 | Memory Tree threshold calibration (`scripts/calibrate_memory_threshold.py`) | labelled dev set (DATASET-V2-SPEC) + bge-m3 | NOT RUN: dataset v2 not built |
| L5 | PR-1c before/after routing benchmark | L4 dev set, or `corpus_v1` overview/fact questions | NOT RUN |

## Environment prepared so far

| Item | State |
|---|---|
| Eval venv | `~/.venvs/studymap-eval`, Python 3.11.9. Freeze before the change: `~/.venvs/studymap-eval-freeze.txt` |
| torch | **2.10.0+cpu** (was 2.5.1). Transformers 5.x refuses `torch.load` below 2.6 (CVE-2025-32434), and releases up to 2.9.1 are affected by CVE-2026-24747 (`weights_only`), per `reports/evaluation/BAAI_BGE_M3_ENVIRONMENT_DECISION.md`. Eval venv only; repo pins are unchanged (D2) |
| Other packages | transformers 5.18.0, sentence-transformers 6.3.0, safetensors 0.8.0, huggingface_hub 2.7.0 |
| Ollama | running locally, `qwen2.5:7b-instruct` present (digest `845dbda0…`) |
| Hardware | RAM 29.7 GB; RTX 4050 (torch build is CPU-only); C: ~38 GB free, E: ~16 GB free |
| Models | **not downloaded**. The attempt was stopped: hf_xet ran at about 5 KB/s, then the owner stopped the plain-HTTP retry |

## Pinned models (verified against the HF API on 2026-12-12)

| Model | Revision (commit) | License | Files to fetch | Size |
|---|---|---|---|---|
| `BAAI/bge-m3` | `5617a9f61b028005a4858fdac845db406aefb181` (same commit as the earlier audit) | MIT | `pytorch_model.bin`, `*.json`, `sentencepiece.bpe.model`, `1_Pooling/*` | ~2.3 GB |
| `BAAI/bge-reranker-v2-m3` | `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e` | Apache-2.0 | `model.safetensors`, `*.json`, `sentencepiece.bpe.model` | ~2.3 GB |

- Expected bge-m3 weight sha256 (earlier audit): `b5e0ce3470abf5ef3831aa1bd5553b486803e83251590ab7ff35a117cf6aad38`. Verify it after the download.
- Do **not** use the `model.safetensors` in community PR refs (`refs/pr/*`) of bge-m3: they are unmerged conversions and their provenance is unverified.

## Steps for the later session

1. Download with the pins above. The script is in the session scratchpad as `hf_dl.py`: `snapshot_download(repo, revision=<sha>, allow_patterns=…)`. If hf_xet stalls, set `HF_HUB_DISABLE_XET=1`.
2. Check the bge-m3 weight sha256.
3. Production loaders pass no `revision`, so offline resolution looks for `refs/main`. A download by commit does not create `refs/main`. Either:
   - write `refs/main` = the pinned commit in the local cache, which is the state the earlier audit described;
   - or add revision pass-through to the eval loader in a reviewed PR.

   Then run with `HF_HUB_OFFLINE=1`; preflight enforces it.
4. **Both** loaders force `use_safetensors=True`: `BE/app/domains/ingest/late_chunk.py:191` and the plain `HuggingFaceEmbeddings` path at `BE/app/clients/llm_factory.py:1124`. bge-m3 at this commit has only `.bin`. The runner also sets `LATE_CHUNKING=1` for `R2_late`, because its manifest says `late_chunking: true` (`BE/evaluation/runner.py:51`). So bge-m3 fails offline under **both** `LATE_CHUNKING=1` and `0` until a reviewed eval-only loader change exists, or a safetensors weight is pinned. This blocks even querying the existing R2 index.
   **Fix: #295.** Set `EVAL_ALLOW_BIN_WEIGHTS=1` in the eval shell only, never in production `.env`. With the eval venv on torch 2.10, both loaders then accept the pinned `.bin` (`weights_only` load). First verify the `pytorch_model.bin` sha256 against the pin; preflight does not check it.
5. From the **repo root**, not `BE/`. `reports/evaluation/` is at the root and gitignored, and the config's `index_dir` is root-relative. Use the PR-1b runner with preflight:
   `PYTHONPATH=BE python -m evaluation.runner run --config reports/evaluation/configs/E0_bm25.yaml --dataset reports/evaluation/datasets/corpus_v1 --run-id E0_R2B`. Repeat for E1, E2 and E3. Add `--pipeline graph` to measure the real graph (#292).
6. Report only runs with `run_status.json` = SUCCESS. Compute F1@6 with `scripts/f1_at_k.py`. Label every result: "Kết quả trên cấu hình nghiên cứu sử dụng embedding và reranker local, không đại diện trực tiếp cho cấu hình production StudyMap." (D7).

## Dataset facts (`corpus_v1`, read-only)

- Status `frozen`. 55 queries; 12 inventory documents, 3 eligible (2 PDF, 1 DOCX).
- Split at document level: development `cv1_ragas_guardrails`; test `cv1_vector_feature_store`, `cv1_social_engineering`.
- `annotation_status: human_validated_or_adjudicated`.
- Small: a difference of one query moves F1 noticeably, so report n and confidence intervals.
