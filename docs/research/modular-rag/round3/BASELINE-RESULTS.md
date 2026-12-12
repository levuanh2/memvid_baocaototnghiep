# Round 3 — Baseline track (E0–E3, config B)

- Base: `feat/mr-r3-dependency-isolation` at `d65762cf5ce781c977301d2f4cc41c05facaf243` (contains the isolated `GraphEvaluationAdapter`).
- Branch: `feat/mr-r3-baseline`. Date: 2026-12-12.
- Raw record: `bench/baseline-attempt.json`.
- Revised after the independent review of PR #307 at `48b61514b2f75a1dc520236496d3aefb07ea23c4` (REQUEST CHANGES, P1-1, P1-2, P2-1, P2-2). The fixes are listed in §9.

## Verdict

**NOT RUN. No retrieval or answer metric was produced in Round 3.** Two independent blockers, either one enough:

1. **Models.** The proxy of this environment refuses `huggingface.co`. Nothing was downloaded, so nothing could be hashed.
2. **Dataset and index.** `reports/evaluation/` is gitignored today (`.gitignore:105`), but it **was committed once**: the repository's root commit `b18c795de598c748683dce4a3e43f8c8cde50ab0` (2026-08-20) holds 77 paths under it, including the E0–E7 and R0–R2 configs and the `corpus_v1` labels and extracted text. Commit `f3d34fe9d0dcae8b01c52840fbdeb13e97ec3932` (2026-08-24) removed them. The first version of this record said "never committed": that was wrong, because the authoring clone was shallow and did not contain `b18c795`. What is true, checked in §5.1: the **source documents and the R0/R1/R2 indexes were never committed** (no commit in any of the 477 remote refs touches them), the `corpus_v1` manifest at `b18c795` is not frozen, so preflight rejects it, and the index cannot be rebuilt without the source documents. On `integ/modular-rag` today there is no committed evaluation corpus that preflight accepts (after #306, `corpus_v2` is a committed candidate corpus, but it is AI-labelled and unreviewed, so it is not a valid baseline basis).

No quality claim is made. The archived August 2026 numbers (`docs/KET_QUA_THUC_NGHIEM.md`, Round 2 L1) are unchanged and are not Round 3 results.

