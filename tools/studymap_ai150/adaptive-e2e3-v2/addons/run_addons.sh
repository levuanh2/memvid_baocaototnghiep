#!/usr/bin/env bash
# Addon analyses after the v2 quality pass (does not change the approved runner or its run lock).
#   INPUT=/private/StudyMap_228_AI.json PRIVATE=/private/run-v2 bash addons/run_addons.sh
# Optional after the blind labelling sheet is filled: HUMAN_LABELS=/private/filled.csv bash addons/run_addons.sh
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
: "${INPUT:?}" "${PRIVATE:?}"
B=${B_BOOT:-10000}; P=${B_PERM:-100000}; SEED=${SEED:-20261222}
OUT=${OUT:-$PRIVATE/addons/out}
SHEET=$PRIVATE/addons/sheet
umask 077
mkdir -p "$OUT" "$SHEET"
export PYTHONDONTWRITEBYTECODE=1
# 1. field inventory (metadata only); the full report stays private, the safe summary is the verdict
python -I "$here/inspect_input_fields.py" "$INPUT" "$PRIVATE/addons/input_fields.json" > /dev/null
python -I - "$PRIVATE/addons/input_fields.json" "$OUT/input_fields_summary.json" <<'PY'
import json, sys
r = json.load(open(sys.argv[1]))
safe = dict(input_sha256=r['input_sha256'], test_rows=r['test_rows'], field_names=sorted(r['fields']),
            candidate_intent_fields=r['candidate_intent_fields'], verdict=r['verdict'],
            primary_role=r['fields'].get('primary', {}).get('role'))
json.dump(safe, open(sys.argv[2], 'w'), indent=1, sort_keys=True)
print(json.dumps(safe))
PY
# 2. blind labelling sheet (private)
[ -f "$SHEET/intent_label_mapping_only.json" ] || python -I "$here/make_intent_sheet.py" "$INPUT" "$SHEET"
# 3. uncertain_intent vs recognised-rule split, optional human intent
extra=()
if [ -n "${HUMAN_LABELS:-}" ]; then extra=(--human-labels "$HUMAN_LABELS" --mapping "$SHEET/intent_label_mapping_only.json"); fi
python "$here/rule_subgroups.py" "$PRIVATE" "$OUT" --B "$B" --perm "$P" --seed "$SEED" "${extra[@]}"
# 4. release check of the aggregates
python "$here/check_release.py" "$INPUT" "$OUT"
echo "ADDONS_DONE: aggregates in $OUT (checked), sheet in $SHEET (private, do not commit)"
