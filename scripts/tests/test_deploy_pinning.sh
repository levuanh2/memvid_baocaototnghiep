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
RECEIPTS_FILE="$TMP/deploy-receipts.log"
STATE_DIR="$TMP/topology"   # shim model of which containers run (files named after them)
DIGEST_REF="ghcr.io/example/memvid-backend@sha256:$(printf '%064d' 0)"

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
    TEST_DOCKER="${TEST_DOCKER:-}" TEST_STOP="${TEST_STOP:-}" TEST_WORKER_EXIT="${TEST_WORKER_EXIT:-}" TEST_STATUS="${TEST_STATUS:-}" TEST_FINISHED="${TEST_FINISHED:-}" TEST_RUN_IMAGE="${TEST_RUN_IMAGE:-}" \
    MEMVID_CUTOVER_FILE="${TEST_CUTOVER_FILE:-$DATA_DIR/prestop/ingress_owns_8080}" TEST_INGRESS="${TEST_INGRESS:-}" TEST_REOPEN="${TEST_REOPEN:-}" TEST_FAIL_STEP="${TEST_FAIL_STEP:-}" TEST_IMAGE_REVISION="${TEST_IMAGE_REVISION:-}" \
    MEMVID_WITHDRAW_TIMEOUT_SEC="${MEMVID_WITHDRAW_TIMEOUT_SEC:-1}" MEMVID_REOPEN_TIMEOUT_SEC="${MEMVID_REOPEN_TIMEOUT_SEC:-1}" \
    MEMVID_FORWARD_TIMEOUT_SEC=1 MEMVID_PORT_RELEASE_TIMEOUT_SEC=1 MEMVID_DEPLOY_RECEIPTS="${TEST_RECEIPTS:-$RECEIPTS_FILE}" \
    MEMVID_BACKEND_IMAGE="${MEMVID_BACKEND_IMAGE-$DIGEST_REF}" TEST_STATE="$STATE_DIR" "$@"
}

reset_controls() {
  : >"$DOCKER_LOG"
  rm -f "$HOOK_MARKER"
  : >"$CURL_LOG"
  unset CI_SUCCESS_SHAS CI_MODE TEST_HOOK_PHASE TEST_HOOK_ACTION TEST_MOVE_SHA TEST_FAIL_PHASE TEST_FAIL_CODE \
    TEST_PREFLIGHT_OUTPUT TEST_PREFLIGHT_CODE TEST_GATE_CODE TEST_INGRESS TEST_REOPEN TEST_IMAGE_REVISION TEST_FAIL_STEP
  rm -f "$DATA_DIR/prestop/pre_stop" "$DATA_DIR/prestop/incident" "$DATA_DIR/prestop/unclean_stop" \
    "$DATA_DIR/prestop/reconciled_stops" "$DATA_DIR/prestop/records_pending" "$DATA_DIR/prestop/stop_intent" \
    "$DATA_DIR/prestop/first_cutover_started"
  topology_ingress
}

# Shim topology: ingress (default; ingress owns 8080, roles running), legacy (backend publishes
# 8080, no ingress, never handed over).
topology_ingress() {
  rm -rf "$STATE_DIR"; mkdir -p "$STATE_DIR"
  : >"$STATE_DIR/memvid_ingress"; : >"$STATE_DIR/memvid_backend"; : >"$STATE_DIR/memvid_mindmap_worker"
  printf '%s\n' "${A_SHA:-}" >"$STATE_DIR/sha"
  mkdir -p "$DATA_DIR/prestop"; printf '2026-01-01T00:00:00Z\n' >"$DATA_DIR/prestop/ingress_owns_8080"
}
topology_legacy() {
  rm -rf "$STATE_DIR"; mkdir -p "$STATE_DIR"
  : >"$STATE_DIR/memvid_backend"; : >"$STATE_DIR/memvid_mindmap_worker"; : >"$STATE_DIR/legacy_port"
  rm -f "$DATA_DIR/prestop/ingress_owns_8080"
}

# A deployed artifact recorded for <sha>, as a real deploy of that commit would leave it.
seed_receipt() {
  printf '2026-01-01T00:00:00Z %s deploy ref=%s image=sha256:img0\n' "$1" "$DIGEST_REF" >>"$RECEIPTS_FILE"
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
    bash -s -- "$sha" "$DIGEST_REF" <"$ROOT/scripts/deploy_remote.sh"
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
topology_ingress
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
# M1 ingress (127.0.0.1:8080), from the shim topology in $TEST_STATE: the legacy backend's plain
# 200 while it publishes 8080; with the ingress running, its own 503 (Retry-After 5, JSON error)
# while the marker exists or no backend runs, forwarding otherwise; nothing when neither runs.
# TEST_INGRESS: stuck-open (never closes), mute (running but answers nothing), bare-503 (503
# without the ingress's identity), no-retry-after / no-body (only part of that identity),
# no-forward (closes but never forwards again).
for arg in "$@"; do
  case "$arg" in
    http://127.0.0.1:8080/*)
      printf 'ingress %s\n' "$arg" >>"$CURL_LOG"
      closed() { printf 'HTTP/1.1 503 Service Unavailable\r\nRetry-After: 5\r\nContent-Type: application/json\r\n\r\n{"error":"ingress_unavailable"}'; }
      if [ -e "$TEST_STATE/legacy_port" ] && [ -e "$TEST_STATE/memvid_backend" ]; then
        printf 'HTTP/1.1 200 OK\r\n\r\n{"ok":true}'; exit 0
      fi
      [ -e "$TEST_STATE/memvid_ingress" ] || exit 7
      case "${TEST_INGRESS:-}" in
        mute) exit 28 ;;
        mute-after-stop) [ -e "$TEST_STATE/memvid_backend" ] || exit 28 ;;
        stuck-open) printf 'HTTP/1.1 200 OK\r\nX-Upstream: backend\r\n\r\n'; exit 0 ;;
        bare-503) printf 'HTTP/1.1 503 Service Unavailable\r\n\r\n'; exit 0 ;;
        no-retry-after) printf 'HTTP/1.1 503 Service Unavailable\r\n\r\n{"error":"ingress_unavailable"}'; exit 0 ;;
        no-body) printf 'HTTP/1.1 503 Service Unavailable\r\nRetry-After: 5\r\n\r\n'; exit 0 ;;
      esac
      if [ -e "$MEMVID_DATA_DIR/prestop/pre_stop" ] || [ ! -e "$TEST_STATE/memvid_backend" ] \
          || [ "${TEST_INGRESS:-}" = no-forward ]; then
        closed
      else
        printf 'HTTP/1.1 200 OK\r\nX-Upstream: backend\r\n\r\n{"ok":true}'
      fi
      exit 0 ;;
  esac
