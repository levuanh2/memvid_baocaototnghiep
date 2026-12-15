#!/usr/bin/env bash
# No network or real Docker. Exercises the production scripts against local Git
# repos and command shims. Set MEMVID_TEST_ROOT to test a mutated temporary copy.
set -euo pipefail

ROOT="${MEMVID_TEST_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
ORIGIN="$TMP/example/studymap.git"
SOURCE="$TMP/source"
SERVER="$TMP/server"
SHIM_DIR="$TMP/bin"
DOCKER_LOG="$TMP/docker.log"
OUTPUT="$TMP/output.log"
ENV_FILE="$TMP/deploy.env"
MIGRATION_ENV_FILE="$TMP/migration.env"
DATA_DIR="$TMP/data"
BACKUP_DIR="$TMP/backups"
LOCK_FILE="$TMP/deploy.lock"
LEDGER_FILE="$TMP/deployments.log"
HOOK_MARKER="$TMP/hook.done"
CURL_LOG="$TMP/curl.log"
IMAGE_LOG="$TMP/image.log"

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
pass() { printf 'PASS: %s\n' "$*"; }

expect_status() {
  local expected="$1"; shift
  local actual
  set +e
  "$@" >"$OUTPUT" 2>&1
  actual=$?
  set -e
  if [ "$actual" -ne "$expected" ]; then
    cat "$OUTPUT" >&2
    fail "expected exit $expected, got $actual: $*"
  fi
}

assert_head() {
  local expected="$1" actual
  actual="$(git -C "$SERVER" rev-parse HEAD)"
  [ "$actual" = "$expected" ] || fail "HEAD $actual != $expected"
}

assert_called() {
  grep -Eq "$1" "$DOCKER_LOG" || { cat "$DOCKER_LOG" >&2; fail "missing docker call: $1"; }
}

assert_not_called() {
  if grep -Eq "$1" "$DOCKER_LOG"; then
    cat "$DOCKER_LOG" >&2
    fail "unexpected docker call: $1"
  fi
}

assert_ledger() {
  local sha="$1" action="$2"
  awk -v sha="$sha" -v action="$action" '$2 == sha && $3 == action { found=1 } END { exit !found }' "$LEDGER_FILE" \
    || { cat "$LEDGER_FILE" >&2; fail "missing ledger entry $sha $action"; }
}

base_env() {
  env PATH="$SHIM_DIR:$PATH" DOCKER_LOG="$DOCKER_LOG" CURL_LOG="$CURL_LOG" \
    CI_SUCCESS_SHAS="${CI_SUCCESS_SHAS-${A_SHA:-} ${B_SHA:-} ${C_SHA:-}}" CI_MODE="${CI_MODE:-}" \
    MEMVID_BREAK_GLASS_REASON="${MEMVID_BREAK_GLASS_REASON-harness-incident}" \
    MEMVID_ENV_FILE="$ENV_FILE" MEMVID_MIGRATION_ENV_FILE="$MIGRATION_ENV_FILE" MEMVID_DATA_DIR="$DATA_DIR" MEMVID_BACKUP_DIR="$BACKUP_DIR" \
    MEMVID_LOCK_FILE="$LOCK_FILE" MEMVID_DEPLOY_LEDGER="$LEDGER_FILE" \
    MEMVID_HEALTH_TIMEOUT_SEC=1 MEMVID_HEALTH_POLL_SEC=1 \
    TEST_SOURCE="$SOURCE" TEST_SERVER="$SERVER" TEST_ORIGIN="$ORIGIN" \
    TEST_HOOK_PHASE="${TEST_HOOK_PHASE:-}" TEST_HOOK_ACTION="${TEST_HOOK_ACTION:-}" \
    TEST_HOOK_MARKER="$HOOK_MARKER" TEST_MOVE_SHA="${TEST_MOVE_SHA:-}" \
    TEST_FAIL_PHASE="${TEST_FAIL_PHASE:-}" TEST_FAIL_CODE="${TEST_FAIL_CODE:-75}" \
    TEST_PREFLIGHT_OUTPUT="${TEST_PREFLIGHT_OUTPUT-archive_schema=0 history_topics=0 guard=0}" \
    TEST_PREFLIGHT_CODE="${TEST_PREFLIGHT_CODE:-0}" TEST_GATE_CODE="${TEST_GATE_CODE:-0}" \
    TEST_IMAGE_LOG="$IMAGE_LOG" TEST_PULL_CODE="${TEST_PULL_CODE:-0}" TEST_IMAGE_REVISION="${TEST_IMAGE_REVISION:-}" \
    TEST_REVISION_FOR="${TEST_REVISION_FOR:-}" TEST_PULL_FAIL_REF="${TEST_PULL_FAIL_REF:-}" \
    TEST_RUN_BACKEND="${TEST_RUN_BACKEND:-}" TEST_RUN_WORKER="${TEST_RUN_WORKER:-}" \
    TEST_RUN_BACKEND_STATE="${TEST_RUN_BACKEND_STATE:-}" TEST_RUN_WORKER_STATE="${TEST_RUN_WORKER_STATE:-}" "$@"
}

reset_controls() {
  : >"$DOCKER_LOG"
  rm -f "$HOOK_MARKER"
  : >"$CURL_LOG"
  : >"$IMAGE_LOG"
  unset TEST_PULL_CODE TEST_IMAGE_REVISION TEST_REVISION_FOR TEST_PULL_FAIL_REF \
    TEST_RUN_BACKEND TEST_RUN_WORKER TEST_RUN_BACKEND_STATE TEST_RUN_WORKER_STATE
  unset CI_SUCCESS_SHAS CI_MODE TEST_HOOK_PHASE TEST_HOOK_ACTION TEST_MOVE_SHA TEST_FAIL_PHASE TEST_FAIL_CODE \
    TEST_PREFLIGHT_OUTPUT TEST_PREFLIGHT_CODE TEST_GATE_CODE
}

run_deploy() {
  local expected="$1" sha="${2-}"
  if [ -n "$sha" ]; then
    expect_status "$expected" base_env bash "$SERVER/scripts/deploy.sh" "$sha"
  else
    expect_status "$expected" base_env bash "$SERVER/scripts/deploy.sh"
  fi
}

run_remote() {
  local expected="$1" sha="$2"
  expect_status "$expected" base_env env MEMVID_REMOTE_REPO_ROOT="$SERVER" \
    bash -s -- "$sha" <"$ROOT/scripts/deploy_remote.sh"
}

run_rollback() {
  local expected="$1" sha="$2"
  expect_status "$expected" base_env bash "$SERVER/scripts/rollback.sh" "$sha"
}

gate_expect() {
  local expected_status="$1" expected_decision="$2"; shift 2
  local result status
  set +e
  result="$(env RUN_SHA="$B_SHA" RUN_CONCLUSION=success RUN_EVENT=push RUN_BRANCH=main \
    RUN_REPO=example/studymap RUN_HEAD_REPO=example/studymap \
    RUN_WORKFLOW_PATH=.github/workflows/ci.yml EXPECTED_REPO=example/studymap \
    REMOTE_MAIN_SHA="$B_SHA" "$@" bash "$ROOT/scripts/deploy_gate.sh")"
  status=$?
  set -e
  [ "$status" -eq "$expected_status" ] || fail "gate exit $status != $expected_status ($result)"
  [[ "$result" == "decision=${expected_decision} reason="* ]] || fail "unexpected gate output: $result"
}

