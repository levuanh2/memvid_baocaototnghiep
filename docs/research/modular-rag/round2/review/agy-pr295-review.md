# PR #295 (`fix/mr-eval-bin-weights`) Review

- **PR / Commit reviewed:** `#295` (`fix/mr-eval-bin-weights`), commit `22a9680ad3eb8fe228e7126dab3a0c5c6753f734` (`22a9680a`, stacked on merged `origin/integ/modular-rag` @ `87048218`; 6 files changed, +73 / -4)
- **Diff inspected:** `git diff origin/integ/modular-rag...22a9680a` in `E:\memvid_NCKH\MemVid_BaoCaoTotNghiep\.worktrees\mr-binw` (`git diff --check` exited `0` cleanly)
- **Pytest command (`BE/` with `C:\Users\Vu Anh\.venvs\studymap-eval\Scripts\python.exe`):**
  `python -m pytest tests/test_mr_eval_bin_weights.py tests/test_late_chunk.py tests/test_late_chunk_singleton.py tests/test_embedding_late_chunk.py tests/test_chunk_embedding_identity.py -q`
  Result: **`27 passed, 1 warning in 13.83s`**
- **Reviewer:** agy

**Verdict:** **APPROVE** *(with 2 non-blocking nits; wait for `CI / required` on GitHub run `48998568661` before merging)*

---

## 1. Focus Checklist Verification

| Focus Area | Assessment | Observed Behavior / Evidence |
|---|---|---|
| **1. Production default stays `use_safetensors=True` when `EVAL_ALLOW_BIN_WEIGHTS` unset** | **Verified (byte-identical)** | `BE/shared/device.py:82` returns `True` immediately whenever `os.getenv("EVAL_ALLOW_BIN_WEIGHTS", "0").strip() != "1"` (no `torch` import on default path). Both embedding loaders wire it directly: `BE/app/clients/llm_factory.py:1125` (`model_kwargs={"device": torch_device(), "model_kwargs": {"use_safetensors": use_safetensors_flag()}}`) and `BE/app/domains/ingest/late_chunk.py:193-194` (`AutoModel.from_pretrained(self.model_name, use_safetensors=use_safetensors_flag())`). No `.env*` file in the repo sets `EVAL_ALLOW_BIN_WEIGHTS`. |
| **2. Security & version parsing (`flag=1` AND `torch >= 2.6`) + installed loader behavior** | **Verified** *(with Nit-1 pre-release nuance)* | `device.py:85-89` parses `(int(x) for x in torch.__version__.split("+")[0].split(".")[:2])` and returns `None` only if `(major, minor) >= (2, 6)`. Empirical probe (`torch 2.10.0+cpu`, `transformers 5.18.0`, `sentence-transformers 6.3.0`, `HF_HUB_OFFLINE=1` on a synthetic `.bin`-only BERT dir, zero downloads): `None`/`"0"`/`"yes"` → `True`; `"1"` + `"2.5.1+cpu"` → `True`; `"1"` + `"2.6.0"` / `"2.10.0+cpu"` / `"3.0.0"` / `"10.1.0"` → `None` (no string-order bug on `2.10` vs `2.6`); malformed/short/`None` (`"2.6a0"`, `"2"`, `"bad"`, `""`, `None`) fail closed → `True`. Both `AutoModel.from_pretrained(d, use_safetensors=True)` and `SentenceTransformer(..., model_kwargs={"use_safetensors": True})` fail (`OSError: Error no file named model.safetensors found`), whereas `use_safetensors=None` in `AutoModel`, `SentenceTransformer`, and `HuggingFaceEmbeddings(..., model_kwargs={"device": "cpu", "model_kwargs": {"use_safetensors": None}})` succeeds and passes `weights_only=True` to `torch.load` (`transformers` also enforces `is_torch_greater_or_equal("2.6")` inside `check_torch_load_is_safe()`). |
| **3. Any other loader still forcing `safetensors` or blocking eval stack** | **None forcing `safetensors`** *(non-safetensors notes recorded)* | Full scan across `BE/app/`, `BE/evaluation/`, `BE/scripts/`, and `BE/shared/` shows zero remaining `use_safetensors=True` calls: `BE/app/domains/retrieval/rerank.py:86` (`CrossEncoder`, and pinned `BAAI/bge-reranker-v2-m3` ships `model.safetensors`), `BE/app/domains/retrieval/nli.py:71-72` (`AutoTokenizer`/`AutoModelForSequenceClassification`), `BE/scripts/do_model_nli.py:43-44`, and `BE/app/domains/ingest/ingest_utils.py:89` (`HuggingFaceEmbeddings`) do not pass `use_safetensors=True`; `BE/app/domains/memory/tree.py:50` delegates to `llm_factory.get_embedding_model`. *(Reminder from `LOCAL-BASELINE-RESULTS.md` step 3: none of these pass `revision=...`, so local HF `refs/main` pinning remains required for offline evaluation; in `LOCAL-BASELINE-RESULTS.md` step 5, `--pipeline graph` is for hybrid `E2`/`E3` since `graph_adapter.py:40-44` refuses `bm25`/`faiss` `E0`/`E1`.)* |
| **4. Doc line in `LOCAL-BASELINE-RESULTS.md:46`** | **Verified** | Line `46` accurately instructs setting `EVAL_ALLOW_BIN_WEIGHTS=1` in the eval shell only (never production `.env`), notes `torch 2.10` + `weights_only` loading for both loaders, and requires manual `pytorch_model.bin` sha256 verification because `BE/evaluation/preflight.py` does not hash HF model weight files. |