done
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
args="$*"
phase=""
[[ "$args" =~ compose.*build$ ]] && phase=build
[[ "$args" =~ ^pull\ ghcr ]] && phase=build   # image acquisition: local build (break glass) or registry pull
[[ "$args" =~ compose.*run.*scripts.run_migrations ]] && phase=migration
[[ "$args" =~ compose.*run.*scripts.verify_db_schema ]] && phase=verify
[[ "$args" =~ compose.*up\ -d$ ]] && phase=up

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
if [ "${1:-}" = image ] && [ "${2:-}" = inspect ]; then
  case "$args" in
    *'{{.Id}}'*) printf 'sha256:img0\n' ;;
    *revision*) printf '%s\n' "${TEST_IMAGE_REVISION:-$APP_BUILD_SHA}" ;;
  esac
  exit 0
fi
# Container model for the M1 controller: in $TEST_STATE, a file named after a container means it
# runs, stopped_<name> means it exists stopped, neither means absent; sha is the deployed commit.
# TEST_DOCKER: down (daemon does not answer), inspect-fail (per-container queries fail), ps-fail.
# TEST_STOP: stuck (the backend survives compose stop), kill (it exits 137).
if [ "${1:-}" = info ]; then [ "${TEST_DOCKER:-}" = down ] && exit 1; exit 0; fi
st() { if [ -e "$TEST_STATE/$1" ]; then echo running; elif [ -e "$TEST_STATE/stopped_$1" ]; then echo stopped; else echo absent; fi; }
# Container identity: kept across stop and start, new only when a container is first created.
start() {
  rm -f "$TEST_STATE/stopped_$1"; : >"$TEST_STATE/$1"
  [ -e "$TEST_STATE/id_$1" ] || printf '%s%s\n' "$1" "$(date +%s%N)" >"$TEST_STATE/id_$1"
}
if [[ "$args" =~ compose.*\ stop\ backend\ mindmap-worker$ ]]; then
  for c in memvid_backend memvid_mindmap_worker; do
    [ "$c" = memvid_backend ] && [ "${TEST_STOP:-}" = stuck ] && continue
    [ -e "$TEST_STATE/$c" ] && { rm -f "$TEST_STATE/$c"; : >"$TEST_STATE/stopped_$c"; }
  done
  # TEST_STOP vanish: the worker is removed during the stop; replaced: another container takes its name.
  [ "${TEST_STOP:-}" = vanish ] && rm -f "$TEST_STATE/stopped_memvid_mindmap_worker" "$TEST_STATE/id_memvid_mindmap_worker"
  [ "${TEST_STOP:-}" = replaced ] && printf 'other-container\n' >"$TEST_STATE/id_memvid_mindmap_worker"
  # fail-vanish: compose stop fails after the backend disappeared (Personal Dot 7971897689);
  # interrupt: the controller is killed during the stop, after the roles stopped.
  if [ "${TEST_STOP:-}" = fail-vanish ]; then
    rm -f "$TEST_STATE/stopped_memvid_backend" "$TEST_STATE/id_memvid_backend"; exit 1
  fi
  [ "${TEST_STOP:-}" = interrupt ] && kill -9 "$PPID"
  [ "${TEST_STOP:-}" = fail-clean ] && exit 1
  exit 0
fi
if [[ "$args" =~ compose.*\ up\ -d\ --no-deps\ backend\ mindmap-worker$ ]]; then
  rm -f "$TEST_STATE/legacy_port"; start memvid_backend; start memvid_mindmap_worker
  printf '%s\n' "$APP_BUILD_SHA" >"$TEST_STATE/sha"; exit 0
fi
if [[ "$args" =~ compose.*\ up\ -d\ --no-deps\ ingress$ ]]; then
  # TEST_FAIL_STEP ingress-up: the first cutover fails after the replacement roles started and
  # before the ingress did (FORWARD_ABORT_PLAN.md A4a).
  [ "${TEST_FAIL_STEP:-}" = ingress-up ] && exit 1
  start memvid_ingress; exit 0
fi
if [[ "$args" =~ compose.*\ stop\ ingress$ ]]; then
  [ "${TEST_FAIL_STEP:-}" = ingress-stop ] && exit 1
  [ -e "$TEST_STATE/memvid_ingress" ] && { rm -f "$TEST_STATE/memvid_ingress"; : >"$TEST_STATE/stopped_memvid_ingress"; }
  exit 0
fi
if [ "$phase" = up ]; then
  rm -f "$TEST_STATE/legacy_port"
  start memvid_backend; start memvid_mindmap_worker; start memvid_ingress
  printf '%s\n' "$APP_BUILD_SHA" >"$TEST_STATE/sha"
fi
if [ "${1:-}" = inspect ] && [ "${2:-}" = --format ]; then
  name="${4:-}"
  # Inspect by container id (the controller's stop intent): resolve it to the container's name.
  for f in "$TEST_STATE"/id_*; do
    [ -e "$f" ] && [ "$(cat "$f")" = "$name" ] && { name="${f##*/id_}"; break; }
  done
  [ "${TEST_DOCKER:-}" = inspect-fail ] && exit 1
  [ "$(st "$name")" = absent ] && exit 1
  case "$3" in
    '{{.State.Status}} {{.State.ExitCode}}')
      if [ "$(st "$name")" = running ]; then printf 'running 0\n'
      elif [ "$name" = memvid_mindmap_worker ] && [ -n "${TEST_WORKER_EXIT:-}" ]; then printf 'exited %s\n' "$TEST_WORKER_EXIT"
      else printf 'exited 0\n'; fi ;;
    '{{.State.Status}}')
      # TEST_STATUS=<name>=<status> (paused, restarting, ...) for an existing container.
      if [ "${TEST_STATUS%%=*}" = "$name" ]; then printf '%s\n' "${TEST_STATUS#*=}"
      elif [ "$(st "$name")" = running ]; then printf 'running\n'; else printf 'exited\n'; fi ;;
    '{{.State.ExitCode}}')
      if [ "$name" = memvid_backend ] && [ "${TEST_STOP:-}" = kill ]; then printf '137\n'
      elif [ "$name" = memvid_mindmap_worker ] && [ -n "${TEST_WORKER_EXIT:-}" ]; then printf '%s\n' "$TEST_WORKER_EXIT"
      else printf '0\n'; fi ;;
    '{{.Image}}')
      img=sha256:img0; [ "$name" = memvid_mindmap_worker ] && [ "${TEST_REOPEN:-}" = worker-image ] && img=sha256:other
      [ "${TEST_RUN_IMAGE:-}" ] && [ "$name" = memvid_backend ] && img="$TEST_RUN_IMAGE"
      printf '%s\n' "$img" ;;
    '{{.State.StartedAt}}') printf '2026-12-22T10:00:00.123456789Z\n' ;;
    '{{.Id}}@{{.State.FinishedAt}}')
      [ -e "$TEST_STATE/id_$name" ] || printf '%s-seed\n' "$name" >"$TEST_STATE/id_$name"
      printf '%s@%s\n' "$(cat "$TEST_STATE/id_$name")" "${TEST_FINISHED:-2026-12-22T10:05:00Z}" ;;
    '{{.Id}}')
      [ -e "$TEST_STATE/id_$name" ] || printf '%s-seed\n' "$name" >"$TEST_STATE/id_$name"
      cat "$TEST_STATE/id_$name" ;;
    '{{json .HostConfig.PortBindings}}')
      if [ "$name" = memvid_ingress ] || { [ "$name" = memvid_backend ] && [ -e "$TEST_STATE/legacy_port" ]; }; then
        printf '{"8080/tcp":[{"HostIp":"","HostPort":"8080"}]}\n'
      else
        printf '{}\n'
      fi ;;
    '{{range .Config.Env}}{{println .}}{{end}}') printf 'APP_BUILD_SHA=%s\n' "$(cat "$TEST_STATE/sha" 2>/dev/null)" ;;
    *) printf 'running\t0\thealthy\n' ;;   # scripts/health.sh
  esac
  exit 0