mkdir -p "$ORIGIN" "$SOURCE" "$SHIM_DIR" "$DATA_DIR" "$BACKUP_DIR"
git init --bare "$ORIGIN" >/dev/null
git init "$SOURCE" >/dev/null
git -C "$SOURCE" config user.name "Deploy Test"
git -C "$SOURCE" config user.email "deploy-test@example.test"
cp -R "$ROOT/scripts" "$SOURCE/scripts"
mkdir -p "$SOURCE/BE"
cp "$ROOT/docker-compose.prod.yml" "$SOURCE/docker-compose.prod.yml"
printf '*.sh text eol=lf\n' >"$SOURCE/.gitattributes"
printf '*.so\n' >"$SOURCE/.gitignore"
printf 'OLD\n' >"$SOURCE/revision.txt"
printf 'tracked\n' >"$SOURCE/BE/tracked.txt"
git -C "$SOURCE" add .
git -C "$SOURCE" commit -m OLD >/dev/null
OLD_SHA="$(git -C "$SOURCE" rev-parse HEAD)"
printf 'A\n' >"$SOURCE/revision.txt"
git -C "$SOURCE" add revision.txt
git -C "$SOURCE" commit -m A >/dev/null
git -C "$SOURCE" branch -M main
git -C "$SOURCE" remote add origin "$ORIGIN"
git -C "$SOURCE" push -u origin main >/dev/null
A_SHA="$(git -C "$SOURCE" rev-parse HEAD)"
git --git-dir="$ORIGIN" symbolic-ref HEAD refs/heads/main
git clone "$ORIGIN" "$SERVER" >/dev/null

cat >"$SHIM_DIR/curl" <<'SHIM'
#!/usr/bin/env bash
# Models GitHub's workflow-runs API: total_count is 1 only for the EXACT
# provenance query (ci.yml, head_sha, main, push, success) of a SHA listed in
# CI_SUCCESS_SHAS; any missing or altered filter gets 0, like the real filter.
url=""
for arg in "$@"; do case "$arg" in https://api.github.com/*) url="$arg" ;; esac; done
printf '%s\n' "$url" >>"$CURL_LOG"
case "${CI_MODE:-}" in
  curl-fail) exit 22 ;;
  bad-json) printf 'not json'; exit 0 ;;
  no-count) printf '{"workflow_runs":[]}'; exit 0 ;;
  string-count) printf '{"total_count":"1"}'; exit 0 ;;
esac
count=0
for sha in ${CI_SUCCESS_SHAS:-}; do
  [ "$url" = "https://api.github.com/repos/example/studymap/actions/workflows/ci.yml/runs?head_sha=${sha}&branch=main&event=push&status=success&per_page=1" ] && count=1
done
printf '{"total_count":%s,"workflow_runs":[]}' "$count"
SHIM
chmod +x "$SHIM_DIR/curl"

cat >"$SHIM_DIR/docker" <<'SHIM'
#!/usr/bin/env bash
printf 'sha=%s mig=%s args=%s\n' "${APP_BUILD_SHA:-unset}" "${MIGRATION_DATABASE_URL:+set}" "$*" >>"$DOCKER_LOG"
# Which image compose would run (MEMVID_BACKEND_IMAGE, set only by use_release_image).
printf 'img=%s args=%s\n' "${MEMVID_BACKEND_IMAGE:-}" "$*" >>"$TEST_IMAGE_LOG"
args="$*"
phase=""
[[ "$args" =~ compose.*build$ ]] && phase=build
[[ "$args" =~ compose.*run.*scripts.run_migrations ]] && phase=migration
[[ "$args" =~ compose.*run.*scripts.verify_db_schema ]] && phase=verify
[[ "$args" =~ compose.*up\ -d$ ]] && phase=up
[[ "$args" =~ compose.*up\ -d\ --no-build$ ]] && phase=up
# A registry pull of a release image, and the revision label it carries.
if [ "${1:-}" = pull ]; then
  [ -n "${TEST_PULL_FAIL_REF:-}" ] && [ "${2:-}" = "$TEST_PULL_FAIL_REF" ] && exit 1
  exit "${TEST_PULL_CODE:-0}"
fi
if [ "${1:-}" = image ] && [ "${2:-}" = inspect ]; then
  case "$args" in
    *.Id*) printf '%s\n' "${TEST_IMAGE_ID:-sha256:$(printf 'a%.0s' $(seq 64))}" ;;
    *)
      # TEST_REVISION_FOR="<ref>=<sha> ..." gives each ref its own label; else TEST_IMAGE_REVISION.
      rev="${TEST_IMAGE_REVISION:-}"
      for pair in ${TEST_REVISION_FOR:-}; do [ "${pair%%=*}" = "${*: -1}" ] && rev="${pair#*=}"; done
      printf '%s\n' "$rev" ;;
  esac
  exit 0
fi
# What a role container is observed running (PD-013): "<image id> <running>".
if [ "${1:-}" = inspect ] && [[ "$args" == *.Image* ]]; then
  id="${TEST_IMAGE_ID:-sha256:$(printf 'a%.0s' $(seq 64))}"
  case "${*: -1}" in
    memvid_backend) [ "${TEST_RUN_BACKEND:-}" = missing ] && exit 1
      printf '%s %s\n' "${TEST_RUN_BACKEND:-$id}" "${TEST_RUN_BACKEND_STATE:-true}" ;;
    memvid_mindmap_worker) [ "${TEST_RUN_WORKER:-}" = missing ] && exit 1
      printf '%s %s\n' "${TEST_RUN_WORKER:-$id}" "${TEST_RUN_WORKER_STATE:-true}" ;;
    *) exit 1 ;;
  esac
  exit 0
fi

if [ -n "$phase" ] && [ "$phase" = "${TEST_HOOK_PHASE:-}" ] && [ ! -e "$TEST_HOOK_MARKER" ]; then
  : >"$TEST_HOOK_MARKER"
  case "${TEST_HOOK_ACTION:-}" in
    advance)
      printf 'advance-%s\n' "$phase" >>"$TEST_SOURCE/revision.txt"
      git -C "$TEST_SOURCE" add revision.txt
      git -C "$TEST_SOURCE" commit -m "advance during $phase" >/dev/null
      git -C "$TEST_SOURCE" push origin main >/dev/null
      ;;
    move-head)
      git -C "$TEST_SERVER" -c advice.detachedHead=false checkout --detach "$TEST_MOVE_SHA" >/dev/null
      ;;
    health75)
      printf '#!/usr/bin/env bash\nexit 75\n' >"$TEST_SERVER/scripts/health.sh"
      chmod +x "$TEST_SERVER/scripts/health.sh"
      ;;
  esac
fi
if [ -n "$phase" ] && [ "$phase" = "${TEST_FAIL_PHASE:-}" ]; then
  exit "${TEST_FAIL_CODE:-75}"
fi
# The archive preflight of rollback.sh (read-only DB facts), modelled by the harness.
if [[ "$args" =~ compose.*run.*scripts.rollback_preflight ]]; then
  printf '%s\n' "${TEST_PREFLIGHT_OUTPUT:-}"
  exit "${TEST_PREFLIGHT_CODE:-0}"
fi
if [ "${1:-}" = inspect ]; then
  printf 'running\t0\thealthy\n'
fi
exit 0
SHIM
chmod +x "$SHIM_DIR/docker"

# The pre-migration backup gate (scripts/backup_gate.py, tested in BE/tests/test_backup_gate.py)
# is modelled here: it is logged in call order and fails with TEST_GATE_CODE.
REAL_PY3="$(command -v python3 || true)"
cat >"$SHIM_DIR/python3" <<SHIM
#!/usr/bin/env bash
case "\$*" in
  *backup_gate.py*) printf 'backup-gate %s\\n' "\$*" >>"\$DOCKER_LOG"; exit "\${TEST_GATE_CODE:-0}" ;;
esac
exec "$REAL_PY3" "\$@"
SHIM
chmod +x "$SHIM_DIR/python3"

cat >"$ENV_FILE" <<'ENV'
DATABASE_URL=dummy
SUPABASE_URL=dummy
SUPABASE_SECRET_KEY=dummy
SUPABASE_STORAGE_BUCKET=dummy
AUTH_SECRET=dummy
GEMINI_API_KEY=dummy
FPT_AI_API_KEY=dummy
ALEMBIC_PRODUCTION_HOST=dummy
ALEMBIC_PRODUCTION_DB=dummy
ENV
# The owner's URL: its own file, mode 600, never in the runtime env file (Codex task60).
printf 'MIGRATION_DATABASE_URL=dummy-owner\n' >"$MIGRATION_ENV_FILE"
chmod 600 "$MIGRATION_ENV_FILE"


