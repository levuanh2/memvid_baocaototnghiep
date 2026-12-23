#!/usr/bin/env bash
# One command for a machine that has the private input and the pinned models.
#   INPUT=/private/StudyMap_228_AI.json PRIVATE=/private/run-v2 MODELS=/private/models \
#   POLICY_ROOT=/path/to/integ-checkout bash tools/studymap_ai150/adaptive-e2e3-v2/run_all.sh
# Resumable: run the same command again after an interruption; finished rows are kept, a latency
# repetition left partial by an earlier session is abandoned and run again under a new id.
# Outputs are staged in a fresh $PRIVATE/stage.* folder; release.py copies exactly the verified files into
# this folder only when verify_results.py reports release_ready, writes the receipt last as a commit marker,
# and refuses stale destination files. If publishing is interrupted, run the same command again.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
: "${INPUT:?}" "${PRIVATE:?}" "${MODELS:?}" "${POLICY_ROOT:?}"
REPS=${REPS:-5}; SEED=${SEED:-20261222}; WARMUP=${WARMUP:-6}
ORT=${ORT_THREADS:-6}; TORCH=${TORCH_THREADS:-6}; FAISS=${FAISS_THREADS:-1}
B_SIM=${B_SIM:-100000}; B_BOOT=${B_BOOT:-10000}; B_PERM=${B_PERM:-100000}
umask 077
export PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 TOKENIZERS_PARALLELISM=false
cd "$here"
common=(--input "$INPUT" --private-dir "$PRIVATE" --policy-root "$POLICY_ROOT" --models "$MODELS" --reps "$REPS"
        --warmup "$WARMUP" --seed "$SEED" --ort-threads "$ORT" --torch-threads "$TORCH" --faiss-threads "$FAISS")
POLICY_ROOT="$POLICY_ROOT" python -m unittest test_v2
python adaptive_run_v2.py "${common[@]}" --phase quality
mkdir -p "$PRIVATE"
STAGE=$(mktemp -d "$PRIVATE/stage.XXXXXX")
mkdir -p "$STAGE/results" "$STAGE/figures" "$STAGE/meta"
python analyze_paired_results.py "$PRIVATE" "$STAGE/results"
python simulate_random_routing.py "$PRIVATE" "$STAGE/results" --B "$B_SIM" --seed "$SEED"
python bootstrap_analysis.py "$PRIVATE" "$STAGE/results" --B "$B_BOOT" --perm "$B_PERM" --seed "$SEED"
python verify_results.py "$PRIVATE" "$STAGE" --input "$INPUT" --policy-root "$POLICY_ROOT" --quality-only
python adaptive_run_v2.py "${common[@]}" --phase latency
python analyze_latency.py "$PRIVATE" "$STAGE/results" --B "$B_BOOT" --seed "$SEED"
python make_outputs.py "$PRIVATE" "$STAGE/results" "$STAGE/figures"
python export_manifest.py "$PRIVATE" "$STAGE/results" "$STAGE/meta"
python verify_results.py "$PRIVATE" "$STAGE" --input "$INPUT" --policy-root "$POLICY_ROOT"
# publish only the verified files, by hash. Keep $STAGE and the receipt until --check passes; if this step is
# interrupted, resume it with exactly these inputs (do not rerun this script, which would build a new stage):
echo "RESUME_PUBLISH: python release.py \"$STAGE.verification.json\" \"$STAGE\" \"$here\""
cp "$PRIVATE/verification.json" "$STAGE.verification.json"
python release.py "$STAGE.verification.json" "$STAGE" "$here"
python release.py --check "$here"
echo "V2_PUBLISHED from $STAGE: review results/, figures/, benchmark_manifest.json, environment.json before committing"
