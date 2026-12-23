#!/usr/bin/env bash
# Classifier and receipt export for test_deploy_guard_mutations.sh, sourced by it and by
# test_guard_mutation_classifier.sh. Callers set TMP (one directory per copy, holding status and
# result.log), MUT_NAMES, MUT_LOG_DIR (empty: no export) and MUT_EXPECTED (the reviewed table).
#
# A mutant is caught only when all of these hold: the harness exited 1; its first FAIL line came
# from its own fail(); no infrastructure marker is in the log; its passing scenarios are exactly
# the first K of an unmutated control's from the same pool, K being the reviewed count for that
# mutant; and its first failing assertion, normalised, is the reviewed one. Any other outcome is
# escaped or inconclusive, never a detection.

normalize_assertion() { # temp paths and 40-hex commit ids vary per run
  sed -E -e 's#(/[^[:space:]"'"'"']*)?/tmp\.[A-Za-z0-9]+#<tmp>#g' -e 's/\b[0-9a-f]{40}\b/<sha>/g' -e 's/[[:space:]]+$//'
}

inconclusive_marker() { # a line that shows the run broke for a reason other than an assertion
  grep -E -m1 'command not found|No such file or directory|Killed|Cannot allocate memory|No space left on device|Resource temporarily unavailable|Too many open files' "$1" || true
}

passes_of() { grep '^PASS: ' "$1" 2>/dev/null || true; }

expected_row() { # expected_row <name>: "K<TAB>assertion", empty when not reviewed
  awk -F'\t' -v n="$1" '$1 == n { print $2 "\t" $3; c++ } END { exit c > 1 }' "$MUT_EXPECTED"
}

