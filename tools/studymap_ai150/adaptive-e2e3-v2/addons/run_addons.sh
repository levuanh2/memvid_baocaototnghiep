#!/usr/bin/env bash
# Addon analyses after the v2 quality pass (does not change the approved runner or its run lock).
# Run after the quality pass and its analyses (STAGE is the stage dir run_all.sh made; POLICY_ROOT the integ checkout).
#   INPUT=/private/StudyMap_228_AI.json PRIVATE=/private/run-v2 STAGE=/private/run-v2/stage.XXXX POLICY_ROOT=/integ \
#     bash addons/run_addons.sh
# After the blind sheet is filled (labels stay private):
#   HUMAN_LABELS=/private/filled.csv ANNOTATOR_KIND=human ANNOTATORS=1 BLIND=yes bash addons/run_addons.sh
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
: "${INPUT:?}" "${PRIVATE:?}" "${STAGE:?}" "${POLICY_ROOT:?}"
B=${B_BOOT:-10000}; P=${B_PERM:-100000}; SEED=${SEED:-20261222}
umask 077
mkdir -p "$PRIVATE/addons"
SHEET=$PRIVATE/addons/sheet
OUT=$(mktemp -d "$PRIVATE/addons/out.XXXXXX")   # fresh every run, so nothing stale can be released
export PYTHONDONTWRITEBYTECODE=1
# 0. quality-only verification bound to the exact bytes of quality.jsonl (approved verifier, unchanged)
python "$here/verify_quality.py" "$PRIVATE" "$STAGE" --input "$INPUT" --policy-root "$POLICY_ROOT" > "$PRIVATE/addons/verify_quality.log"
tail -1 "$PRIVATE/addons/verify_quality.log"
# 1. field inventory (metadata only); the full report stays private, the safe summary goes with the aggregates
python -I "$here/inspect_input_fields.py" "$INPUT" "$PRIVATE/addons/input_fields.json" > /dev/null
python -I - "$PRIVATE/addons/input_fields.json" "$OUT/input_fields_summary.json" <<'PY'
import json, sys
r = json.load(open(sys.argv[1]))
safe = dict(input_sha256=r['input_sha256'], test_rows=r['test_rows'], field_names=sorted(r['fields']),
            candidate_intent_fields=r['candidate_intent_fields'], verdict=r['verdict'],
            independent_intent_label_verified=r['independent_intent_label_verified'],
            primary_role=r['fields'].get('primary', {}).get('role'))
json.dump(safe, open(sys.argv[2], 'w'), indent=1, sort_keys=True)
print(json.dumps(safe))
PY
# 2. blind labelling sheet (private, unfilled)
[ -f "$SHEET/intent_label_mapping.json" ] || python -I "$here/make_intent_sheet.py" "$INPUT" "$SHEET"
# 3. router-reason split (uncertain_intent vs recognised rules), optional labelled split
mode=no-human
extra=()
if [ -n "${HUMAN_LABELS:-}" ]; then
  : "${ANNOTATOR_KIND:?}" "${ANNOTATORS:?}" "${BLIND:?}"
  mode=human
  extra=(--human-labels "$HUMAN_LABELS" --mapping "$SHEET/intent_label_mapping.json"
         --annotator-kind "$ANNOTATOR_KIND" --annotators "$ANNOTATORS" --blind "$BLIND")
fi
python "$here/rule_subgroups.py" "$PRIVATE" "$OUT" --input "$INPUT" --B "$B" --perm "$P" --seed "$SEED" "${extra[@]}"
# 4. exact-set, schema, binding and text check; writes addons_receipt.json last
python "$here/check_release.py" "$INPUT" "$OUT" --mode "$mode" --private "$PRIVATE"
echo "ADDONS_DONE: aggregates in $OUT (checked, $mode), sheet in $SHEET (private, do not commit)"
