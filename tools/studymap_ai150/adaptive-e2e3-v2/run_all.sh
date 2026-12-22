#!/usr/bin/env bash
# One command for a machine that has the private input and the pinned models.
#   INPUT=/private/StudyMap_228_AI.json PRIVATE=/private/run-v2 MODELS=/private/models \
#   POLICY_ROOT=/path/to/integ-checkout bash tools/studymap_ai150/adaptive-e2e3-v2/run_all.sh
# Resumable: run the same command again after an interruption; finished rows are kept.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
: "${INPUT:?}" "${PRIVATE:?}" "${MODELS:?}" "${POLICY_ROOT:?}"
RESULTS=${RESULTS:-$here/results}
FIGURES=${FIGURES:-$here/figures}
REPS=${REPS:-5}; SEED=${SEED:-20261222}
ORT=${ORT_THREADS:-6}; TORCH=${TORCH_THREADS:-6}; FAISS=${FAISS_THREADS:-1}
B_SIM=${B_SIM:-100000}; B_BOOT=${B_BOOT:-10000}; B_PERM=${B_PERM:-100000}
umask 077
export PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 TOKENIZERS_PARALLELISM=false
cd "$here"
python -m unittest test_v2
python adaptive_run_v2.py --input "$INPUT" --private-dir "$PRIVATE" --policy-root "$POLICY_ROOT" --models "$MODELS" \
  --phase quality --seed "$SEED" --ort-threads "$ORT" --torch-threads "$TORCH" --faiss-threads "$FAISS"
python analyze_paired_results.py "$PRIVATE" "$RESULTS"
python simulate_random_routing.py "$PRIVATE" "$RESULTS" --B "$B_SIM" --seed "$SEED"
python bootstrap_analysis.py "$PRIVATE" "$RESULTS" --B "$B_BOOT" --perm "$B_PERM" --seed "$SEED"
python adaptive_run_v2.py --input "$INPUT" --private-dir "$PRIVATE" --policy-root "$POLICY_ROOT" --models "$MODELS" \
  --phase latency --reps "$REPS" --seed "$SEED" --ort-threads "$ORT" --torch-threads "$TORCH" --faiss-threads "$FAISS"
python analyze_latency.py "$PRIVATE" "$RESULTS" --B "$B_BOOT" --seed "$SEED"
python make_outputs.py "$PRIVATE" "$RESULTS" "$FIGURES"
python export_manifest.py "$PRIVATE" "$RESULTS" "$here"
python verify_results.py "$PRIVATE" "$RESULTS" --input "$INPUT"
