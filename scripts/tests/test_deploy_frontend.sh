#!/usr/bin/env bash
# No network. scripts/deploy_frontend.sh against a curl shim (V9.6, D17).
# Set MEMVID_TEST_ROOT to test a mutated temporary copy.
set -euo pipefail

ROOT="${MEMVID_TEST_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/bin"
SHA="0123456789abcdef0123456789abcdef01234567"
OTHER="fedcba9876543210fedcba9876543210fedcba98"
HOOK="https://api.render.example/deploy/srv-test?key=SECRETKEY123"
OUT="$TMP/out.log"

# curl shim: GET returns $FAKE_HEALTH (or fails if FAKE_HEALTH_FAIL=1); POST logs the URL and
# answers $FAKE_HOOK_CODE.
cat > "$TMP/bin/curl" <<'SHIM'
#!/usr/bin/env bash
for a in "$@"; do
  if [ "$a" = "POST" ]; then
    printf '%s\n' "${@: -1}" >> "$CURL_LOG"
    printf '%s' "${FAKE_HOOK_CODE:-202}"
    exit 0
  fi
done
[ "${FAKE_HEALTH_FAIL:-0}" = 1 ] && exit 22
if [ -n "${FAKE_REVISIONS:-}" ]; then        # one revision per call, last one repeats
  n=$(( $(cat "$CURL_LOG.n" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$CURL_LOG.n"
  set -- $FAKE_REVISIONS; [ "$n" -gt "$#" ] && n=$#
  printf '{"status":"ok","revision":"%s"}' "${!n}"; exit 0
fi
printf '%s' "$FAKE_HEALTH"
SHIM
chmod +x "$TMP/bin/curl"

fail() { printf 'FAIL: %s\n' "$*" >&2; cat "$OUT" >&2 || true; exit 1; }
pass() { printf 'PASS: %s\n' "$*"; }

run() {  # run <expected-exit> [VAR=value ...]
  local expected="$1"; shift
  : > "$TMP/curl.log"
  set +e
  env PATH="$TMP/bin:$PATH" CURL_LOG="$TMP/curl.log" HEALTH_TRIES=3 HEALTH_SLEEP=0 \
      DEPLOY_SHA="$SHA" RENDER_WEB_DEPLOY_HOOK="$HOOK" \
      FAKE_HEALTH="{\"status\":\"ok\",\"revision\":\"$SHA\"}" "$@" \
      bash "$ROOT/scripts/deploy_frontend.sh" > "$OUT" 2>&1
  local got=$?
  set -e
  [ "$got" -eq "$expected" ] || fail "expected exit $expected, got $got ($*)"
  if grep -q "SECRETKEY123" "$OUT"; then fail "hook key printed ($*)"; fi
}
hook_calls() { wc -l < "$TMP/curl.log" | tr -d ' '; }

run 0
[ "$(hook_calls)" = 1 ] || fail "success must call the hook once"
grep -qx "${HOOK}&ref=${SHA}" "$TMP/curl.log" || fail "hook must pin ref=$SHA"
pass "backend serves the SHA: hook called once with ref pinned"

run 0 RENDER_WEB_DEPLOY_HOOK="https://api.render.example/deploy/srv-test"
grep -qx "https://api.render.example/deploy/srv-test?ref=${SHA}" "$TMP/curl.log" || fail "hook without query string must get ?ref="
pass "hook URL without a query string"

rm -f "$TMP/curl.log.n"
run 0 FAKE_REVISIONS="$OTHER $OTHER $SHA"
[ "$(hook_calls)" = 1 ] || fail "frontend must deploy once the backend reaches the SHA"
pass "backend still starting (old revision twice): waits, then deploys"

run 66 FAKE_HEALTH="{\"status\":\"ok\",\"revision\":\"$OTHER\"}"
[ "$(hook_calls)" = 0 ] || fail "wrong backend revision must not deploy the frontend"
pass "backend still on another revision (migration/gate refused or superseded): no frontend"

run 66 FAKE_HEALTH="{\"status\":\"degraded\",\"revision\":\"$SHA\"}"
[ "$(hook_calls)" = 0 ] || fail "unhealthy backend must not deploy the frontend"
pass "backend reports the SHA but is not ok: no frontend"

run 66 FAKE_HEALTH_FAIL=1
[ "$(hook_calls)" = 0 ] || fail "unreachable backend must not deploy the frontend"
pass "backend health unreachable: no frontend"

run 66 FAKE_HEALTH="{\"status\":\"ok\",\"revision\":\"${SHA}ff\"}"
[ "$(hook_calls)" = 0 ] || fail "a revision with the SHA as a prefix must not match"
pass "revision prefix is not a match"

run 65 RENDER_WEB_DEPLOY_HOOK=
[ "$(hook_calls)" = 0 ] || fail "no hook configured"
pass "missing hook secret fails loudly"

run 64 DEPLOY_SHA="${SHA:0:7}"
[ "$(hook_calls)" = 0 ] || fail "short SHA must be refused"
run 64 DEPLOY_SHA="main"
pass "only a full commit id is accepted"

run 67 FAKE_HOOK_CODE=500
pass "hook HTTP 500 makes the job fail"
run 67 FAKE_HOOK_CODE=000
pass "hook unreachable makes the job fail"

echo "deploy_frontend: all scenarios passed"