# A: current, CI-verified SHA deploys and is ledgered.
B_SHA="$A_SHA"
gate_expect 0 deploy
reset_controls
run_deploy 0 "$A_SHA"
assert_head "$A_SHA"
assert_called 'compose .* up -d$'
assert_called "^sha=$A_SHA mig=[a-z]* args=compose .* build$"
assert_ledger "$A_SHA" deploy
# Order: migration, then read-only verification, then activation.
order="$(grep -nE 'scripts.run_migrations|scripts.verify_db_schema|compose .* up -d$' "$DOCKER_LOG" | cut -d: -f1 | tr '
' ' ')"
[ "$(grep -cE 'scripts.run_migrations|scripts.verify_db_schema|compose .* up -d$' "$DOCKER_LOG")" -eq 3 ]   && [ "$(printf '%s' "$order" | awk '{print ($1<$2 && $2<$3) ? "ok" : "bad"}')" = ok ]   || { cat "$DOCKER_LOG" >&2; fail "expected migration -> verify_db_schema -> up, got lines $order"; }
pass "A current CI-verified commit deploys (migration, verification, activation in that order)"
# Only the one-shot migration and verification containers get the owner's URL.
grep -E 'scripts\.(run_migrations|verify_db_schema)' "$DOCKER_LOG" | grep -v 'mig=set .*-e MIGRATION_DATABASE_URL' \
  && { cat "$DOCKER_LOG" >&2; fail "a migration/verification run did not get the owner URL"; }
grep -E 'compose .* up -d$|compose .* build$' "$DOCKER_LOG" | grep 'mig=set' \
  && { cat "$DOCKER_LOG" >&2; fail "the owner URL reached build or the long-running containers"; }
grep -q 'dummy-owner' "$DOCKER_LOG" && { cat "$DOCKER_LOG" >&2; fail "the owner URL appeared on a command line"; }
pass "the owner URL reaches only migration and verification, never a command line or the services"

# Pre-migration backup gate (V9.5 Phase D); scenario A's log is still in DOCKER_LOG here.
gate_line="$(grep -n 'backup_gate.py check' "$DOCKER_LOG" | head -1 | cut -d: -f1)"
mig_line="$(grep -n 'scripts.run_migrations' "$DOCKER_LOG" | head -1 | cut -d: -f1)"
[ -n "$gate_line" ] && [ "$gate_line" -lt "$mig_line" ] \
  || { cat "$DOCKER_LOG" >&2; fail "backup gate did not run before the migration"; }
grep -q "backup_gate.py check .*--release-sha $A_SHA" "$DOCKER_LOG" \
  || { cat "$DOCKER_LOG" >&2; fail "backup gate was not given the release SHA"; }
grep -q "backup-gate -B .*backup_gate.py check" "$DOCKER_LOG" \
  || { cat "$DOCKER_LOG" >&2; fail "backup gate runs without -B and leaves __pycache__ in the checkout"; }
pass "the backup gate runs before the migration, for the release SHA, without writing bytecode"

# A refused backup gate stops the deploy before any migration or activation.
reset_controls
TEST_GATE_CODE=1
run_deploy 1 "$A_SHA"
assert_called 'backup_gate.py check'
assert_not_called 'scripts.run_migrations'
assert_not_called 'compose .* up -d$'
grep -q 'pre-migration backup gate refused' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "gate refusal not reported"; }
pass "refused backup gate: no migration, no activation"

# Break-glass does not bypass the backup gate.
reset_controls
TEST_GATE_CODE=1
expect_status 1 base_env env MEMVID_BREAK_GLASS=1 bash "$SERVER/scripts/deploy.sh" "$A_SHA"
assert_not_called 'scripts.run_migrations'
grep -q "pre-migration backup gate refused" "$OUTPUT" || { cat "$OUTPUT" >&2; fail "break-glass run failed for another reason"; }
pass "break-glass does not bypass the backup gate"

# A failed database verification stops the deploy before the new backend starts.
reset_controls
TEST_FAIL_PHASE=verify TEST_FAIL_CODE=3
run_deploy 1 "$A_SHA"
assert_called 'scripts.verify_db_schema --moi-truong production'
assert_not_called 'compose .* up -d$'
grep -q 'database verification failed after migration' "$OUTPUT"   || { cat "$OUTPUT" >&2; fail "verification failure was not reported"; }
grep -q 'RUNBOOK_SUBMIT_KEY_INDEX' "$OUTPUT" || fail "verification failure does not name the runbook"
if grep -Eq 'go-lui|downgrade' "$DOCKER_LOG"; then cat "$DOCKER_LOG" >&2; fail "a failed verification must not downgrade"; fi
pass "failed DB verification exits non-zero, never activates, never downgrades"

# Without the owner's migration URL the deploy is refused before build or migration: a
# migration never falls back to the runtime DATABASE_URL (docs/RUNBOOK_DB_ROLES.md).
mv "$MIGRATION_ENV_FILE" "$MIGRATION_ENV_FILE.bak"
reset_controls
run_deploy 1 "$A_SHA"
grep -q 'MIGRATION_DATABASE_URL (in ' "$OUTPUT" \
  || { cat "$OUTPUT" >&2; fail "missing MIGRATION_DATABASE_URL was not reported"; }
assert_not_called 'scripts.run_migrations'
assert_not_called 'compose .* up -d$'
mv "$MIGRATION_ENV_FILE.bak" "$MIGRATION_ENV_FILE"
pass "a missing MIGRATION_DATABASE_URL is refused before any migration"

# The owner's URL in the runtime env file (read by every service container): refused.
cp "$ENV_FILE" "$ENV_FILE.roles-bak"
printf 'MIGRATION_DATABASE_URL=dummy-owner\n' >>"$ENV_FILE"
reset_controls
run_deploy 1 "$A_SHA"
grep -q 'must not be in' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "owner URL in the runtime env file was not refused"; }
assert_not_called 'compose .* build$'
cp "$ENV_FILE.roles-bak" "$ENV_FILE"
pass "the owner URL in the runtime env file is refused before build"

# Task63 (Codex recheck): the offline-model and E2E harness flags never reach a deploy host.
for e2e_var in E2E_FAKE_LLM E2E_REAL_GRAPHS E2E_PROCESS E2E_HOSTED_TEST; do
  cp "$ENV_FILE" "$ENV_FILE.e2e-bak"
  printf '%s=1\n' "$e2e_var" >>"$ENV_FILE"
  reset_controls
  run_deploy 1 "$A_SHA"
  grep -q "$e2e_var must not be set on a deploy host" "$OUTPUT" \
    || { cat "$OUTPUT" >&2; fail "$e2e_var in the runtime env file was not refused"; }
  assert_not_called 'compose .* build$'
  cp "$ENV_FILE.e2e-bak" "$ENV_FILE"
done
pass "E2E harness flags in the runtime env file are refused before build"

# A group- or world-readable owner credential file: refused.
chmod 644 "$MIGRATION_ENV_FILE"
reset_controls
run_deploy 1 "$A_SHA"
grep -q 'must be mode 600' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "readable migration env file was not refused"; }
chmod 600 "$MIGRATION_ENV_FILE"
pass "a readable owner credential file is refused"

# Advance main to B.
printf 'B\n' >"$SOURCE/revision.txt"
git -C "$SOURCE" add revision.txt
git -C "$SOURCE" commit -m B >/dev/null
git -C "$SOURCE" push origin main >/dev/null
B_SHA="$(git -C "$SOURCE" rev-parse HEAD)"

