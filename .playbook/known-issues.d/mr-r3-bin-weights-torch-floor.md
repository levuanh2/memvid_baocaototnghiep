# Eval `.bin` relaxation allowed torch 2.6-2.9, which CVE-2026-24747 still affects

- **Symptom (found by reading, Round 3 baseline track):** `shared.device.use_safetensors_flag()` let `EVAL_ALLOW_BIN_WEIGHTS=1` load pickled `.bin` weights from torch 2.6. torch 2.6.0 fixed CVE-2025-32434 only. CVE-2026-24747 (GHSA-63cw-57p8-fm3p, published 2026-01-27) is a memory-corruption flaw in the `weights_only` unpickler itself; all versions before 2.10.0 are affected, and `weights_only=True` does not protect there. Round 2 had already chosen torch 2.10 for the eval venv for this reason, but the code did not enforce it.
- **Root cause:** the threshold was written against the first advisory only.
- **Fix:** the floor is now `_BIN_WEIGHTS_MIN_TORCH = (2, 10)`. Production behaviour is unchanged (flag unset: always `use_safetensors=True`). On torch 2.5.1 (repo pin) nothing changes either.
- **Regression test:** `tests/test_mr_eval_bin_weights.py` now asserts 2.6.0 and 2.9.1 keep `True`, and 2.10.0 / 2.11.0 return `None`.
- **Prevention:** when a loader gate depends on a torch version, list every advisory against `weights_only` and take the highest fixed version. The gate does not replace hashing the weights: verify them with `evaluation/scripts/verify_model_snapshot.py` before any run.
- **Left as is:** the comment at `app/clients/llm_factory.py:1122` still says "torch >= 2.6"; it is in a production loader, which this track does not edit. The behaviour it describes is the helper's, which is now 2.10.