# classify_mutant <name> <control log>: prints "caught|escaped|inconclusive<TAB>detail"
classify_mutant() {
  local name="$1" ref="$2" copy="$TMP/$1" status first odd row k want got n
  status="$(cat "$copy/status" 2>/dev/null || echo missing)"
  if [ "$status" = 0 ]; then printf 'escaped\tthe harness passed\n'; return; fi
  if [ "$status" = missing ]; then printf 'inconclusive\tno result recorded\n'; return; fi
  if [ "$status" != 1 ]; then printf 'inconclusive\texit %s, not an assertion\n' "$status"; return; fi
  first="$(grep -m1 '^FAIL: ' "$copy/result.log" 2>/dev/null || true)"
  [ -n "$first" ] || { printf 'inconclusive\texit 1 without a FAIL line\n'; return; }
  odd="$(inconclusive_marker "$copy/result.log")"
  [ -z "$odd" ] || { printf 'inconclusive\tinfrastructure marker: %s\n' "$odd"; return; }
  row="$(expected_row "$name")" || { printf 'inconclusive\tmore than one reviewed expectation\n'; return; }
  [ -n "$row" ] || { printf 'inconclusive\tno reviewed expectation\n'; return; }
  k="${row%%$'\t'*}"; want="${row#*$'\t'}"
  n="$(passes_of "$copy/result.log" | wc -l)"
  if [ "$n" != "$k" ] || [ "$(passes_of "$copy/result.log")" != "$(passes_of "$ref" | head -n "$k")" ]; then
    printf 'inconclusive\tunrelated failure: failed after %s passing scenarios, expected %s\n' "$n" "$k"; return
  fi
  got="$(printf '%s\n' "${first#FAIL: }" | normalize_assertion)"
  if [ "$got" != "$want" ]; then
    printf 'inconclusive\tunrelated failure: %s (expected %s)\n' "$got" "$want"; return
  fi
  printf 'caught\tscenario %s: %s\n' "$((k + 1))" "$(passes_of "$ref" | sed -n "$((k + 1))p" | cut -c7-)"
}

export_receipts() { # copy every copy's log to MUT_LOG_DIR; any failure or mismatch is fatal
  local name
  [ -n "$MUT_LOG_DIR" ] || return 0
  mkdir -p "$MUT_LOG_DIR" || { printf 'FAIL: cannot create %s\n' "$MUT_LOG_DIR" >&2; return 1; }
  for name in "${MUT_NAMES[@]}"; do
    if [ -e "$MUT_LOG_DIR/$name.log" ]; then
      printf 'FAIL: receipt %s already exported\n' "$name" >&2; return 1
    fi
    if ! cp "$TMP/$name/result.log" "$MUT_LOG_DIR/$name.log" || ! cmp -s "$TMP/$name/result.log" "$MUT_LOG_DIR/$name.log"; then
      printf 'FAIL: could not export the log of %s\n' "$name" >&2; return 1
    fi
  done
}

finish_mutations() { # finish_mutations <pass line of the unmutated harness>
  local name verdict detail dup ref='' bad=0 caught=0 controls=0
  wait
  dup="$(printf '%s\n' "${MUT_NAMES[@]}" "${MUT_DONE[@]}" | sort | uniq -d)"
  [ -z "$dup" ] || { printf 'FAIL: duplicate copy names: %s\n' "$dup" >&2; return 1; }
  for name in "${MUT_NAMES[@]}"; do
    case "$name" in control-*) ;; *) continue ;; esac
    if [ "$(cat "$TMP/$name/status" 2>/dev/null)" = 0 ] && grep -qxF "$1" "$TMP/$name/result.log"; then
      if [ -z "$ref" ]; then ref="$TMP/$name/result.log"
      elif [ "$(passes_of "$TMP/$name/result.log")" != "$(passes_of "$ref")" ]; then
        printf 'FAIL: control %s passed different scenarios than the first control\n' "$name" >&2; bad=1; continue
      fi
      controls=$((controls + 1))
      printf 'PASS: control %-34s unmutated harness passed under the same load\n' "$name"
    else
      printf 'FAIL: control %s (unmutated) did not pass: exit %s\n' "$name" "$(cat "$TMP/$name/status" 2>/dev/null || echo missing)" >&2
      bad=1
    fi
  done
  [ -n "$ref" ] || { printf 'FAIL: no unmutated control passed\n' >&2; return 1; }
  for name in "${MUT_NAMES[@]}"; do
    case "$name" in control-*) continue ;; esac
    IFS=$'\t' read -r verdict detail < <(classify_mutant "$name" "$ref")
    if [ "$verdict" = caught ]; then
      caught=$((caught + 1))
      printf 'PASS: mutation %-34s caught in %s\n' "$name" "$detail"
    else
      printf 'FAIL: mutation %s %s: %s\n' "$name" "$verdict" "$detail" >&2
      bad=1
    fi
    if [ -n "${MUT_RECORD_EXPECTED:-}" ] && grep -q '^FAIL: ' "$TMP/$name/result.log"; then
      printf 'EXPECTED\t%s\t%s\t%s\n' "$name" "$(passes_of "$TMP/$name/result.log" | wc -l)" \
        "$(grep -m1 '^FAIL: ' "$TMP/$name/result.log" | cut -c7- | normalize_assertion)"
    fi
  done
  export_receipts || bad=1
  [ "$bad" = 0 ] || return 1
  printf 'caught %s mutations, %s unmutated controls passed\n' "$caught" "$controls"
  MUT_CAUGHT=$((${MUT_CAUGHT:-0} + caught)); MUT_CONTROLS=$((${MUT_CONTROLS:-0} + controls))
  MUT_DONE+=("${MUT_NAMES[@]}")
  MUT_NAMES=()
}

final_inventory() { # every reviewed row used exactly once; every copy's log exported once
  local rows used files
  rows="$(grep -v '^#' "$MUT_EXPECTED" | cut -f1 | sort)"
  used="$(printf '%s\n' "${MUT_DONE[@]}" | grep -v '^control-' | sort)"
  if [ "$rows" != "$used" ]; then
    printf 'FAIL: reviewed expectations and mutations run differ:\n%s\n' "$(diff <(printf '%s\n' "$rows") <(printf '%s\n' "$used"))" >&2
    return 1
  fi
  if [ -n "$MUT_LOG_DIR" ]; then
    files="$(find "$MUT_LOG_DIR" -maxdepth 1 -type f -name '*.log' | wc -l)"
    if [ "$files" != "${#MUT_DONE[@]}" ]; then
      printf 'FAIL: %s receipts exported, %s copies ran\n' "$files" "${#MUT_DONE[@]}" >&2; return 1
    fi
    printf 'exported %s receipts to %s\n' "$files" "$MUT_LOG_DIR"
  fi
}