# B/E: the real remote wrapper restores its previous checkout on genuine 75.
gate_expect 10 skip RUN_SHA="$A_SHA"
git -C "$SERVER" fetch origin main >/dev/null
git -C "$SERVER" -c advice.detachedHead=false checkout --detach "$B_SHA" >/dev/null
reset_controls
run_remote 75 "$A_SHA"
assert_head "$B_SHA"
assert_not_called 'compose .* (build|up -d)$'
pass "B/E superseded remote deploy restores previous HEAD without activation"

# C and provenance gate mismatch cases.
gate_expect 1 reject RUN_CONCLUSION=failure
gate_expect 1 reject RUN_REPO=other/repo
gate_expect 1 reject RUN_HEAD_REPO=other/repo
gate_expect 1 reject RUN_EVENT=pull_request
gate_expect 1 reject RUN_BRANCH=feature
gate_expect 1 reject RUN_WORKFLOW_PATH=.github/workflows/other.yml
gate_expect 1 reject REMOTE_MAIN_SHA=bad
pass "C gate rejects failed CI and provenance mismatches"

# D/G/H: an empty ledger trusts nothing it did not record itself. B deploys and
# is recorded; the previously checked-out A is NOT inherited, so rolling back to
# A needs break glass (with a reason); older OLD stays barred; B re-runs cleanly.
rm -f "$LEDGER_FILE"
git -C "$SERVER" -c advice.detachedHead=false checkout --detach "$A_SHA" >/dev/null
reset_controls
run_remote 0 "$B_SHA"
assert_head "$B_SHA"
assert_ledger "$B_SHA" deploy
grep -q "inherited" "$LEDGER_FILE" && fail "ledger must not inherit an unverified previous HEAD"
grep -q "$A_SHA" "$LEDGER_FILE" && fail "A was never deployed by this ledger and must not appear"
reset_controls
run_rollback 1 "$A_SHA"
assert_head "$B_SHA"
reset_controls
MEMVID_BREAK_GLASS_REASON=""
expect_status 1 base_env env MEMVID_BREAK_GLASS=1 bash "$SERVER/scripts/rollback.sh" "$A_SHA"
unset MEMVID_BREAK_GLASS_REASON
reset_controls
run_rollback 1 "$OLD_SHA"
reset_controls
run_deploy 0 "$B_SHA"
reset_controls
run_deploy 0 "$B_SHA"
assert_head "$B_SHA"
pass "D/G/H empty ledger records only what it deployed; unrecorded rollback needs break glass + reason; B re-run is idempotent"

# F: malformed/missing/unknown SHAs and absent CI evidence fail closed.
reset_controls
run_deploy 1 bad
run_deploy 1
CI_SUCCESS_SHAS=""
run_deploy 1 "$B_SHA"
assert_not_called 'compose .* build$'
for mode in curl-fail bad-json no-count string-count; do
  reset_controls
  CI_MODE="$mode"
  run_deploy 1 "$B_SHA"
  assert_not_called 'compose .* build$'
done
reset_controls
run_deploy 0 "$B_SHA"
grep -qx "https://api.github.com/repos/example/studymap/actions/workflows/ci.yml/runs?head_sha=${B_SHA}&branch=main&event=push&status=success&per_page=1" "$CURL_LOG" \
  || { cat "$CURL_LOG" >&2; fail "CI verification did not send the exact provenance query"; }
pass "F invalid/missing SHA, missing CI evidence and every CI-API failure mode fail closed; exact query sent"

# Reserved status: ordinary child 75 is always workflow-visible failure.
for phase in build migration up; do
  reset_controls
  TEST_FAIL_PHASE="$phase"
  run_remote 70 "$B_SHA"
done
# The verification step reports through `die` (exit 1): a 75 from it is still a failure.
reset_controls
TEST_FAIL_PHASE=verify
run_remote 1 "$B_SHA"
assert_not_called 'compose .* up -d$'
reset_controls
TEST_HOOK_PHASE=build TEST_HOOK_ACTION=health75
run_remote 1 "$B_SHA"
git -C "$SERVER" checkout -- scripts/health.sh
pass "build/migration/verify/up/health exit 75 cannot masquerade as superseded"

# Remote main advancing during build is caught before migration.
reset_controls
TEST_HOOK_PHASE=build TEST_HOOK_ACTION=advance
run_remote 75 "$B_SHA"
assert_head "$B_SHA"
assert_not_called 'scripts.run_migrations'
assert_not_called 'compose .* up -d$'
C_SHA="$(git -C "$SOURCE" rev-parse HEAD)"
git -C "$SOURCE" reset --hard "$B_SHA" >/dev/null
git -C "$SOURCE" push --force origin main >/dev/null
pass "main advance during build exits 75 before migration and activation"

# Remote main advancing during migration is caught before activation.
reset_controls
TEST_HOOK_PHASE=migration TEST_HOOK_ACTION=advance
run_remote 75 "$B_SHA"
assert_head "$B_SHA"
assert_not_called 'compose .* up -d$'
git -C "$SOURCE" reset --hard "$B_SHA" >/dev/null
git -C "$SOURCE" push --force origin main >/dev/null
pass "main advance during migration exits 75 before activation"

# Local HEAD moving during build is refused even while main stays B.
reset_controls
TEST_HOOK_PHASE=build TEST_HOOK_ACTION=move-head TEST_MOVE_SHA="$A_SHA"
run_remote 1 "$B_SHA"
assert_not_called 'compose .* up -d$'
git -C "$SERVER" reset --hard "$B_SHA" >/dev/null
pass "local HEAD movement during build is refused"

# Untracked build context is refused even with force-reset.
reset_controls
printf 'untracked\n' >"$SERVER/BE/untracked.txt"
expect_status 1 base_env env MEMVID_FORCE_RESET=1 bash "$SERVER/scripts/deploy.sh" "$B_SHA"
assert_not_called 'compose .* build$'
rm -f "$SERVER/BE/untracked.txt"
reset_controls
printf 'stale\n' >"$SERVER/BE/stale.so"
run_deploy 1 "$B_SHA"
assert_not_called 'compose .* build$'
reset_controls
run_rollback 1 "$B_SHA"
assert_not_called 'compose .* build$'
rm -f "$SERVER/BE/stale.so"
pass "untracked and git-ignored BE build inputs are refused (deploy and rollback)"

# Shared lock makes a concurrent deploy fail fast.
reset_controls
exec 8>"$LOCK_FILE"
flock -n 8
run_deploy 1 "$B_SHA"
reset_controls
run_rollback 1 "$B_SHA"
git -C "$SERVER" -c advice.detachedHead=false checkout --detach "$A_SHA" >/dev/null
reset_controls
run_remote 1 "$B_SHA"
assert_head "$A_SHA"
[ ! -s "$DOCKER_LOG" ] || fail "remote wrapper ran docker while another operation held the lock"
reset_controls
expect_status 1 base_env bash -c 'exec 9>"$1"; MEMVID_LOCK_INHERITED=1 bash "$2" "$3"' _ "$TMP/not-the-lock" "$SERVER/scripts/deploy.sh" "$B_SHA"
flock -u 8
git -C "$SERVER" reset --hard "$B_SHA" >/dev/null
pass "shared lock refuses concurrent deploy, rollback and remote wrapper (wrapper leaves HEAD untouched); spoofed inherited fd is refused"

# G: unledgered A needs break glass (attempt + success recorded); once recorded,
# a normal rollback to A is accepted and ledgered as "rollback".
reset_controls
expect_status 0 base_env env MEMVID_BREAK_GLASS=1 bash "$SERVER/scripts/rollback.sh" "$A_SHA"
assert_ledger "$A_SHA" break-glass-attempt
assert_ledger "$A_SHA" break-glass
reset_controls
run_rollback 0 "$A_SHA"
assert_head "$A_SHA"
assert_ledger "$A_SHA" rollback
reset_controls
run_deploy 0 "$B_SHA"