fi
if [ "${1:-}" = ps ] && [ "${2:-}" = -a ]; then
  [ "${TEST_DOCKER:-}" = inspect-fail ] && exit 1
  name="${5#name=^/}"; name="${name%\$}"
  [ "$(st "$name")" = absent ] || printf 'cid0\n'
  exit 0
fi
if [ "${1:-}" = ps ] && [[ "$args" =~ publish=8080 ]]; then
  [ "${TEST_DOCKER:-}" = ps-fail ] && exit 1
  { [ -e "$TEST_STATE/legacy_port" ] && [ -e "$TEST_STATE/memvid_backend" ]; } && printf 'legacy0\n'
  [ -e "$TEST_STATE/memvid_ingress" ] && printf 'ingress0\n'
  exit 0
fi
# The reopen probe inside the replacement backend (scripts/_lib.sh reopen_after_gate).
if [[ "$args" =~ compose.*exec\ -T\ backend\ python ]]; then
  [ "${TEST_REOPEN:-}" = worker-stopped ] && rm -f "$TEST_STATE/memvid_mindmap_worker"
  case "${TEST_REOPEN:-}" in
    wrong-revision) printf '503 pre_stop 200 0000000000000000000000000000000000000000 heartbeat=1\n' ;;
    no-heartbeat) printf '503 pre_stop 200 %s heartbeat=0\n' "$APP_BUILD_SHA" ;;
    *) printf '503 pre_stop 200 %s heartbeat=1\n' "$APP_BUILD_SHA" ;;
  esac
  exit 0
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
INGRESS_TRUSTED_PROXIES=173.245.48.0/20
TRUSTED_PROXY_CIDRS=173.245.48.0/20,172.31.250.2/32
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
assert_called "^sha=$A_SHA mig=[a-z]* args=pull $DIGEST_REF$"
assert_called "args=tag $DIGEST_REF memvid-backend:$A_SHA$"
assert_not_called 'compose .* build$'
assert_ledger "$A_SHA" deploy
# Order: old roles stopped, migration, read-only verification, then activation.
order="$(grep -nE 'compose .* stop backend mindmap-worker$|scripts.run_migrations|scripts.verify_db_schema|compose .* up -d$' "$DOCKER_LOG" | cut -d: -f1 | tr '
' ' ')"
[ "$(grep -cE 'compose .* stop backend mindmap-worker$|scripts.run_migrations|scripts.verify_db_schema|compose .* up -d$' "$DOCKER_LOG")" -eq 4 ] \
  && [ "$(printf '%s' "$order" | awk '{print ($1<$2 && $2<$3 && $3<$4) ? "ok" : "bad"}')" = ok ] \
  || { cat "$DOCKER_LOG" >&2; fail "expected stop -> migration -> verify_db_schema -> up, got lines $order"; }
grep -q "^.* $A_SHA deploy ref=$DIGEST_REF image=sha256:img0$" "$RECEIPTS_FILE" || { cat "$RECEIPTS_FILE" >&2; fail "no running-artifact receipt"; }
pass "A current CI-verified commit deploys its CI image by digest (stop, migration, verification, activation in that order; receipt recorded)"
# Only the one-shot migration and verification containers get the owner's URL.
grep -E 'scripts\.(run_migrations|verify_db_schema)' "$DOCKER_LOG" | grep -v 'mig=set .*-e MIGRATION_DATABASE_URL' \
  && { cat "$DOCKER_LOG" >&2; fail "a migration/verification run did not get the owner URL"; }
grep -E 'compose .* up -d$|compose .* build$' "$DOCKER_LOG" | grep 'mig=set' \
  && { cat "$DOCKER_LOG" >&2; fail "the owner URL reached build or the long-running containers"; }
grep -q 'dummy-owner' "$DOCKER_LOG" && { cat "$DOCKER_LOG" >&2; fail "the owner URL appeared on a command line"; }
pass "the owner URL reaches only migration and verification, never a command line or the services"

# M1 controller (365-PD-001/002/003). Scenario A's logs are restored after these.
grep -q 'ingress http://127.0.0.1:8080/health' "$CURL_LOG" || fail "the ingress was not checked"
[ ! -e "$DATA_DIR/prestop/pre_stop" ] || fail "marker left after a successful deploy"
assert_called 'compose .* exec -T backend python'
pass "ingress withdrawal before the migration, marker removed only after the reopen receipts (M1)"
cp "$DOCKER_LOG" "$DOCKER_LOG.a"; cp "$CURL_LOG" "$CURL_LOG.a"
nothing_changed() { # nothing stopped, migrated or started
  assert_not_called 'compose .* stop '
  assert_not_called 'scripts.run_migrations'
  assert_not_called 'compose .* up -d'
}
for mode in stuck-open mute bare-503 no-retry-after no-body; do
  reset_controls
  TEST_INGRESS="$mode"
  run_deploy 1 "$A_SHA"
  nothing_changed
  [ -e "$DATA_DIR/prestop/pre_stop" ] || fail "$mode: marker removed although the withdrawal was never seen"
  grep -q 'withdrawal not observed at the ingress' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "$mode: no withdrawal refusal"; }
