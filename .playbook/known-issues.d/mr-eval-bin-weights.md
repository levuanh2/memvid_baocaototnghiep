# Pinned bge-m3 cannot load with forced safetensors (eval)

- **Symptom (found before running):** the local eval stack pins BAAI/bge-m3 `5617a9f6…`. That commit, and HF `main` today, ships only `pytorch_model.bin`. Both embedding loaders forced `use_safetensors=True`: `llm_factory.get_embeddings` and `late_chunk`. So bge-m3 failed offline under `LATE_CHUNKING=1` **and** `0`. agy found this while reviewing docs PR #294.
- **Root cause:** the hard-coded flag was a workaround for CVE-2025-32434 on torch < 2.6, which production pins (2.5.1). The eval venv runs torch 2.10, where transformers loads `.bin` with `weights_only=True`.
- **Fix:** `shared.device.use_safetensors_flag()`. It returns True by default, so production is unchanged. It returns None (auto) only when `EVAL_ALLOW_BIN_WEIGHTS=1` **and** torch >= 2.6. Both loaders call it.
- **Regression test:** `tests/test_mr_eval_bin_weights.py`. It covers unset, "0", torch 2.5.1 with the flag (ignored), and the loaders wired to the helper.
- **Prevention:** never set the flag in production `.env`. Preflight does not hash model weights, so verify the pinned revision and the weight sha256 by hand before a run.
- **Not used:** the community `refs/pr/*` safetensors conversions on HF are unreviewed weights and are not pinned.