git -C "$SOURCE" reset --hard "$C_SHA" >/dev/null
git -C "$SOURCE" push --force origin main >/dev/null
git -C "$SERVER" fetch origin main >/dev/null
reset_controls
run_rollback 1 "$C_SHA"
reset_controls
expect_status 0 base_env env MEMVID_BREAK_GLASS=1 bash "$SERVER/scripts/rollback.sh" "$C_SHA"
assert_ledger "$C_SHA" break-glass
reset_controls
run_rollback 0 "$C_SHA"
pass "G rollback ledger accepts recorded SHAs and gates unrecorded SHA"

# Break-glass pinned CI bypass and unpinned deploy are explicit and ledgered.
git -C "$SOURCE" reset --hard "$B_SHA" >/dev/null
git -C "$SOURCE" push --force origin main >/dev/null
git -C "$SERVER" reset --hard "$B_SHA" >/dev/null
reset_controls
CI_SUCCESS_SHAS=""
MEMVID_BREAK_GLASS_REASON=""
expect_status 1 base_env env MEMVID_BREAK_GLASS=1 bash "$SERVER/scripts/deploy.sh" "$B_SHA"
assert_not_called 'compose .* build$'
unset MEMVID_BREAK_GLASS_REASON
reset_controls
CI_SUCCESS_SHAS=""
expect_status 0 base_env env MEMVID_BREAK_GLASS=1 bash "$SERVER/scripts/deploy.sh" "$B_SHA"
assert_ledger "$B_SHA" break-glass-attempt
assert_ledger "$B_SHA" break-glass
reset_controls
CI_SUCCESS_SHAS=""
TEST_FAIL_PHASE=up TEST_FAIL_CODE=1
expect_status 1 base_env env MEMVID_BREAK_GLASS=1 bash "$SERVER/scripts/deploy.sh" "$B_SHA"
assert_ledger "$B_SHA" break-glass-failed
reset_controls
expect_status 0 base_env env MEMVID_BREAK_GLASS=1 bash "$SERVER/scripts/deploy.sh"
assert_ledger "$B_SHA" break-glass
pass "break-glass pinned and unpinned paths warn, succeed, and are ledgered"

# R: archive rollback floor (issue #18, owner decision 2026-11-19; Codex task50). Before
# any checkout or build, rollback.sh reads the archive facts (read-only) and refuses a
# target that is not archive-aware while archived topics exist, refuses whenever the
# archive guard is reported missing, and treats anything but one exact facts line as
# unknown: then only an archive-aware target may go.
git -C "$SERVER" -c advice.detachedHead=false checkout --detach "$B_SHA" >/dev/null
refused_before_checkout() {
  assert_head "$B_SHA"
  assert_not_called 'compose .* build$'
}
reset_controls
TEST_PREFLIGHT_OUTPUT="archive_schema=1 history_topics=3 guard=1"
run_rollback 1 "$A_SHA"
refused_before_checkout
assert_called 'compose .*run.*scripts.rollback_preflight'
grep -q "predates the review-topic archive" "$OUTPUT" || { cat "$OUTPUT" >&2; fail "no archive-floor reason"; }
reset_controls
TEST_PREFLIGHT_OUTPUT="archive_schema=1 history_topics=3 guard=1"
expect_status 1 base_env env MEMVID_BREAK_GLASS=1 bash "$SERVER/scripts/rollback.sh" "$A_SHA"
refused_before_checkout
reset_controls
TEST_PREFLIGHT_CODE=3
TEST_PREFLIGHT_OUTPUT="STOP: cannot reach the database"
run_rollback 1 "$A_SHA"
refused_before_checkout
reset_controls
TEST_PREFLIGHT_OUTPUT="something unexpected"
run_rollback 1 "$A_SHA"
refused_before_checkout
reset_controls
TEST_PREFLIGHT_OUTPUT=$'archive_schema=1 history_topics=3 guard=1
archive_schema=0 history_topics=0 guard=0'  # stale or spoofed last line must not open the gate
run_rollback 1 "$A_SHA"
refused_before_checkout
reset_controls
TEST_PREFLIGHT_OUTPUT="archive_schema=1 history_topics=0 guard=0"
run_rollback 1 "$A_SHA"
refused_before_checkout
grep -q "archive guard is missing or disabled" "$OUTPUT" || { cat "$OUTPUT" >&2; fail "no guard reason"; }
pass "R pre-archive targets, a missing guard, a failed preflight and anything but one exact facts line are refused before checkout; break glass does not skip it"

# E: carries the migrations and mentions archived_at, but has no valid contract marker
# (a keyword is not proof; Codex task50 false positive).
printf 'keyword-only\n' >"$SOURCE/revision.txt"
mkdir -p "$SOURCE/BE/alembic/versions" "$SOURCE/BE/app/domains/review" "$SOURCE/BE/shared"
printf 'revision = "20261118_review_item_archive"\n' >"$SOURCE/BE/alembic/versions/20261118_review_item_archive.py"
printf 'revision = "20261119_review_item_guard"\n' >"$SOURCE/BE/alembic/versions/20261119_review_item_guard.py"
printf 'archived_at = None  # readers filter archived topics\n' >"$SOURCE/BE/app/domains/review/service.py"
printf '# ARCHIVE_CONTRACT_VERSION = 1 (comment only)\nARCHIVE_CONTRACT_VERSION = 0\n' >"$SOURCE/BE/shared/archive_contract.py"
git -C "$SOURCE" add -A
git -C "$SOURCE" commit -m "keyword only" >/dev/null
E_SHA="$(git -C "$SOURCE" rev-parse HEAD)"
printf 'ARCHIVE_CONTRACT_VERSION = 1\n' >"$SOURCE/BE/shared/archive_contract.py"
printf 'archive\n' >"$SOURCE/revision.txt"
git -C "$SOURCE" add -A
git -C "$SOURCE" commit -m "archive-aware" >/dev/null
D_SHA="$(git -C "$SOURCE" rev-parse HEAD)"
git -C "$SOURCE" push origin HEAD:main >/dev/null
git -C "$SERVER" fetch origin main >/dev/null
reset_controls
TEST_PREFLIGHT_OUTPUT="archive_schema=1 history_topics=3 guard=1"
expect_status 1 base_env env MEMVID_BREAK_GLASS=1 bash "$SERVER/scripts/rollback.sh" "$E_SHA"
refused_before_checkout
reset_controls
TEST_PREFLIGHT_OUTPUT="archive_schema=1 history_topics=3 guard=0"
expect_status 1 base_env env MEMVID_BREAK_GLASS=1 bash "$SERVER/scripts/rollback.sh" "$D_SHA"
refused_before_checkout
pass "R a keyword-only target is not archive-aware; a missing guard refuses even an archive-aware target"

reset_controls
TEST_PREFLIGHT_OUTPUT="archive_schema=1 history_topics=3 guard=1"
expect_status 0 base_env env MEMVID_BREAK_GLASS=1 bash "$SERVER/scripts/rollback.sh" "$D_SHA"
assert_head "$D_SHA"
# Database down during an incident: an archive-aware target is safe whatever the facts,
# so it may still be rolled back to; any other target may not (checked above).
git -C "$SERVER" -c advice.detachedHead=false checkout --detach "$B_SHA" >/dev/null
reset_controls
TEST_PREFLIGHT_CODE=3
TEST_PREFLIGHT_OUTPUT="STOP: cannot reach the database"
expect_status 0 base_env env MEMVID_BREAK_GLASS=1 bash "$SERVER/scripts/rollback.sh" "$D_SHA"
assert_head "$D_SHA"
grep -q "archive facts unreadable; target is archive-aware" "$OUTPUT" || { cat "$OUTPUT" >&2; fail "no unreadable-but-safe warning"; }
# Once the archive schema exists, a pre-archive target is refused even with no history
# yet: history can appear while the rollback builds (Codex task54 TOCTOU).
git -C "$SERVER" -c advice.detachedHead=false checkout --detach "$B_SHA" >/dev/null
reset_controls
TEST_PREFLIGHT_OUTPUT="archive_schema=1 history_topics=0 guard=1"
run_rollback 1 "$A_SHA"
refused_before_checkout
# Before #194 was ever deployed (no archive schema) practice history is ordinary data:
# rollbacks between pre-archive SHAs stay allowed.
git -C "$SERVER" -c advice.detachedHead=false checkout --detach "$B_SHA" >/dev/null
reset_controls
TEST_PREFLIGHT_OUTPUT="archive_schema=0 history_topics=5 guard=0"
run_rollback 0 "$A_SHA"
assert_head "$A_SHA"
pass "R an archive-aware target (also with the database unreadable) may be rolled back to; a pre-archive one only before the archive schema exists"