done
pass "an ingress that stays open, answers nothing or answers an unidentified 503: HOLD before any stop or migration (365-PD-001)"
reset_controls
rm -f "$STATE_DIR/memvid_ingress"
run_deploy 1 "$A_SHA"
nothing_changed
grep -q "ingress topology 'ingress-down'" "$OUTPUT" || { cat "$OUTPUT" >&2; fail "established ingress down not refused"; }
pass "an established ingress that is not running is refused with nothing changed (365-PD-001)"
reset_controls
TEST_DOCKER=down run_deploy 1 "$A_SHA"
nothing_changed
grep -q "ingress topology 'unknown'" "$OUTPUT" || { cat "$OUTPUT" >&2; fail "unanswering Docker not refused as unknown"; }
reset_controls
topology_legacy
cp "$ENV_FILE" "$ENV_FILE.bak"; printf 'MEMVID_INGRESS_FIRST_CUTOVER=1\n' >>"$ENV_FILE"
TEST_DOCKER=down run_deploy 1 "$A_SHA"
nothing_changed
cp "$ENV_FILE.bak" "$ENV_FILE"
pass "a Docker daemon that does not answer is unknown topology, refused with nothing changed, first-cutover authorization included (365-PD-001)"
reset_controls
topology_legacy
run_deploy 1 "$A_SHA"
nothing_changed
[ ! -e "$DATA_DIR/prestop/pre_stop" ] || fail "marker set for a refused first cutover"
grep -q 'first cutover is not authorized' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "unauthorized first cutover not refused"; }
pass "legacy backend on 8080 without the owner's first-cutover authorization: refused, nothing changed (365-PD-001)"
reset_controls
topology_legacy
cp "$ENV_FILE" "$ENV_FILE.bak"; printf 'MEMVID_INGRESS_FIRST_CUTOVER=1\n' >>"$ENV_FILE"
run_deploy 0 "$A_SHA"
order="$(grep -nE 'compose .* stop backend mindmap-worker$|scripts.run_migrations|up -d --no-deps backend mindmap-worker$|up -d --no-deps ingress$|compose .* up -d$' "$DOCKER_LOG" | cut -d: -f1 | tr '
' ' ')"
[ "$(printf '%s' "$order" | awk 'NF==5 && $1<$2 && $2<$3 && $3<$4 && $4<$5 {print "ok"}')" = ok ] \
  || { cat "$DOCKER_LOG" >&2; fail "first cutover order: stop, migration, backend without 8080, ingress, rest; got $order"; }
[ -e "$DATA_DIR/prestop/ingress_owns_8080" ] || fail "cutover not recorded"
[ ! -e "$DATA_DIR/prestop/pre_stop" ] || fail "marker left after the first cutover"
reset_controls
run_deploy 0 "$A_SHA"
assert_not_called 'no-deps ingress'
grep -q 'ingress closed' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "after the cutover the routine withdrawal must apply"; }
cp "$ENV_FILE.bak" "$ENV_FILE"
pass "authorized first cutover: legacy stopped before the migration, 8080 freed, then the ingress; recorded once, routine withdrawal after (365-PD-001)"
# Personal Dot 7966667469 / 6467970818: per-container query failure, interrupted handover,
# old roles not drained, and record writes failing after traffic reopened.
reset_controls
TEST_DOCKER=inspect-fail run_deploy 1 "$A_SHA"
nothing_changed
grep -q "ingress topology 'unknown'" "$OUTPUT" || { cat "$OUTPUT" >&2; fail "failed container query not refused as unknown"; }
reset_controls
topology_legacy
: >"$STATE_DIR/stopped_memvid_ingress"
cp "$ENV_FILE" "$ENV_FILE.bak"; printf 'MEMVID_INGRESS_FIRST_CUTOVER=1\n' >>"$ENV_FILE"
run_deploy 1 "$A_SHA"
nothing_changed
grep -q "ingress topology 'unknown'" "$OUTPUT" || { cat "$OUTPUT" >&2; fail "interrupted handover (stopped ingress, no handover file) not refused"; }
cp "$ENV_FILE.bak" "$ENV_FILE"
pass "a failed per-container query and an interrupted first handover are unknown topology, refused with nothing changed (365-PD-001)"
for mode in stuck kill; do
  reset_controls
  TEST_STOP="$mode" run_deploy 1 "$A_SHA"
  assert_not_called 'scripts.run_migrations'
  assert_not_called 'compose .* up -d'
  grep -q 'old roles not seen stopped by a graceful exit' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "$mode: undrained old role not refused"; }
  grep -q 'HOLD confirmed after the failure' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "$mode: no confirmed HOLD"; }