---

## 2. Non-Blocking Notes (Nits)

| ID | Severity | Location | Note |
|---|---|---|---|
| **Nit-1** | **nit** | `BE/shared/device.py:86` | `split("+")[0].split(".")[:2]` treats dotted pre-releases such as `"2.6.0rc1"`, `"2.6.0a0"`, or `"2.6.0.dev20250101"` as `(2, 6) -> None` (while non-dotted `"2.6a0"` fails closed → `True`). Non-blocking because `2.5.1+cpu` and `2.10.0+cpu` are release builds and `transformers` independently enforces `is_torch_greater_or_equal("2.6")` via `packaging.version` inside `check_torch_load_is_safe()`. |
| **Nit-2** | **nit** | `BE/tests/test_mr_eval_bin_weights.py:25-32` | `test_loaders_use_the_flag` asserts `inspect.getsource(...)` string presence rather than exercising `HuggingFaceEmbeddings` / `LateChunkEncoder` argument plumbing with a stubbed loader. Empirically verified offline in this review against `SentenceTransformer 6.3.0` and `HuggingFaceEmbeddings`. *(Also in `LOCAL-BASELINE-RESULTS.md:46`, PowerShell sessions need `$env:EVAL_ALLOW_BIN_WEIGHTS = "1"` rather than inline `VAR=1 cmd` syntax.)* |

---

## 3. Verdict Rationale

**APPROVE.** PR `#295` is cleanly scoped to the two embedding loaders (`BE/app/clients/llm_factory.py:1125`, `BE/app/domains/ingest/late_chunk.py:193-194`), preserves exact `use_safetensors=True` production behavior whenever `EVAL_ALLOW_BIN_WEIGHTS != "1"`, restricts `use_safetensors=None` strictly to `EVAL_ALLOW_BIN_WEIGHTS=1` + `torch >= 2.6` (with integer tuple ordering verified on `2.10.0+cpu` vs `2.5.1+cpu`, fail-closed error handling, and `weights_only=True` verified empirically on `transformers 5.18.0` / `sentence-transformers 6.3.0`), leaves no hidden `use_safetensors=True` blockers in `rerank`/`nli`/`scripts/`, updates `LOCAL-BASELINE-RESULTS.md:46` accurately, and passes all `27` targeted pytest cases cleanly. Merge once GitHub CI (`48998568661`) finishes green.