# I: release image by digest (draft, owner decision 2026-12-15). deploy.sh pulls the
# CI-built image, checks its revision label, starts it with --no-build and ledgers the
# digest only after observing both roles run it; rollback.sh on the release-image lane
# restarts a ledgered digest without building. Every failure stops before migration
# (deploy) or before the database preflight (rollback): there is no host-build fallback.
IMG_D="ghcr.io/levuanh2/memvid-backend@sha256:$(printf 'd%.0s' $(seq 64))"
IMG_F="ghcr.io/levuanh2/memvid-backend@sha256:$(printf 'f%.0s' $(seq 64))"
IMG_X="ghcr.io/levuanh2/memvid-backend@sha256:$(printf 'e%.0s' $(seq 64))"
OTHER_ID="sha256:$(printf 'b%.0s' $(seq 64))"
git -C "$SERVER" -c advice.detachedHead=false checkout --detach "$A_SHA" >/dev/null
image_deploy() { # image_deploy <expected-status> <image> [sha, default D]
  local expected="$1" image="$2" sha="${3:-$D_SHA}"
  expect_status "$expected" base_env env CI_SUCCESS_SHAS="$sha" MEMVID_RELEASE_IMAGE="$image" \
    bash "$SERVER/scripts/deploy.sh" "$sha"
}
no_migration_or_activation() {
  assert_not_called 'scripts.run_migrations'
  assert_not_called 'compose .* up -d'
  assert_not_called 'compose .* build$'
}
no_image_success_for() { # no_image_success_for <sha>
  if awk -v sha="$1" '$2 == sha && ($3 == "deploy" || $3 == "rollback") && /image=/ { found=1 } END { exit !found }' "$LEDGER_FILE"; then
    cat "$LEDGER_FILE" >&2; fail "a success line with an image was recorded for $1"
  fi
}
refused_before_db() {
  assert_not_called 'scripts.rollback_preflight'
  assert_not_called 'compose .* build$'
  assert_not_called 'compose .* up -d'
}

# Legacy lane (nothing ledgered with an image yet): unchanged rebuild, with a warning.
reset_controls
run_rollback 0 "$A_SHA"
assert_called 'compose .* build$'
grep -q "no release image is recorded for $A_SHA" "$OUTPUT" || { cat "$OUTPUT" >&2; fail "no legacy-rollback warning"; }
grep -Eq '^img= args=compose .* build$' "$IMAGE_LOG" || { cat "$IMAGE_LOG" >&2; fail "legacy rollback built with an image override"; }
pass "I legacy lane: with no release image ledgered, rollback rebuilds as before and says it is not the image that ran"

for bad in "ghcr.io/levuanh2/memvid-backend:sha-$D_SHA" \
           "ghcr.io/someone-else/memvid-backend@sha256:$(printf 'd%.0s' $(seq 64))" \
           "ghcr.io/levuanh2/memvid-backend@sha256:dddd" \
           "ghcr.io/levuanh2/memvid-backend@sha256:$(printf 'D%.0s' $(seq 64))"; do
  reset_controls
  TEST_IMAGE_REVISION="$D_SHA"
  image_deploy 1 "$bad"
  assert_not_called 'args=pull'
  no_migration_or_activation
  assert_head "$A_SHA"
done
reset_controls
expect_status 1 base_env env MEMVID_BREAK_GLASS=1 MEMVID_RELEASE_IMAGE="$IMG_D" bash "$SERVER/scripts/deploy.sh"
assert_not_called 'args=pull'
no_migration_or_activation
pass "I a tag, another repository, a short or upper-case digest and an unpinned image deploy are refused before any pull"

reset_controls
TEST_IMAGE_REVISION="$D_SHA" TEST_PULL_CODE=1
image_deploy 1 "$IMG_D"
assert_called "args=pull $IMG_D$"
no_migration_or_activation
grep -q "not falling back to a server build" "$OUTPUT" || { cat "$OUTPUT" >&2; fail "no pull-failure message"; }
reset_controls
TEST_IMAGE_REVISION="$A_SHA"
image_deploy 1 "$IMG_D"
no_migration_or_activation
grep -q "was built from '$A_SHA', not $D_SHA" "$OUTPUT" || { cat "$OUTPUT" >&2; fail "no revision-mismatch message"; }
reset_controls
TEST_IMAGE_REVISION=""
image_deploy 1 "$IMG_D"
no_migration_or_activation
pass "I a failed pull, a revision label from another SHA and a missing label stop before migration, with no host build"

# PD-013: success is ledgered only after both roles are observed running the pulled image.
for case in "TEST_RUN_WORKER=$OTHER_ID" "TEST_RUN_BACKEND=$OTHER_ID" "TEST_RUN_WORKER_STATE=false" \
            "TEST_RUN_BACKEND_STATE=false" "TEST_RUN_WORKER=missing" "TEST_RUN_BACKEND=missing"; do
  reset_controls
  TEST_IMAGE_REVISION="$D_SHA"
  export "${case?}"
  image_deploy 1 "$IMG_D"
  unset "${case%%=*}"
  assert_called 'compose .* up -d --no-build$'
  grep -q "not recording success" "$OUTPUT" || { cat "$OUTPUT" >&2; fail "no running-image refusal ($case)"; }
  no_image_success_for "$D_SHA"
done
pass "I a worker or backend on another image id, stopped or absent, with healthy web refuses the success ledger line"

reset_controls
TEST_IMAGE_REVISION="$D_SHA"
image_deploy 0 "$IMG_D"
assert_head "$D_SHA"
assert_called "args=pull $IMG_D$"
assert_not_called 'compose .* build$'
assert_called 'scripts.run_migrations'
grep -Eq "^img=$IMG_D args=compose .* up -d --no-build$" "$IMAGE_LOG" || { cat "$IMAGE_LOG" >&2; fail "activation did not run the pulled digest with --no-build"; }
grep -Eq "^img=$IMG_D args=compose .*scripts.run_migrations" "$IMAGE_LOG" || { cat "$IMAGE_LOG" >&2; fail "migration did not run in the pulled image"; }
grep -q "observed both roles running $IMG_D" "$OUTPUT" || { cat "$OUTPUT" >&2; fail "no running-image observation"; }
tail -n 1 "$LEDGER_FILE" | grep -Eq "^[^ ]+ $D_SHA deploy user=[^ ]+ reason=[^ ]+ image=$IMG_D$" \
  || { cat "$LEDGER_FILE" >&2; fail "deploy ledger line lacks the release image"; }
pass "I a release image deploy pulls and revision-checks the digest, never builds, migrates and starts that image, observes both roles, and ledgers it"

# A second release-image deploy (F) so that the host is on the release-image lane.
printf 'F\n' >>"$SOURCE/revision.txt"
git -C "$SOURCE" add revision.txt
git -C "$SOURCE" commit -m F >/dev/null
F_SHA="$(git -C "$SOURCE" rev-parse HEAD)"
git -C "$SOURCE" push origin HEAD:main >/dev/null
git -C "$SERVER" fetch origin main >/dev/null
reset_controls
TEST_IMAGE_REVISION="$F_SHA"
image_deploy 0 "$IMG_F" "$F_SHA"
assert_head "$F_SHA"
revisions="$IMG_D=$D_SHA $IMG_F=$F_SHA"