done
reset_controls
topology_legacy
cp "$ENV_FILE" "$ENV_FILE.bak"; printf 'MEMVID_INGRESS_FIRST_CUTOVER=1\n' >>"$ENV_FILE"
TEST_STOP=stuck run_deploy 1 "$A_SHA"
assert_not_called 'scripts.run_migrations'
grep -q 'old roles seen stopped' "$OUTPUT" && { cat "$OUTPUT" >&2; fail "claimed the legacy roles stopped while the backend runs"; }
[ -e "$DATA_DIR/prestop/incident" ] || { cat "$OUTPUT" >&2; fail "first cutover with a surviving legacy backend not recorded as an incident"; }
cp "$ENV_FILE.bak" "$ENV_FILE"
pass "old roles that survive the stop or are killed: no migration, HOLD (or an incident on the first cutover) (365-PD-001)"
reset_controls
topology_legacy
cp "$ENV_FILE" "$ENV_FILE.bak"; printf 'MEMVID_INGRESS_FIRST_CUTOVER=1\n' >>"$ENV_FILE"
TEST_DOCKER=ps-fail run_deploy 1 "$A_SHA"
assert_not_called 'no-deps ingress'
grep -q 'cannot list who publishes 8080' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "failed port listing not refused"; }
reset_controls
topology_legacy
TEST_CUTOVER_FILE="$TMP/no-such-dir/ingress_owns_8080" run_deploy 1 "$A_SHA"
[ -e "$DATA_DIR/prestop/pre_stop" ] || fail "handover write failure left traffic open"
grep -q 'HOLD confirmed after the failure' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "handover write failure: no confirmed HOLD"; }
cp "$ENV_FILE.bak" "$ENV_FILE"
reset_controls
mkdir -p "$TMP/receipts-as-dir"
TEST_RECEIPTS="$TMP/receipts-as-dir" run_deploy 1 "$A_SHA"
[ -e "$DATA_DIR/prestop/pre_stop" ] || fail "receipt write failure left traffic open"
grep -q 'HOLD confirmed after the failure' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "receipt write failure: no confirmed HOLD"; }
# Traffic was reopened and the records are incomplete: the pending record stays for the owner.
grep -q " sha256:img0 ref=$DIGEST_REF\$" "$DATA_DIR/prestop/records_pending" 2>/dev/null || fail "receipt write failure after reopen left no pending record"
grep -q 'ingress forwarding to the replacement again' "$OUTPUT" || fail "scenario did not reach the reopen"
pass "a failed port listing stops the cutover; a handover or receipt write failing after reopen returns to a confirmed HOLD (365-PD-001/002)"
# FORWARD_ABORT_PLAN.md A4a / A4b: a first cutover that fails after the legacy backend stopped
# and before the handover is recorded is the controller's own "interrupted" state, held with
# nothing answering for the backend, and resumed only by an authorized deploy.
first_cutover_order() { # stop roles, [stop ingress,] migration, backend without 8080, ingress, rest
  local pat='compose .* stop backend mindmap-worker$|scripts.run_migrations|up -d --no-deps backend mindmap-worker$|up -d --no-deps ingress$|compose .* up -d$'
  [ "${1:-}" = with-ingress-stop ] && pat='compose .* stop backend mindmap-worker$|compose .* stop ingress$|scripts.run_migrations|up -d --no-deps backend mindmap-worker$|up -d --no-deps ingress$|compose .* up -d$'
  grep -nE "$pat" "$DOCKER_LOG" | cut -d: -f1 | tr '\n' ' '
}
resume_released() { # $1 label: the resumed cutover ended released with controller-written records
  [ -e "$DATA_DIR/prestop/ingress_owns_8080" ] || fail "$1: handover not recorded by the resumed cutover"
  [ ! -e "$DATA_DIR/prestop/pre_stop" ] || fail "$1: marker left after the resumed cutover"
  [ ! -e "$DATA_DIR/prestop/first_cutover_started" ] || fail "$1: first-cutover intent left after the handover"
  [ ! -e "$DATA_DIR/prestop/incident" ] || fail "$1: incident recorded"
  [ ! -e "$DATA_DIR/prestop/records_pending" ] || fail "$1: records left pending"
  tail -n 1 "$RECEIPTS_FILE" | grep -q " $A_SHA deploy ref=$DIGEST_REF image=sha256:img0\$" \
    || { tail -n 2 "$RECEIPTS_FILE" >&2; fail "$1: no controller receipt for the resumed deploy"; }
  grep -q 'ingress forwarding to the replacement again' "$OUTPUT" || fail "$1: no forwarding after the resume"
}
cp "$ENV_FILE" "$ENV_FILE.bak"; printf 'MEMVID_INGRESS_FIRST_CUTOVER=1\n' >>"$ENV_FILE"
# A4a: replacement roles running without 8080, the ingress never started.
reset_controls
topology_legacy
TEST_FAIL_STEP=ingress-up run_deploy 1 "$A_SHA"
[ -e "$DATA_DIR/prestop/pre_stop" ] || fail "A4a: marker not kept"
grep -qxE '[0-9T:Z-]{20} legacy' "$DATA_DIR/prestop/first_cutover_started" || fail "A4a: first-cutover intent not recorded"
[ ! -e "$DATA_DIR/prestop/incident" ] || { cat "$OUTPUT" >&2; fail "A4a: held state recorded as an incident"; }
[ ! -e "$DATA_DIR/prestop/ingress_owns_8080" ] || fail "A4a: handover recorded without an ingress"
grep -q 'first cutover stopped: no ingress running, nothing publishes or answers on 8080' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "A4a: hold not confirmed"; }
[ -e "$STATE_DIR/memvid_backend" ] && [ ! -e "$STATE_DIR/memvid_ingress" ] || fail "A4a scenario: expected the replacement backend running and no ingress"
expect_status 1 base_env bash "$SERVER/scripts/restart.sh"
grep -q "topology: interrupted" "$OUTPUT" || { cat "$OUTPUT" >&2; fail "A4a: restart not refused on the interrupted cutover"; }
: >"$DOCKER_LOG"
run_rollback 1 "$A_SHA"
nothing_changed
grep -q 'resumed only by deploy.sh' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "A4a: rollback not refused on the interrupted cutover"; }
: >"$DOCKER_LOG"
run_deploy 0 "$A_SHA"
order="$(first_cutover_order)"
[ "$(printf '%s' "$order" | awk 'NF==5 && $1<$2 && $2<$3 && $3<$4 && $4<$5 {print "ok"}')" = ok ] \
  || { cat "$DOCKER_LOG" >&2; fail "A4a resume order: stop, migration, backend without 8080, ingress, rest; got $order"; }
grep -q 'resuming the interrupted first cutover' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "A4a: not resumed through the interrupted path"; }
resume_released A4a
pass "A4a: a first cutover failing before its ingress started is held without an incident, refused by restart and rollback, and resumed by deploy to released with controller records"
# A4b: the ingress started, the reopen failed, the handover was never recorded.
reset_controls
topology_legacy
TEST_REOPEN=no-heartbeat run_deploy 1 "$A_SHA"
grep -q 'HOLD confirmed after the failure' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "A4b: no confirmed HOLD"; }
[ -e "$STATE_DIR/memvid_ingress" ] && [ ! -e "$DATA_DIR/prestop/ingress_owns_8080" ] || fail "A4b scenario: expected a running ingress without handover"
[ ! -e "$DATA_DIR/prestop/incident" ] || fail "A4b: incident recorded"
# Without the owner's authorization the interrupted cutover is not touched.
cp "$ENV_FILE.bak" "$ENV_FILE"
: >"$DOCKER_LOG"
run_deploy 1 "$A_SHA"
nothing_changed
grep -q 'resumed only while it is still authorized' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "A4b: unauthorized resume not refused"; }
printf 'MEMVID_INGRESS_FIRST_CUTOVER=1\n' >>"$ENV_FILE"
: >"$DOCKER_LOG"
run_deploy 0 "$A_SHA"
order="$(first_cutover_order with-ingress-stop)"
[ "$(printf '%s' "$order" | awk 'NF==6 && $1<$2 && $2<$3 && $3<$4 && $4<$5 && $5<$6 {print "ok"}')" = ok ] \
  || { cat "$DOCKER_LOG" >&2; fail "A4b resume order: stop roles, stop ingress, migration, backend, ingress, rest; got $order"; }
resume_released A4b
pass "A4b: a first cutover failing after its ingress started is a confirmed HOLD, refused without authorization, and resumed by deploy to released with controller records"
# A4b with the resume failing at the ingress stop: no migration, HOLD (nothing answers or the
# ingress's 503), and the same state resumes on the next run.
reset_controls
topology_legacy
TEST_REOPEN=no-heartbeat run_deploy 1 "$A_SHA"
: >"$DOCKER_LOG"
TEST_FAIL_STEP=ingress-stop run_deploy 1 "$A_SHA"
assert_not_called 'scripts.run_migrations'
grep -q 'could not stop the ingress of the interrupted first cutover' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "failed ingress stop not refused"; }
grep -q 'HOLD confirmed after the failure' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "failed ingress stop: no confirmed HOLD"; }
: >"$DOCKER_LOG"
run_deploy 0 "$A_SHA"
resume_released "A4b after a failed resume"
pass "a resume failing at the ingress stop migrates nothing, keeps the HOLD, and the next deploy resumes it"
# The intent decides nothing unless it is the controller's own record with the marker present.
for bad in tampered no-marker; do
  reset_controls
  topology_legacy
  TEST_FAIL_STEP=ingress-up run_deploy 1 "$A_SHA"
  case "$bad" in
    tampered) printf 'resume please\n' >"$DATA_DIR/prestop/first_cutover_started" ;;
    no-marker) rm -f "$DATA_DIR/prestop/pre_stop" ;;
  esac
  : >"$DOCKER_LOG"
  run_deploy 1 "$A_SHA"
  nothing_changed
  grep -q "ingress topology 'unknown'" "$OUTPUT" || { cat "$OUTPUT" >&2; fail "$bad: interrupted cutover without the controller's record not refused as unknown"; }