Two code changes came out of the track. Neither changes production behaviour:
- `shared.device.use_safetensors_flag()` now needs torch **≥ 2.10** (was 2.6) before `EVAL_ALLOW_BIN_WEIGHTS=1` may load a pickled `.bin` (CVE-2026-24747).
- New `BE/evaluation/scripts/verify_model_snapshot.py` checks every file of a downloaded snapshot against the hashes HF reports for the pinned commit, and fails closed on a missing, extra, diverted or unpinned file (§6 step 3). Preflight does not hash weights; this closes that gap for the later run.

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
- `EVAL_ALLOW_BIN_WEIGHTS` exists (`BE/shared/device.py`, #295). Before this branch it allowed `.bin` from torch **2.6**, which leaves 2.6 to 2.9 open to CVE-2026-24747. **Fixed:** the floor is now 2.10.0, compared with `packaging.version.Version` (PEP 440), so a pre-release such as `2.10.0a0+git…`, built before the fix, counts as below it. Flag unset, which is production, still returns `use_safetensors=True`. Test: `tests/test_mr_eval_bin_weights.py`, which now covers 2.6.0, 2.9.1 and `2.10.0a0+git…` → `True`, and 2.10.0, 2.11.0 and `2.11.0.dev…+cpu` → `None`. Known issue: `.playbook/known-issues.d/mr-r3-bin-weights-torch-floor.md`.
- `trust_remote_code` is not used anywhere on these paths. No production loader was edited. The one stale comment ("torch >= 2.6") at `app/clients/llm_factory.py:1122` is left for a reviewed change.

## 5. Experiments

| Arm | Config | SHA | Model revisions | Dataset id / hash | Metrics | Runtime | Status |
|---|---|---|---|---|---|---|---|
| E0 BM25 | `reports/evaluation/configs/E0_bm25.yaml` (in `b18c795` only) | — | none at query time; the shared R2 index needs bge-m3 to build | `corpus_v1` labels in `b18c795`, not frozen | none | — | **NOT RUN**: preflight rejects the unfrozen dataset; index `R2_late` never committed and not buildable without the source documents; no Ollama generator |
| E1 FAISS | `E1_faiss.yaml` (in `b18c795` only) | — | bge-m3 pin | as E0 | none | — | **NOT RUN**: as E0, and bge-m3 not downloadable |
| E2 hybrid | `E2_hybrid.yaml` (in `b18c795` only) | — | bge-m3 pin | as E0 | none | — | **NOT RUN**: as E1 |
| E3 rerank | `E3_rerank.yaml` (in `b18c795` only) | — | bge-m3 + reranker pins | as E0 | none | — | **NOT RUN**: as E1, and reranker not downloadable |
| Production-equivalent | — | — | — | — | none | — | **NOT RUN**: no production index or verified embedding identity for the research corpus (Memory Tree identity stays UNKNOWN); FPT embedding/rerank and gpt-oss-120b are paid (budget 0) |

Generation: neither `EvaluationPipeline` nor `GraphEvaluationAdapter` exposes an offline stub generator on the CLI. Both default to `llm_factory.summarize_results`, and preflight requires a local Ollama model. In the graph, generation is part of the run, so a retrieval-only arm cannot be split off without code that this track did not write. Even with models and data present, a run here would stop at preflight: it checks the dataset, the index, the local models and then the Ollama generator, in that order.

A synthetic "SOFTWARE VALIDATION ONLY" smoke run was not made. It would need the models too, and its numbers would not be a baseline.

### 5.1 What root commit `b18c795` holds, and whether E0–E3 can be restored from it

Checked after `git fetch --unshallow` of the local clone (`git rev-parse --is-shallow-repository` was `true` before). The reviewer's full mirror of all 477 remote refs (`/tmp/mirror307.git`) gives the same answers. I restored `reports/evaluation/` from `b18c795` with `git archive` into a new scratch directory outside the repo (`/home/claude/scratch-b18c795`) to inspect it. Nothing from it is committed on this branch.

| Part | In `b18c795`? | Detail |
|---|---|---|
| Arm configs | **yes** | `reports/evaluation/configs/`: 13 YAML files, `E0_bm25` … `E7_full_hitl`, `R0_recursive`, `R1_structure`, `R2_late`, `source_tags_on`, `source_tags_off` |
| `corpus_v1` labels | **yes** | `reports/evaluation/datasets/corpus_v1/` (42 files): `queries.jsonl` (55 queries, 30 test / 25 development, with gold answers and relevant doc ids), `canonical_evidence_spans.jsonl` (89), `citation_annotations.jsonl` (77), `contradictions.jsonl` (3), `artifact_annotations.jsonl` (3), the `candidate_*` files and `query_candidates.jsonl` (60, `candidate_generator: LLM-assisted-source-grounded-v1`), the review exports under `reviews/R1/`, `dataset_manifest.json`. `representation_qrels.jsonl` is **empty** (0 rows) |
| Label provenance | contradictory | Every query and span row says `annotation_status: human_validated`, `reviewer_id: R1`. `human_validation_status.json` in the same commit says `status: not_started`, 0 human-validated queries. Round 3 cannot tell who reviewed. This record does not call the labels human-validated |
| Corpus text | **yes, extracted text** | `canonical_documents.jsonl` holds the full extracted text of the 3 eligible documents (`canonical_text`), `source_units.jsonl` 172 text units, and the span files hold evidence excerpts |
| Source documents | **no** | `documents.jsonl` points to 2 PDF and 1 DOCX files under `data/input_docs/`. No commit in any ref touches `data/input_docs` |
| R0/R1/R2 indexes | **no** | No commit in any ref touches `reports/evaluation/indexes` or any `*.faiss` file |
| Smoke dataset | yes | `datasets/smoke_v1/` (8 files) |

E0–E3 at `b18c795` all use `index_dir: reports/evaluation/indexes/R2_late` (representation R2: markdown-header chunks of 500/50, `BAAI/bge-m3`, late chunking on), split `test`, seed `20260811`, generator `qwen2.5:7b-instruct`. E0: BM25, `candidate_k` 20, `top_k` 6. E1: FAISS, same K. E2: hybrid, BM25 weight 0.4, FAISS 0.6, `rrf_k` 60, `top_k` 6. E3: as E2 with `top_k` 20, then `BAAI/bge-reranker-v2-m3` to `top_n` 6.

**Restorable:** the configs and labels, with `git show b18c795:reports/evaluation/configs/E0_bm25.yaml` and the like. **Not runnable**, checked on the restored copy with the code of this branch:
- `evaluation.preflight.check_dataset_hashes(corpus_v1)` raises `PreflightError INVALID: research dataset is not frozen`. The manifest says `status: corpus_frozen_annotation_in_progress`, `freeze_blocked: true` ("R0/R1/R2 indexes and representation qrels are required before final dataset freeze"), `dataset_hash: null`. `validate_dataset` passes. Preflight runs this check before it looks at the index, the models or the generator, so every arm, E0 included, stops here.
- `evaluation.index_builder.build(R2_late.yaml, dataset_dir=corpus_v1)` accepts this manifest status, but it opens each source file listed in `documents.jsonl` and checks its sha256, then re-extracts the text and compares it with `canonical_text`. It does not index `canonical_text` itself. The source files are not in git or on this machine, so the R2 index cannot be built. Building it would also need bge-m3, because late chunking embeds the whole document.
- No Ollama, so the `qwen2.5:7b-instruct` generator that preflight requires is absent.

**If the two models were present and verified here**, the parts that would run are: `verify_model_snapshot.py`, loading bge-m3 (in an eval venv with torch ≥ 2.10) and the reranker, and the unit suite. No part of the E0–E3 runner would run, because the dataset, index and generator blockers above come first or are independent of the models. A retrieval-only measurement over `canonical_text` would need new code that skips the freeze and the index identity checks, and its numbers would not be the E0–E3 baseline. It was not attempted.

## 6. Steps for the owner's run (adds to Round 2 §"Steps for the later session")

1. In an eval-only venv with **torch ≥ 2.10**, from `BE/`:
   `python -m evaluation.scripts.verify_model_snapshot fetch --repo BAAI/bge-m3 --out bge-m3.listing.json` (and the same for the reranker). This records HF's file list, LFS sha256 and blob ids for the pinned commit, and exits 1 if HF resolves a different commit. Commit both listings with the run (they hold no data), so the reranker's hashes are reproducible too.
2. Download with `snapshot_download(repo, revision=<pin>, allow_patterns=…)`, and set `refs/main` = pin in the cache (Round 2 step 3).
3. `python -m evaluation.scripts.verify_model_snapshot verify --listing bge-m3.listing.json --snapshot <cache>/models--BAAI--bge-m3/snapshots/<pin> --allow-missing '<glob>'`, one `--allow-missing` for each part that `allow_patterns` left out (for example `onnx/*`). Exit 0 only if: every listed file is present as a regular file, except the allowed globs; every local file is listed and matches; at least one pickle or safetensors weight is present and verified; no symlinked directory, FIFO or symlink outside `blobs/` exists; the directory name and `refs/main` equal the pin. For bge-m3, the 10 dense-runtime files must also match the sha256 values of the earlier audit (pinned in the script) and may never be allowed missing. The reranker has no such pins, and the output warns that its listing is trusted as fetched. Keep both JSON outputs with the run.
4. Preflight's `check_local_models` calls `snapshot_download(repo, local_files_only=True)` without a revision. That resolves through `refs/main`, which step 3 now checks.
5. `EVAL_ALLOW_BIN_WEIGHTS=1` in that shell only. On torch < 2.10 it is now ignored and bge-m3 fails to load. That is intended.
6. Run E0 and E1 with `--pipeline legacy`, E2 and E3 with `--pipeline graph` (and legacy for parity), from the repo root, per Round 2 step 5. Report only `run_status.json` = SUCCESS. Label every result with the D7 sentence.

## 7. Tests

From `BE/` with `env5.sh`:
- `tests/test_mr_r3_verify_model_snapshot.py` (35 tests, no network). First version: match passes; LFS sha256 mismatch, small-file blob mismatch, unlisted file, size mismatch, revision ≠ pin and unpinned repo all fail; listing from `model_info`; CLI exit codes. Added after the review (they fail on `48b6151`): empty snapshot, configs without the weight, a listed file missing without `--allow-missing`, a symlinked subdirectory, a file symlink outside the cache layout or outside `blobs/`, a broken link, a FIFO (never opened), a nested `.cache/` pickle, unsafe listing paths, an empty listing, a listing edited to match a swapped weight (caught by the pinned sha256), a pinned file absent from the listing, a snapshot directory or `refs/main` other than the pin. The HF cache layout test now builds a real `snapshots/<sha>` → `blobs/` tree.
- `tests/test_mr_eval_bin_weights.py`: 14 cases, now including `2.10.0a0+git…` and `2.10.0.dev…` → `True`, `2.11.0.dev…+cpu` → `None`, and an unparseable version → `True`.
- The two files together: 49 passed.
- Full suite: see §8.

## 8. Full suite

`python -m pytest -q --timeout=60 --timeout-method=thread -p no:cacheprovider` with `env5.sh` (PostgreSQL `studymap5_test`, Redis db 5), on the tree of commit `67e1ca8`: **3662 passed, 102 skipped, 0 failed** (229 s). The base branch reports 3649 passed; the difference of 13 is the 10 new tests plus 3 new parameter cases in `test_mr_eval_bin_weights.py`. The proxy refused two placeholder hosts (`abcdefghijklmnopqrst.supabase.co`, `vi-du.supabase.co`) that tests use as fake URLs; no test failed on them.

After the review fixes, on the working tree that became the review-fix commit on top of `48b6151` (same command and env): **3691 passed, 102 skipped, 0 failed** (222 s). The difference of 29 from 3662 is 25 new verifier tests and 4 new torch-version cases. The same two placeholder hosts were refused; no test failed on them.

## 9. Review fixes (independent review of `48b6151`)

| Finding | Fix |
|---|---|
| P1-1 verifier passes empty, partial or symlink-diverted snapshots | Fails closed: every listed file must be a regular file in the snapshot unless `--allow-missing` names it; a verified weight is required; symlinked directories, FIFOs and other special files, broken links and links outside `blobs/` fail; unsafe listing paths fail. Old vs new on the review's cases (matching / empty / configs only / symlinked `1_Pooling` / FIFO): old `ok` True on all five, new True only on the matching one |
| P1-2 history claim false | §Verdict reason 2, §5 table, §5.1, Limitations and `bench/baseline-attempt.json` corrected after `git fetch --unshallow`. Cause recorded in `.playbook/lessons-learned.d/mr-r3-shallow-clone-history-claims.md` |
| P2-1 listing trusted as given | `PINNED_FILE_SHA256` pins the 10 bge-m3 dense-runtime sha256 values from the earlier audit (in `b18c795`). A listing or a local file that differs fails. The reranker has no pins: the report warns, and §6 step 1 asks to commit the listing |
| P2-2 directory not tied to what is loaded | In the HF cache layout, the snapshot directory name and `refs/main` must equal the pin. A `local_dir` snapshot gets a warning |
| Nit: pre-release torch counted as 2.10 | PEP 440 comparison (`packaging`), unparseable → safetensors only |
| Nit: `.cache` skipped at any depth | Only the top-level `.cache/huggingface` is skipped |
| Nit: `corpus_v2` | Mentioned in Verdict reason 2 |
| Nit: stale comment in `llm_factory.py:1122` | Left: production loader, not edited by this track |

Known issue: `.playbook/known-issues.d/mr-r3-snapshot-verifier-fail-open.md`.

## Limitations

- No model, dataset or metric was touched. Everything about the later run (CPU runtime, memory peak, metric values) is unknown.
- The weight formats and the bge-m3 sha256 values are Round 2's and the earlier audit's checks, not re-verified in Round 3.
- The advisory list covers the two CVEs above. It is not a full audit of torch 2.10+. Hash verification is still required, because `weights_only` protects only against known bypasses.
- The E0–E7 configs are in git history only (`b18c795`). Their parameters are quoted in §5.1. Whether the owner's current `reports/evaluation/configs/` still matches them is unknown. Committing the current configs (they hold no data) would make later results reproducible from the repo. This is an owner decision.
- `b18c795` keeps the extracted text of the three `corpus_v1` documents and the labels in the public history, although `.gitignore` now excludes `reports/` and `f3d34fe` describes it as belonging to a separate project. Whether that history should stay is an owner decision. This branch does not touch history.
- The bge-m3 file pins come from an earlier audit recorded in `b18c795`. They were not re-checked against HF in Round 3. If any is wrong, `verify` fails closed.