# PD-012: on the release-image lane every refusal happens before the database preflight.
reset_controls
TEST_REVISION_FOR="$revisions"
run_rollback 1 "$A_SHA"
grep -q "rollback refused: this host runs release images and no release image is recorded for $A_SHA" "$OUTPUT" \
  || { cat "$OUTPUT" >&2; fail "no no-image refusal"; }
grep -q "release image must be" "$OUTPUT" && { cat "$OUTPUT" >&2; fail "the no-image refusal was left to use_release_image"; }
assert_not_called 'args=pull'
refused_before_db
assert_head "$F_SHA"
reset_controls
TEST_REVISION_FOR="$revisions" TEST_PULL_FAIL_REF="$IMG_D"
run_rollback 1 "$D_SHA"
refused_before_db
assert_head "$F_SHA"
reset_controls
TEST_REVISION_FOR="$IMG_D=$A_SHA $IMG_F=$F_SHA"
run_rollback 1 "$D_SHA"
refused_before_db
assert_head "$F_SHA"
reset_controls
TEST_REVISION_FOR="$IMG_D=$D_SHA $IMG_F=$A_SHA"
run_rollback 1 "$D_SHA"
refused_before_db
assert_head "$F_SHA"
reset_controls
TEST_REVISION_FOR="$revisions" TEST_PULL_FAIL_REF="$IMG_F"
run_rollback 1 "$D_SHA"
refused_before_db
assert_head "$F_SHA"
# Unknown archive facts stop a digest rollback, even to an archive-aware target (D),
# which the legacy lane would let through.
for facts in "3|STOP: cannot reach the database" "0|archive_schema=1 history_topics=2 guard=1 extra"; do
  reset_controls
  TEST_REVISION_FOR="$revisions" TEST_PREFLIGHT_CODE="${facts%%|*}" TEST_PREFLIGHT_OUTPUT="${facts#*|}"
  run_rollback 1 "$D_SHA"
  grep -q "unknown facts stop a digest rollback" "$OUTPUT" || { cat "$OUTPUT" >&2; fail "unknown archive facts did not stop the digest rollback"; }
  assert_not_called 'compose .* up -d'
  assert_head "$F_SHA"
done
git -C "$SERVER" -c advice.detachedHead=false checkout --detach "$D_SHA" >/dev/null
reset_controls
TEST_REVISION_FOR="$revisions"
run_rollback 1 "$D_SHA"
grep -q "the last recorded deployment is $F_SHA" "$OUTPUT" || { cat "$OUTPUT" >&2; fail "no HEAD/ledger mismatch refusal"; }
assert_not_called 'args=pull'
refused_before_db
git -C "$SERVER" -c advice.detachedHead=false checkout --detach "$F_SHA" >/dev/null
reset_controls
TEST_REVISION_FOR="$revisions"
expect_status 1 base_env env MEMVID_BREAK_GLASS=1 bash "$SERVER/scripts/rollback.sh" "$OLD_SHA"
refused_before_db
assert_head "$F_SHA"
pass "I release-image lane: no recorded target image, a failed pull or wrong label of either digest, a HEAD off the ledger and break glass refuse before the database; unknown archive facts stop it"

for case in "TEST_RUN_WORKER=$OTHER_ID" "TEST_RUN_BACKEND=$OTHER_ID" "TEST_RUN_WORKER=missing" "TEST_RUN_BACKEND=missing"; do
  reset_controls
  TEST_REVISION_FOR="$revisions"
  export "${case?}"
  run_rollback 1 "$D_SHA"
  unset "${case%%=*}"
  grep -q "not recording success" "$OUTPUT" || { cat "$OUTPUT" >&2; fail "rollback recorded success without observing both roles ($case)"; }
  tail -n 1 "$LEDGER_FILE" | grep -q " $D_SHA rollback " && { cat "$LEDGER_FILE" >&2; fail "rollback success recorded ($case)"; }
  git -C "$SERVER" -c advice.detachedHead=false checkout --detach "$F_SHA" >/dev/null
done
reset_controls
TEST_REVISION_FOR="$revisions"
run_rollback 0 "$D_SHA"
assert_head "$D_SHA"
assert_called "args=pull $IMG_D$"
assert_not_called 'compose .* build$'
grep -Eq "^img=$IMG_F args=compose .*scripts.rollback_preflight" "$IMAGE_LOG" || { cat "$IMAGE_LOG" >&2; fail "the archive preflight did not run in the deployed digest"; }
grep -Eq "^img= args=.*scripts.rollback_preflight" "$IMAGE_LOG" && { cat "$IMAGE_LOG" >&2; fail "the archive preflight ran without a release image"; }
grep -Eq "^img=$IMG_D args=compose .* up -d --no-build$" "$IMAGE_LOG" || { cat "$IMAGE_LOG" >&2; fail "rollback did not start the ledgered digest"; }
tail -n 1 "$LEDGER_FILE" | grep -Eq "^[^ ]+ $D_SHA rollback user=[^ ]+ reason=[^ ]+ image=$IMG_D$" \
  || { cat "$LEDGER_FILE" >&2; fail "rollback ledger line lacks the release image"; }
pass "I release-image lane: rollback reads the database in the deployed digest (never a local tag), starts the ledgered digest without building, and ledgers it only after observing both roles"

# The remote wrapper forwards a valid digest and refuses anything else before touching the repo.
reset_controls
TEST_IMAGE_REVISION="$F_SHA"
expect_status 0 base_env env CI_SUCCESS_SHAS="$F_SHA" MEMVID_REMOTE_REPO_ROOT="$SERVER" \
  bash -s -- "$F_SHA" "$IMG_F" <"$ROOT/scripts/deploy_remote.sh"
assert_called "args=pull $IMG_F$"
grep -Eq "^img=$IMG_F args=compose .* up -d --no-build$" "$IMAGE_LOG" || { cat "$IMAGE_LOG" >&2; fail "remote wrapper did not deploy the digest"; }
reset_controls
expect_status 1 base_env env CI_SUCCESS_SHAS="$F_SHA" MEMVID_REMOTE_REPO_ROOT="$SERVER" \
  bash -s -- "$F_SHA" "ghcr.io/levuanh2/memvid-backend:latest" <"$ROOT/scripts/deploy_remote.sh"
[ ! -s "$DOCKER_LOG" ] || { cat "$DOCKER_LOG" >&2; fail "remote wrapper ran docker for an invalid image"; }
grep -q "invalid release image reference" "$OUTPUT" || { cat "$OUTPUT" >&2; fail "the remote wrapper did not refuse the tag itself"; }
pass "I the remote wrapper forwards a digest and refuses a tag before any docker call"

# Only use_release_image chooses the image: a caller's MEMVID_BACKEND_IMAGE is dropped,
# and one set in the env file is refused.
reset_controls
expect_status 0 base_env env CI_SUCCESS_SHAS="$F_SHA" MEMVID_BACKEND_IMAGE="$IMG_X" bash "$SERVER/scripts/deploy.sh" "$F_SHA"
grep -Eq '^img= args=compose .* build$' "$IMAGE_LOG" || { cat "$IMAGE_LOG" >&2; fail "an inherited MEMVID_BACKEND_IMAGE reached compose"; }
grep -q "$IMG_X" "$IMAGE_LOG" && { cat "$IMAGE_LOG" >&2; fail "an inherited MEMVID_BACKEND_IMAGE reached compose"; }
cp "$ENV_FILE" "$TMP/env.bak"
printf 'MEMVID_BACKEND_IMAGE=%s\n' "$IMG_X" >>"$ENV_FILE"
reset_controls
expect_status 1 base_env env CI_SUCCESS_SHAS="$F_SHA" bash "$SERVER/scripts/deploy.sh" "$F_SHA"
[ ! -s "$DOCKER_LOG" ] || { cat "$DOCKER_LOG" >&2; fail "deploy ran docker with MEMVID_BACKEND_IMAGE in the env file"; }
reset_controls
run_rollback 1 "$D_SHA"
[ ! -s "$DOCKER_LOG" ] || { cat "$DOCKER_LOG" >&2; fail "rollback ran docker with MEMVID_BACKEND_IMAGE in the env file"; }
cp "$TMP/env.bak" "$ENV_FILE"
pass "I an inherited MEMVID_BACKEND_IMAGE is ignored and one in the env file is refused"

