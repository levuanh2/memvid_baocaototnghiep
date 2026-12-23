#!/usr/bin/env bash
# Pipeline smoke on SYNTHETIC data with the real pinned models (6 queries, 1 repetition).
# Checks that models load, stages match the v1 functions and checkpoints resume. Never report these rows.
#   MODELS=/private/models POLICY_ROOT=/path/to/integ bash smoke.sh
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
: "${MODELS:?}" "${POLICY_ROOT:?}"
umask 077
tmp=$(mktemp -d)
export PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 TOKENIZERS_PARALLELISM=false
cd "$here"
python make_synthetic_input.py "$tmp/SYNTHETIC.json"
for pass in 1 2; do  # second pass must resume and add nothing
  python adaptive_run_v2.py --synthetic --input "$tmp/SYNTHETIC.json" --private-dir "$tmp/run" --policy-root "$POLICY_ROOT" \
    --models "$MODELS" --phase all --limit 6 --reps 1 --warmup 1 \
    --ort-threads "${ORT_THREADS:-6}" --torch-threads "${TORCH_THREADS:-6}" --faiss-threads "${FAISS_THREADS:-1}"
done
python - "$tmp/run" <<'PY'
import json, sys, pathlib
d = pathlib.Path(sys.argv[1])
q = [json.loads(l) for l in (d / 'quality.jsonl').open()]
l = [json.loads(l) for l in (d / 'latency.jsonl').open()]
assert len(q) == 18 and len(l) == 18, (len(q), len(l))
assert all(r['synthetic'] and r['success'] for r in q + l)
assert all(r['reranking_ms'] > 1 for r in q if r['reranker_invoked'])
print('SMOKE_OK', {k: round(sum(r[k] or 0 for r in l) / len(l), 1) for k in ('embedding_ms', 'reranking_ms', 'total_latency_ms')})
PY
echo "synthetic run kept in $tmp (delete when done)"