done
pass "an altered first-cutover intent, or a missing marker, leaves the state unknown: refused, nothing changed"
cp "$ENV_FILE.bak" "$ENV_FILE"
reset_controls
git -C "$SERVER" -c advice.detachedHead=false checkout -q --detach "$OLD_SHA"
expect_status 1 base_env bash "$SERVER/scripts/restart.sh"
grep -q 'restart refused: last receipt' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "restart on another checkout not refused"; }
assert_not_called 'compose .* stop '
git -C "$SERVER" -c advice.detachedHead=false checkout -q --detach "$A_SHA"
reset_controls
TEST_RUN_IMAGE=sha256:other expect_status 1 base_env bash "$SERVER/scripts/restart.sh"
grep -q 'restart refused: last receipt' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "restart of an unrecorded running image not refused"; }
assert_not_called 'compose .* stop '
reset_controls
TEST_REOPEN=worker-image expect_status 1 base_env bash "$SERVER/scripts/restart.sh"
grep -q 'the worker container runs sha256:other' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "restart with a worker on another image not refused"; }
assert_not_called 'compose .* stop '
pass "restart only restarts what the last receipt, the running backend, the worker and the checkout agree on (365-PD-002)"

# Personal Dot 6468831704 / 7968472561: an unclean stop is remembered across runs until the owner
# reconciles that container; only complete states count; a role gone or replaced is not drained.
UNCLEAN="$DATA_DIR/prestop/unclean_stop"; RECONCILED="$DATA_DIR/prestop/reconciled_stops"
reset_controls
rm -f "$STATE_DIR/memvid_mindmap_worker"; : >"$STATE_DIR/stopped_memvid_mindmap_worker"
TEST_WORKER_EXIT=137 expect_status 1 base_env bash "$SERVER/scripts/restart.sh"
grep -q 'exit code 137 and was never reconciled' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "a worker that died before the run was accepted"; }
assert_not_called 'compose .* stop '
[ ! -e "$DATA_DIR/prestop/pre_stop" ] || fail "marker set although the run refused before the withdrawal"
grep -q 'memvid_mindmap_worker .* exit code 137' "$UNCLEAN" || fail "the dead worker was not recorded as an unclean stop"
: >"$DOCKER_LOG"
TEST_WORKER_EXIT=137 expect_status 1 base_env bash "$SERVER/scripts/restart.sh"
grep -q 'an unclean stop is recorded' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "second run did not refuse on the recorded unclean stop"; }
assert_not_called 'compose .* stop '
# The owner reconciles that container's Guided jobs, then marks it reconciled (checklist).
awk '{print $3}' "$UNCLEAN" >>"$RECONCILED"; rm -f "$UNCLEAN"
# The owner's reconciliation names that one stop: a later stop of the same container is not excused.
rm -f "$STATE_DIR/memvid_mindmap_worker"; : >"$STATE_DIR/stopped_memvid_mindmap_worker"
: >"$DOCKER_LOG"
TEST_FINISHED=2026-12-22T11:00:00Z TEST_WORKER_EXIT=137 expect_status 1 base_env bash "$SERVER/scripts/restart.sh"
grep -q 'exit code 137 and was never reconciled' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "a reconciliation excused a later stop of the same container"; }
assert_not_called 'compose .* stop '
rm -f "$UNCLEAN"
TEST_WORKER_EXIT=137 expect_status 0 base_env bash "$SERVER/scripts/restart.sh"
grep -q 'reopen receipts met' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "restart after reconciliation did not reopen"; }
pass "a role that died before the run is refused and recorded; refused again on the next run; accepted only once its container is reconciled (365-PD-001)"

reset_controls
TEST_STOP="kill" run_deploy 1 "$A_SHA"
assert_not_called 'scripts.run_migrations'
grep -q 'memvid_backend .* exit code 137' "$UNCLEAN" || fail "a forced kill during the stop was not recorded"
[ -e "$DATA_DIR/prestop/pre_stop" ] || fail "no HOLD after a forced kill"
# Second run on the same (stopped, 137) state: refused, not passed as "already stopped".
: >"$DOCKER_LOG"
TEST_STOP="kill" run_deploy 1 "$A_SHA"
grep -q 'an unclean stop is recorded' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "second run passed a role killed by the first run"; }
assert_not_called 'compose .* stop '
assert_not_called 'scripts.run_migrations'
pass "a role killed during the stop: no migration, HOLD, and the next run refuses until it is reconciled (365-PD-001)"

for mode in vanish replaced; do
  reset_controls
  TEST_STOP="$mode" run_deploy 1 "$A_SHA"
  assert_not_called 'scripts.run_migrations'
  case "$mode" in
    vanish) grep -q 'memvid_mindmap_worker .* absent after the stop' "$UNCLEAN" || { cat "$OUTPUT" >&2; fail "a worker gone after the stop was accepted"; } ;;
    replaced) grep -q 'memvid_mindmap_worker .* replaced during the stop' "$UNCLEAN" || { cat "$OUTPUT" >&2; fail "a replaced worker was accepted"; } ;;
  esac
done
for status in paused restarting created removing dead; do
  reset_controls
  TEST_STATUS="memvid_backend=$status" run_deploy 1 "$A_SHA"
  nothing_changed
  [ ! -e "$DATA_DIR/prestop/pre_stop" ] || fail "$status: marker set"
  grep -q "ingress topology 'unknown'" "$OUTPUT" || { cat "$OUTPUT" >&2; fail "$status backend not refused as unknown"; }
done
reset_controls
rm -f "$DATA_DIR/prestop/ingress_owns_8080"
run_deploy 1 "$A_SHA"
nothing_changed
grep -q "ingress topology 'unknown'" "$OUTPUT" || { cat "$OUTPUT" >&2; fail "a running ingress without the handover record was accepted"; }
pass "a role gone or replaced during the stop is recorded unclean; paused, restarting, created, removing, dead and a running ingress without the handover record are unknown, refused with nothing changed (365-PD-001)"

# An interrupted run (killed after the reopen, before its records): the pending record stays and
# every later run refuses until the owner reconciles; a completed run leaves none.
PENDING="$DATA_DIR/prestop/records_pending"
reset_controls
run_deploy 0 "$A_SHA"
[ ! -e "$PENDING" ] || fail "a completed deploy left a pending record"
printf '2026-12-22T00:00:00Z %s sha256:img0\n' "$A_SHA" >"$PENDING"
: >"$DOCKER_LOG"
run_deploy 1 "$A_SHA"
nothing_changed
grep -q 'records were not all written' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "a pending record did not stop the next deploy"; }
expect_status 1 base_env bash "$SERVER/scripts/restart.sh"
grep -q 'records were not all written' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "a pending record did not stop restart"; }
pass "a reopen whose records were not all written is remembered and refuses every later run until reconciled (365-PD-002)"