# W: the release-image lane's event gate is code in the workflow definition itself, run
# before any checkout, and the registry credential reaches only the publish step (PD-014).
WORKFLOW="$ROOT/.github/workflows/deploy.yml"
GATE_SCRIPT="$TMP/release_gate.sh"
awk '/# BEGIN trusted-release-gate/{on=1; next} /# END trusted-release-gate/{on=0} on' "$WORKFLOW" \
  | sed 's/^          //' >"$GATE_SCRIPT"
grep -q 'reject workflow_path_mismatch' "$GATE_SCRIPT" || fail "trusted release gate block not found in deploy.yml"
GATE_BIN="$TMP/gate-bin"
mkdir -p "$GATE_BIN"
cat >"$GATE_BIN/git" <<'SHIM'
#!/usr/bin/env bash
if [ "${1:-}" = ls-remote ]; then
  [ -n "${TEST_REMOTE_MAIN:-}" ] && printf '%s\trefs/heads/main\n' "$TEST_REMOTE_MAIN"
  exit 0
fi
echo "unexpected git call in the release gate: $*" >&2
exit 99
SHIM
chmod +x "$GATE_BIN/git"
release_gate() { # release_gate <expected-status> <expected-decision> [VAR=value ...]
  local want_status="$1" want="$2" out="$TMP/gate.out" status; shift 2
  : >"$out"
  set +e
  env PATH="$GATE_BIN:$PATH" GITHUB_OUTPUT="$out" RUN_SHA="$F_SHA" RUN_CONCLUSION=success RUN_EVENT=push \
    RUN_BRANCH=main RUN_REPO=example/studymap RUN_HEAD_REPO=example/studymap \
    RUN_WORKFLOW_PATH=.github/workflows/ci.yml EXPECTED_REPO=example/studymap TEST_REMOTE_MAIN="$F_SHA" \
    "$@" bash "$GATE_SCRIPT" >"$OUTPUT" 2>&1
  status=$?
  set -e
  [ "$status" -eq "$want_status" ] || { cat "$OUTPUT" >&2; fail "release gate exit $status != $want_status ($*)"; }
  grep -qx "decision=$want" "$out" || { cat "$out" "$OUTPUT" >&2; fail "release gate decision is not $want ($*)"; }
  if [ "$want" != deploy ] && grep -qx 'decision=deploy' "$out"; then fail "release gate also said deploy ($*)"; fi
}
release_gate 0 deploy
grep -qx "sha=$F_SHA" "$TMP/gate.out" || fail "release gate did not output the verified SHA"
release_gate 0 skip TEST_REMOTE_MAIN="$D_SHA"
release_gate 1 reject RUN_SHA="${F_SHA:0:39}"
release_gate 1 reject RUN_SHA="$(printf '%s' "$F_SHA" | tr 'a-f' 'A-F')"
release_gate 1 reject RUN_CONCLUSION=failure
release_gate 1 reject RUN_EVENT=pull_request
release_gate 1 reject RUN_BRANCH=feature
release_gate 1 reject RUN_REPO=someone/studymap
release_gate 1 reject RUN_HEAD_REPO=someone/studymap
release_gate 1 reject RUN_WORKFLOW_PATH=.github/workflows/other.yml
release_gate 1 reject EXPECTED_REPO=
release_gate 1 reject TEST_REMOTE_MAIN=
release_gate 1 reject TEST_REMOTE_MAIN=not-a-sha
pass "W the trusted release gate deploys only the verified current main SHA, skips when main advanced, and rejects every provenance mismatch"
python3 - "$WORKFLOW" <<'PY' || fail "release-image workflow structure check failed"
import re, sys
text = open(sys.argv[1], encoding="utf-8").read()
jobs = {}
for m in re.finditer(r"^  ([a-z-]+):\n(.*?)(?=^  [a-z-]+:\n|\Z)", text.split("\njobs:\n", 1)[1], re.S | re.M):
    jobs[m.group(1)] = m.group(2)
def steps(block):
    return re.split(r"^      - name: ", block, flags=re.M)[1:]
def need(cond, msg):
    if not cond:
        sys.exit("FAIL: " + msg)
gate, build, pub, deploy = (jobs.get(k, "") for k in ("release-gate", "release-build", "release-publish", "deploy"))
need("permissions: {}" in gate, "release-gate must have no permissions")
need("vars.RELEASE_IMAGE_PUSH == 'true'" in gate, "release-gate must be off unless RELEASE_IMAGE_PUSH is true")
need("actions/checkout" not in gate and "scripts/" not in gate.replace("scripts/tests/test_deploy_pinning.sh", ""),
     "release-gate must not check out or run repository code")
# release-build: read-only, no registry permission or token, the only place a checkout and build happen.
need(re.search(r"^    permissions:\n      contents: read\n    if:", build, re.M) is not None,
     "release-build must have exactly contents:read")
need("needs: release-gate" in build and "if: needs.release-gate.outputs.decision == 'deploy'" in build,
     "release-build must run only on the trusted gate's deploy decision")
for word in ("packages:", "GITHUB_TOKEN", "docker login", "docker push", "secrets."):
    need(word not in build, f"release-build must not hold {word}")
need("scripts/" not in build, "release-build must not run repository scripts")
need("actions/checkout" in build and "docker build" in build and "docker save" in build and "sha256sum" in build
     and "actions/upload-artifact" in build, "release-build must check out, build, save, checksum and upload")
# release-publish: write-enabled, but no checkout, no build, no repository code; verifies before pushing.
need(re.search(r"^    permissions:\n      packages: write\n    if:", pub, re.M) is not None,
     "release-publish must have exactly packages:write")
need("needs: [release-gate, release-build]" in pub and "needs.release-build.result == 'success'" in pub
     and "needs.release-gate.outputs.decision == 'deploy'" in pub, "release-publish must follow a successful build of a gated SHA")
for word in ("actions/checkout", "docker build", "scripts/", "git "):
    need(word not in pub, f"release-publish must not contain {word!r}")
order = [pub.find(x) for x in ("sha256sum -c", 'r["run_id"]', "docker load", "WANT_IMAGE_ID\" ]", "org.opencontainers.image.revision", "docker login", "docker push")]
need(all(i >= 0 for i in order) and order == sorted(order),
     f"release-publish must verify checksum, record lineage, load, image id and label before login and push ({order})")
pub_steps = steps(pub)
names = [x.split("\n", 1)[0] for x in pub_steps]
token = [n for n, x in zip(names, pub_steps) if "GITHUB_TOKEN" in x or "docker login" in x or "docker push" in x]
need(token == ["Verify integrity and lineage, then publish"], f"token and push only in the verify-and-publish step, got {token}")
need("packages: write" not in gate and "packages: write" not in deploy, "packages:write only in release-publish")
need("needs: [release-gate, release-build, release-publish]" in deploy, "deploy must need all release jobs")
for j in ("release-gate", "release-build", "release-publish"):
    need(f"needs.{j}.result != 'failure'" in deploy and f"needs.{j}.result != 'cancelled'" in deploy,
         f"deploy must stop when {j} failed or was cancelled")
need("RELEASE_IMAGE: ${{ needs.release-publish.outputs.image }}" in deploy, "deploy must take the published digest")
need("RELEASE_IMAGE_REQUIRED: ${{ vars.RELEASE_IMAGE_PUSH == 'true' }}" in deploy,
     "deploy must require a digest whenever the lane is on")
PY
pass "W gate has no permissions or checkout; build is read-only with no token; publish has no checkout or build and verifies checksum, lineage, id and label before pushing; deploy cannot fall back"

printf 'All deploy pinning scenarios passed.\n'
