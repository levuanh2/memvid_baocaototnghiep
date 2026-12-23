#!/usr/bin/env bash
# Synthetic receipts for the guard-mutation classifier and receipt export (Personal Dot 6487911918,
# Dot Business 8011302860). No deploy script runs: each case writes a fake harness log and status.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/tests/_guard_mutation_lib.sh
. "$ROOT/scripts/tests/_guard_mutation_lib.sh"
WORK="$(mktemp -d)"
trap 'chmod -R u+w "$WORK" 2>/dev/null; rm -rf "$WORK"' EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
pass() { printf 'PASS: %s\n' "$*"; }

CONTROL_PASS='All deploy pinning scenarios passed.'
setup() { # fresh pool: one passing control, an expectation table for mutant "m"
  TMP="$WORK/pool$((++POOL))"; mkdir -p "$TMP/control-1"
  printf 'PASS: scenario one\nPASS: scenario two\nPASS: scenario three\n%s\n' "$CONTROL_PASS" >"$TMP/control-1/result.log"
  echo 0 >"$TMP/control-1/status"
  MUT_EXPECTED="$TMP/expected.tsv"
  printf '# test table\nm\t1\texpected exit 1, got 0: base_env bash <tmp>/server/scripts/deploy.sh <sha>\n' >"$MUT_EXPECTED"
  MUT_NAMES=(control-1 m); MUT_DONE=(); MUT_LOG_DIR=''; MUT_CAUGHT=0; MUT_CONTROLS=0
}
POOL=0
mutant() { # mutant <status> <log text>
  mkdir -p "$TMP/m"; printf '%s\n' "$1" >"$TMP/m/status"; printf '%b' "$2" >"$TMP/m/result.log"
}
INTENDED='PASS: scenario one\nFAIL: expected exit 1, got 0: base_env bash /tmp/tmp.Ab12Cd/server/scripts/deploy.sh 0123456789abcdef0123456789abcdef01234567\n'
verdict() { classify_mutant m "$TMP/control-1/result.log" | cut -f1; }
expect_verdict() { # expect_verdict <want> <label>
  local got; got="$(verdict)"
  [ "$got" = "$1" ] || fail "$2: classified $got, expected $1 ($(classify_mutant m "$TMP/control-1/result.log" | cut -f2))"
  pass "$2: $1"
}
expect_finish() { # expect_finish <0|1> <label>
  local rc=0; ( finish_mutations "$CONTROL_PASS" ) >"$TMP/finish.out" 2>&1 || rc=$?
  { [ "$1" = 0 ] && [ "$rc" = 0 ]; } || { [ "$1" = 1 ] && [ "$rc" != 0 ]; } \
    || { cat "$TMP/finish.out" >&2; fail "$2: finish_mutations returned $rc"; }
  pass "$2: finish_mutations $( [ "$rc" = 0 ] && echo accepts || echo refuses )"
}

setup; mutant 1 "$INTENDED"; expect_verdict caught 'intended assertion in the reviewed scenario'; expect_finish 0 'intended detection and passing control'
setup; mutant 1 "${INTENDED}bash: line 3: jq: command not found\n"; expect_verdict inconclusive 'infrastructure marker beside the assertion'
setup; mutant 1 'PASS: scenario one\nsomething went wrong\n'; expect_verdict inconclusive 'exit 1 with no named FAIL'
setup; mutant 0 'PASS: scenario one\nPASS: scenario two\n'; expect_verdict escaped 'harness passed'; expect_finish 1 'escape'
setup; mutant 127 "$INTENDED"; expect_verdict inconclusive 'exit status other than 1'
setup; rm -rf "$TMP/m"; expect_verdict inconclusive 'no recorded result'
# Personal Dot's two red controls.
setup; mutant 1 'PASS: scenario one\nFAIL: missing ledger entry 0123456789abcdef0123456789abcdef01234567 deploy\n'
expect_verdict inconclusive 'unrelated named FAIL in the reviewed scenario'; expect_finish 1 'unrelated named FAIL'
setup; mutant 1 'PASS: scenario one\nPASS: scenario two\nFAIL: expected exit 1, got 0: base_env bash /tmp/tmp.Zz/server/scripts/deploy.sh 0123456789abcdef0123456789abcdef01234567\n'
expect_verdict inconclusive 'reviewed assertion text in another scenario'
setup; mutant 1 'PASS: scenario other\nFAIL: expected exit 1, got 0: base_env bash /tmp/tmp.Zz/server/scripts/deploy.sh 0123456789abcdef0123456789abcdef01234567\n'
expect_verdict inconclusive 'passing scenarios differ from the control'
setup; printf 'm\t1\tother\n' >>"$MUT_EXPECTED"; mutant 1 "$INTENDED"; expect_verdict inconclusive 'two reviewed expectations for one mutant'
setup; : >"$MUT_EXPECTED"; mutant 1 "$INTENDED"; expect_verdict inconclusive 'no reviewed expectation'
setup; echo 3 >"$TMP/control-1/status"; mutant 1 "$INTENDED"; expect_finish 1 'control that did not pass'

# Receipt export.
setup; mutant 1 "$INTENDED"; MUT_LOG_DIR="$TMP/logs"; expect_finish 0 'export of every receipt'
setup; mutant 1 "$INTENDED"; MUT_LOG_DIR="$TMP/logs"; ( finish_mutations "$CONTROL_PASS" >/dev/null 2>&1 ) || fail 'export run failed'
[ "$(find "$TMP/logs" -name '*.log' | wc -l)" = 2 ] && cmp -s "$TMP/m/result.log" "$TMP/logs/m.log" || fail 'exported receipts incomplete'
pass 'export writes one identical log per copy'
setup; mutant 1 "$INTENDED"; printf 'a file\n' >"$TMP/blocker"; MUT_LOG_DIR="$TMP/blocker/logs"; expect_finish 1 'unavailable export destination'
setup; mutant 1 "$INTENDED"; mkdir -p "$TMP/ro"; chmod a-w "$TMP/ro"; MUT_LOG_DIR="$TMP/ro"
if [ "$(id -u)" != 0 ]; then expect_finish 1 'read-only export destination'; else pass 'read-only export destination: skipped as root'; fi
chmod u+w "$TMP/ro"
setup; mutant 1 "$INTENDED"; MUT_LOG_DIR="$TMP/logs"; mkdir -p "$TMP/logs"; : >"$TMP/logs/m.log"; expect_finish 1 'receipt already present'
setup; mutant 1 "$INTENDED"; MUT_NAMES=(control-1 m m); expect_finish 1 'duplicate copy names'

# Final inventory: rows and copies must match one to one, and so must exported receipts.
setup; mutant 1 "$INTENDED"; MUT_LOG_DIR="$TMP/logs"
finish_mutations "$CONTROL_PASS" >/dev/null 2>&1 || fail 'finish before inventory failed'
final_inventory >/dev/null || fail 'complete inventory refused'
pass 'complete inventory accepted'
printf 'stale\t0\tx\n' >>"$MUT_EXPECTED"; final_inventory >/dev/null 2>&1 && fail 'stale reviewed row accepted'
pass 'reviewed row with no mutation refused'
sed -i '/^stale/d' "$MUT_EXPECTED"; rm "$TMP/logs/m.log"; final_inventory >/dev/null 2>&1 && fail 'missing receipt accepted'
pass 'missing exported receipt refused'

printf 'All guard-mutation classifier scenarios passed.\n'