# Personal Dot 6470427875 / 7971897689: the stop is recorded before it starts, so a stop that
# fails or is interrupted is verified on the next run; an absent role is not silently accepted;
# only the controller's own handover record counts.
INTENT="$DATA_DIR/prestop/stop_intent"
reset_controls
TEST_STOP=fail-vanish run_deploy 1 "$A_SHA"
assert_not_called 'scripts.run_migrations'
grep -q 'memvid_backend .* absent after the stop' "$UNCLEAN" || { cat "$OUTPUT" >&2; fail "a failed stop that lost the backend was not recorded"; }
: >"$DOCKER_LOG"
run_deploy 1 "$A_SHA"
grep -q 'an unclean stop is recorded' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "the run after a failed stop went on"; }
nothing_changed
reset_controls
TEST_STOP=fail-clean run_deploy 1 "$A_SHA"
grep -q 'compose stop returned 1 although every role it stopped exited 0' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "a failed compose stop went on to the migration"; }
assert_not_called 'scripts.run_migrations'
[ -e "$DATA_DIR/prestop/pre_stop" ] || fail "no HOLD after a failed compose stop"
pass "compose stop failing: recorded unclean if a role disappeared (the next run refuses), HOLD and no migration even when every role exited 0 (365-PD-001)"

reset_controls
TEST_STOP=interrupt run_deploy 137 "$A_SHA"
[ -s "$INTENT" ] || fail "a stop killed half way left no stop record"
grep -q '^memvid_mindmap_worker ' "$INTENT" || fail "the stop record does not name the worker"
assert_not_called 'scripts.run_migrations'
: >"$DOCKER_LOG"
TEST_WORKER_EXIT=137 run_deploy 1 "$A_SHA"
grep -q 'memvid_mindmap_worker .* found exited 137 after an unverified stop' "$UNCLEAN" || { cat "$OUTPUT" >&2; fail "a role killed during an interrupted stop was not recorded"; }
nothing_changed
# Reconciled by the owner: the next run accepts that container and goes on.
awk '{print $3}' "$UNCLEAN" >>"$RECONCILED"; rm -f "$UNCLEAN"
: >"$DOCKER_LOG"
TEST_WORKER_EXIT=137 run_deploy 0 "$A_SHA"
grep -q 'from an unverified stop: reconciled by the owner' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "a reconciled container from an unverified stop was not accepted"; }
[ ! -e "$INTENT" ] || fail "stop record left after the reconciled run"
reset_controls
TEST_STOP=interrupt run_deploy 137 "$A_SHA"
: >"$DOCKER_LOG"
run_deploy 0 "$A_SHA"
grep -q 'earlier unverified stop checked' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "a clean interrupted stop was not verified"; }
[ ! -e "$INTENT" ] || fail "stop record left after verification"
pass "a stop interrupted half way is verified on the next run: recorded unclean if a role did not exit 0, otherwise the run goes on (365-PD-001)"

reset_controls
rm -f "$STATE_DIR/memvid_mindmap_worker" "$STATE_DIR/id_memvid_mindmap_worker"
run_deploy 1 "$A_SHA"
grep -q 'memvid_mindmap_worker is absent and was never reconciled' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "an absent worker was accepted"; }
nothing_changed
awk '{print $3}' "$UNCLEAN" >>"$RECONCILED"; rm -f "$UNCLEAN"
: >"$DOCKER_LOG"
run_deploy 0 "$A_SHA"
! grep -qx 'absent:memvid_mindmap_worker' "$RECONCILED" || fail "the absent reconciliation was not used up"
pass "an absent role outside a fresh host is recorded and refused until the owner reconciles it, once (365-PD-001)"

for junk in empty dir text extra trailing nonewline samelength; do
  reset_controls
  rm -f "$DATA_DIR/prestop/ingress_owns_8080"
  case "$junk" in
    empty) : >"$DATA_DIR/prestop/ingress_owns_8080" ;;
    dir) mkdir "$DATA_DIR/prestop/ingress_owns_8080" ;;
    text) printf 'yes\n' >"$DATA_DIR/prestop/ingress_owns_8080" ;;
    extra) printf '2026-01-01T00:00:00Z\nyes\n' >"$DATA_DIR/prestop/ingress_owns_8080" ;;
    trailing) printf '2026-01-01T00:00:00Z\nyes' >"$DATA_DIR/prestop/ingress_owns_8080" ;;
    nonewline) printf '2026-01-01T00:00:00Z' >"$DATA_DIR/prestop/ingress_owns_8080" ;;
    # 21 bytes, one line, not a UTC time: only the form check refuses it.
    samelength) printf 'not-a-handover-time!\n' >"$DATA_DIR/prestop/ingress_owns_8080" ;;
  esac
  run_deploy 1 "$A_SHA"
  nothing_changed
  grep -q "ingress topology 'unknown'" "$OUTPUT" || { cat "$OUTPUT" >&2; fail "$junk handover entry accepted"; }
  rm -rf "$DATA_DIR/prestop/ingress_owns_8080"
done
pass "only the controller's own handover record counts: an empty file, a directory, other text, extra lines, trailing text or a same-length line that is not a UTC time are unknown (365-PD-001)"
reset_controls
TEST_INGRESS=no-forward
run_deploy 1 "$A_SHA"
[ -e "$DATA_DIR/prestop/pre_stop" ] || fail "marker not re-established after a failed reopen"
grep -q 'HOLD confirmed after the failure' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "no confirmed HOLD after a failed reopen"; }
[ ! -e "$DATA_DIR/prestop/incident" ] || fail "incident recorded although the HOLD was confirmed"
pass "marker removed but the ingress never forwards: marker back and HOLD confirmed (365-PD-002)"
for reopen in wrong-revision no-heartbeat worker-image worker-stopped; do
  reset_controls
  TEST_REOPEN="$reopen"
  run_deploy 1 "$A_SHA"
  assert_called 'compose .* up -d$'
  [ -e "$DATA_DIR/prestop/pre_stop" ] || fail "$reopen: marker removed although the receipts were not met"
  grep -q 'reopen receipts not met' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "$reopen: no receipt refusal"; }
done
pass "wrong revision, no fresh worker heartbeat, a worker on another image or a stopped worker: HOLD kept (365-PD-002)"
reset_controls
TEST_INGRESS=mute-after-stop TEST_FAIL_PHASE=migration TEST_FAIL_CODE=1
run_deploy 1 "$A_SHA"
[ -e "$DATA_DIR/prestop/incident" ] || { cat "$OUTPUT" >&2; fail "unconfirmed HOLD not recorded as an incident"; }
TEST_FAIL_PHASE="" TEST_INGRESS=""
: >"$DOCKER_LOG"
run_deploy 1 "$A_SHA"
nothing_changed
grep -q 'an ingress incident is recorded' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "deploy ran over a recorded incident"; }
expect_status 1 base_env bash "$SERVER/scripts/restart.sh"
grep -q 'an ingress incident is recorded' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "restart ran over a recorded incident"; }
pass "a HOLD that cannot be confirmed becomes a recorded incident that stops later deploys and restarts (365-PD-002)"
reset_controls
expect_status 1 base_env env MEMVID_BACKEND_IMAGE= bash "$SERVER/scripts/deploy.sh" "$A_SHA"
nothing_changed
assert_not_called 'compose .* build$'
grep -q 'no selected image' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "deploy without a CI image not refused"; }
reset_controls
expect_status 1 base_env env MEMVID_BACKEND_IMAGE=memvid-backend:latest bash "$SERVER/scripts/deploy.sh" "$A_SHA"
assert_not_called 'compose .* (build|up -d)$'
assert_not_called 'args=pull '
reset_controls
expect_status 1 base_env env TEST_IMAGE_REVISION=wrong bash "$SERVER/scripts/deploy.sh" "$A_SHA"
nothing_changed
assert_not_called 'args=tag '
pass "a deploy runs only the CI image, by digest, with this commit as its revision label; building here needs break glass (365-PD-003)"
unset TEST_IMAGE_REVISION
reset_controls
expect_status 0 base_env bash "$SERVER/scripts/restart.sh"
assert_called 'compose .* stop backend mindmap-worker$'
grep -q 'ingress closed' "$OUTPUT" && grep -q 'reopen receipts met' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "restart bypassed the controller"; }
expect_status 1 base_env bash "$SERVER/scripts/restart.sh" backend
reset_controls
expect_status 0 base_env bash "$SERVER/scripts/stop.sh"
[ -e "$DATA_DIR/prestop/pre_stop" ] || fail "stop left traffic open"
[ -e "$STATE_DIR/memvid_backend" ] && fail "stop did not stop the backend"
expect_status 0 base_env bash "$SERVER/scripts/restart.sh"
[ ! -e "$DATA_DIR/prestop/pre_stop" ] || fail "restart did not reopen after the gate"
reset_controls
topology_legacy
expect_status 1 base_env bash "$SERVER/scripts/restart.sh"
assert_not_called 'compose .* stop '
pass "restart and stop go through the controller (lock, withdrawal, receipts); single-service and legacy restarts refused (365-PD-002)"
cp "$DOCKER_LOG.a" "$DOCKER_LOG"; cp "$CURL_LOG.a" "$CURL_LOG"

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
assert_not_called 'args=pull '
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
  assert_not_called 'args=pull '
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
assert_not_called 'args=pull '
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
assert_not_called 'args=pull '
for mode in curl-fail bad-json no-count string-count; do
  reset_controls
  CI_MODE="$mode"
  run_deploy 1 "$B_SHA"
  assert_not_called 'compose .* build$'
  assert_not_called 'args=pull '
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
assert_not_called 'args=pull '
rm -f "$SERVER/BE/untracked.txt"
reset_controls
printf 'stale\n' >"$SERVER/BE/stale.so"
run_deploy 1 "$B_SHA"
assert_not_called 'compose .* build$'
assert_not_called 'args=pull '
reset_controls
run_rollback 1 "$B_SHA"
assert_not_called 'compose .* build$'
assert_not_called 'args=pull '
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
expect_status 1 base_env env MEMVID_BREAK_GLASS=1 bash "$SERVER/scripts/rollback.sh" "$C_SHA"
grep -q 'no deployed registry artifact is recorded' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "break glass rolled back to a never-deployed artifact"; }
assert_not_called 'compose .* (build|stop|up -d)'
seed_receipt "$C_SHA"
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
assert_not_called 'args=pull '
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
  assert_not_called 'args=pull '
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
# A recorded artifact, so only the archive marker can refuse it.
seed_receipt "$E_SHA"
printf 'ARCHIVE_CONTRACT_VERSION = 1\n' >"$SOURCE/BE/shared/archive_contract.py"
printf 'archive\n' >"$SOURCE/revision.txt"
git -C "$SOURCE" add -A
git -C "$SOURCE" commit -m "archive-aware" >/dev/null
D_SHA="$(git -C "$SOURCE" rev-parse HEAD)"
seed_receipt "$D_SHA"
git -C "$SOURCE" push origin HEAD:main >/dev/null
git -C "$SERVER" fetch origin main >/dev/null
reset_controls
TEST_PREFLIGHT_OUTPUT="archive_schema=1 history_topics=3 guard=1"
expect_status 1 base_env env MEMVID_BREAK_GLASS=1 bash "$SERVER/scripts/rollback.sh" "$E_SHA"
refused_before_checkout
grep -q "predates the review-topic archive" "$OUTPUT" || { cat "$OUTPUT" >&2; fail "keyword-only target refused for another reason than the archive marker"; }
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

# M1 rollback (365-PD-002/003): through the controller, on the recorded artifact; a target from
# before the ingress is refused before any checkout, break glass included.
reset_controls
git -C "$SERVER" -c advice.detachedHead=false checkout -q --detach "$B_SHA"
run_rollback 0 "$A_SHA"
assert_called 'compose .* stop backend mindmap-worker$'
assert_called "args=pull $DIGEST_REF$"
assert_not_called 'compose .* build$'
grep -q 'reopen receipts met' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "rollback reopened without the receipts"; }
grep -q " $A_SHA rollback ref=$DIGEST_REF " "$RECEIPTS_FILE" || { cat "$RECEIPTS_FILE" >&2; fail "rollback receipt missing"; }
git -C "$SOURCE" -c advice.detachedHead=false checkout -q --detach "$OLD_SHA"
sed -i 's/^  ingress:$/  edge-proxy-removed:/' "$SOURCE/docker-compose.prod.yml"
git -C "$SOURCE" commit -qam "pre-ingress layout"
PRE_SHA="$(git -C "$SOURCE" rev-parse HEAD)"
git -C "$SOURCE" push -q origin "HEAD:refs/heads/pre-ingress"
git -C "$SOURCE" checkout -q main
git -C "$SERVER" fetch -q origin pre-ingress
reset_controls
before="$(git -C "$SERVER" rev-parse HEAD)"
expect_status 1 base_env env MEMVID_BREAK_GLASS=1 bash "$SERVER/scripts/rollback.sh" "$PRE_SHA"
assert_head "$before"
assert_not_called 'compose .* (build|stop|up -d)'
grep -q 'predates the M1 ingress' "$OUTPUT" || { cat "$OUTPUT" >&2; fail "pre-ingress rollback target not refused"; }
pass "rollback uses the recorded artifact and the controller; a pre-ingress target is refused before checkout, break glass included (RG-07)"

printf 'All deploy pinning scenarios passed.\n'
