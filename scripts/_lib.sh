#!/usr/bin/env bash
# Shared helpers for scripts/*.sh — sourced, not run directly.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
COMPOSE_FILE="$REPO_ROOT/docker-compose.prod.yml"
ENV_FILE="${MEMVID_ENV_FILE:-/opt/memvid/env/.env}"
# The table owner's credential (MIGRATION_DATABASE_URL) lives ONLY here, mode 600. Every
# long-running container reads ENV_FILE (compose env_file), so the owner URL must never
# be in it (Codex task60); it reaches the one-shot migration containers only.
MIGRATION_ENV_FILE="${MEMVID_MIGRATION_ENV_FILE:-/opt/memvid/env/migration.env}"
DATA_DIR="${MEMVID_DATA_DIR:-/opt/memvid/data}"
BACKUP_DIR="${MEMVID_BACKUP_DIR:-/opt/memvid/backups}"

# Every variable the app cannot run correctly without, checked before build.
# VITE_API_BASE is deliberately absent: the frontend build (and its own
# CORS-facing origin) lives entirely on Render now, not in this compose file.
REQUIRED_ENV_VARS=(
  DATABASE_URL
  SUPABASE_URL
  SUPABASE_SECRET_KEY
  SUPABASE_STORAGE_BUCKET
  AUTH_SECRET
  GEMINI_API_KEY
  FPT_AI_API_KEY
  ALEMBIC_PRODUCTION_HOST
  ALEMBIC_PRODUCTION_DB
  INGRESS_TRUSTED_PROXIES
)

# Every directory the compose stack bind-mounts.
REQUIRED_DATA_DIRS=(
  "$DATA_DIR/index"
  "$DATA_DIR/memory"
  "$DATA_DIR/input_docs"
  "$BACKUP_DIR"
)

# Every FILE the compose stack bind-mounts (as opposed to a directory) —
# these are the ones Docker will silently auto-create as a directory if
# missing, which breaks whatever expects to open them as a file.
REQUIRED_DATA_FILES=(
  "$DATA_DIR/memory/checkpoints.sqlite"
)

log()  { printf '[%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"; }
die()  { printf '[%s] ERROR: %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >&2; exit 1; }

require_file() {
  [ -f "$1" ] || die "required file not found: $1"
}

require_compose_file() {
  require_file "$COMPOSE_FILE"
}

require_env_file() {
  require_file "$ENV_FILE"
}

compose() {
  docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" "$@"
}

# Read one KEY=value line's value out of ENV_FILE. Last match wins (matches
# how a real .env is actually sourced). Empty string if unset or file absent.
env_value() {
  local key="$1"
  [ -f "$ENV_FILE" ] || { printf ''; return 0; }
  # `|| true`: an absent key is an empty value, not a failure. Without it, grep's exit 1
  # under `set -euo pipefail` killed validate_env silently, before it could name the
  # missing variable (found 2026-11-21 by the role-separation deploy test).
  { grep -E "^${key}=" "$ENV_FILE" || true; } | tail -1 | cut -d'=' -f2-
}

migration_env_value() {
  local key="$1"
  [ -f "$MIGRATION_ENV_FILE" ] || { printf ''; return 0; }
  { grep -E "^${key}=" "$MIGRATION_ENV_FILE" || true; } | tail -1 | cut -d'=' -f2-
}

# A one-shot `compose run` for migrations, schema verification and the rollback
# preflight: the only containers that get the owner's URL. `-e NAME` without a value
# passes it from this subshell's environment, never on a command line.
compose_migration() {
  local url
  url="$(migration_env_value MIGRATION_DATABASE_URL)"
  [ -n "$url" ] || { log "MIGRATION_DATABASE_URL is missing in $MIGRATION_ENV_FILE"; return 2; }
  ( export MIGRATION_DATABASE_URL="$url"
    compose run --rm -e ALEMBIC_ALLOW_PRODUCTION=1 -e MIGRATION_DATABASE_URL "$@" )
}

# Fail before build/deploy if any critical variable is missing or empty.
validate_env() {
  require_env_file
  local var val missing=()
  for var in "${REQUIRED_ENV_VARS[@]}"; do
    val="$(env_value "$var")"
    [ -n "$val" ] || missing+=("$var")
  done
  # The owner's URL: required, in MIGRATION_ENV_FILE only (docs/RUNBOOK_DB_ROLES.md).
  [ -z "$(env_value MIGRATION_DATABASE_URL)" ]     || die "MIGRATION_DATABASE_URL must not be in $ENV_FILE: every runtime container reads that file. Move it to $MIGRATION_ENV_FILE (mode 600)"
  # Task63: the offline fake model and the E2E harness are never part of a deployment.
  local e2e_var
  for e2e_var in E2E_FAKE_LLM E2E_REAL_GRAPHS E2E_PROCESS E2E_HOSTED_TEST; do
    [ -z "$(env_value "$e2e_var")" ] || die "$e2e_var must not be set on a deploy host: it belongs to scripts/run_e2e_server.py only"
  done
  if [ -n "$(migration_env_value MIGRATION_DATABASE_URL)" ]; then
    [ "$(stat -c %a "$MIGRATION_ENV_FILE")" = 600 ]       || die "$MIGRATION_ENV_FILE must be mode 600 (it holds the database owner's credential)"
  else
    missing+=("MIGRATION_DATABASE_URL (in $MIGRATION_ENV_FILE)")
  fi
  # M1 ingress: the backend sees the ingress (172.31.250.2) as its TCP peer, so it must trust
  # exactly that address next to the Cloudflare ranges, or every user shares one rate-limit key.
  case ",$(env_value TRUSTED_PROXY_CIDRS | tr -d ' ')," in
    *,172.31.250.2/32,*|*,172.31.250.2,*) ;;
    *) die "TRUSTED_PROXY_CIDRS in $ENV_FILE must include 172.31.250.2/32 (the ingress) next to the Cloudflare ranges" ;;
  esac
  if [ "${#missing[@]}" -gt 0 ]; then
    log "missing/empty required variables in $ENV_FILE:"
    printf '  - %s\n' "${missing[@]}" >&2
    die "fix $ENV_FILE before deploying"
  fi
  log "environment validated (${#REQUIRED_ENV_VARS[@]} required vars present)"
}

# Create every bind-mounted directory/file before `compose up` runs, so
# Docker never has to invent a mount target itself. In particular: a
# single-file bind mount whose host source is missing gets auto-created by
# Docker as a DIRECTORY, not a file — this detects and self-heals that
# specific failure mode instead of letting it happen silently.
ensure_data_layout() {
  local d f
  for d in "${REQUIRED_DATA_DIRS[@]}"; do
    mkdir -p "$d"
  done
  # Pre-stop marker directory: runtime state, never backed up or restored.
  mkdir -p "$DATA_DIR/prestop"
  for f in "${REQUIRED_DATA_FILES[@]}"; do
    if [ -d "$f" ]; then
      if [ -z "$(ls -A "$f" 2>/dev/null)" ]; then
        log "found an empty directory where a file-mount belongs (Docker likely auto-created it on a prior run) — replacing: $f"
        rmdir "$f"
      else
        die "expected a file at $f but found a non-empty directory — investigate before deploying, refusing to guess"
      fi
    fi
    if [ ! -f "$f" ]; then
      log "creating empty file: $f"
      touch "$f"
    fi
  done
}

# One host lock shared by deploy.sh, rollback.sh and the streamed
# deploy_remote.sh. The wrapper takes it BEFORE it touches the checkout and
# hands the open descriptor down as fd 9 with MEMVID_LOCK_INHERITED=1; that is
# honoured only when fd 9 really is $1, and flock still has to succeed on it.
acquire_deploy_lock() {
  local lock="$1"
  mkdir -p "$(dirname "$lock")"
  if [ "${MEMVID_LOCK_INHERITED:-}" = "1" ]; then
    [ "$(readlink -f "/proc/$$/fd/9" 2>/dev/null)" = "$(readlink -f "$lock")" ] \
      || die "MEMVID_LOCK_INHERITED=1 but fd 9 is not $lock; refusing"
  else
    exec 9>"$lock"
  fi
  flock -n 9 || die "another deploy or rollback holds $lock; refusing to run concurrently"
}

# The Docker build context (BE/) and compose file must be exactly the checked-
# out commit: no modified, untracked OR git-ignored files (an ignored *.so or
# stale module would otherwise be copied into the image by `COPY . .`).
refuse_unclean_build_inputs() {
  local out
  out="$(git -C "$REPO_ROOT" status --porcelain --untracked-files=all --ignored -- BE docker-compose.prod.yml)" \
    || die "cannot inspect build inputs in $REPO_ROOT"
  if [ -n "$out" ]; then
    printf '%s\n' "$out" >&2
    die "build inputs under BE/ or docker-compose.prod.yml are not exactly the checked-out commit (modified, untracked or ignored files listed above); remove them and retry"
  fi
}

# Break-glass is an audited human decision: it needs a reason, and the attempt
# is written to the ledger BEFORE anything changes, then its result after.
# Only `deploy`, `rollback` and `break-glass` (a successful one) make a SHA
# eligible for rollback; `break-glass-attempt`/`break-glass-failed` never do.
require_break_glass_reason() {
  [ -n "${MEMVID_BREAK_GLASS_REASON:-}" ] \
    || die "MEMVID_BREAK_GLASS=1 also requires MEMVID_BREAK_GLASS_REASON=\"<why>\" for the audit record"
}
ledger_record() { # ledger_record <ledger-file> <sha> <action>
  local reason
  reason="$(printf '%s' "${MEMVID_BREAK_GLASS_REASON:-}" | tr -c 'A-Za-z0-9._:/-' '_' | cut -c1-200)"
  mkdir -p "$(dirname "$1")"
  printf '%s %s %s user=%s reason=%s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$2" "$3" "$(whoami)" "${reason:--}" >>"$1"
}

# ---- M1 ingress controller (L-M1-5a, 365-PD-001/002/003) -------------------------------------
# deploy.sh, restart.sh and rollback.sh are the only writers of the marker directory (the backend
# mounts it read-only) and they hold the deploy lock while they do. Startup never clears the
# marker, so a replacement started while it is present stays out of rotation until
# reopen_traffic removes it after every receipt below has been seen.
#
# States: OPEN (no marker, ingress forwarding), HOLD (marker present, ingress seen answering its
# own 503), INCIDENT (a HOLD could not be confirmed; $INCIDENT_FILE says why). Every uncertain
# observation is a HOLD or an INCIDENT, never an activation.
PRESTOP_MARKER="$DATA_DIR/prestop/pre_stop"
INCIDENT_FILE="$DATA_DIR/prestop/incident"
# A restore's own record, OUTSIDE the data directory it swaps (Dot Business 8001225770): written
# before the swap and kept until the owner has reconciled, so it survives a data directory that
# went missing between two failed renames.
RESTORE_STATE_FILE="${MEMVID_RESTORE_STATE:-$(dirname "$DATA_DIR")/restore-awaiting-owner}"
# Durable controller records that outlive a run (365-PD-001/002): a role that did not stop by its
# own graceful exit, the container ids the owner has reconciled since, and a reopen whose records
# were not all written.
UNCLEAN_FILE="$DATA_DIR/prestop/unclean_stop"
RECONCILED_FILE="$DATA_DIR/prestop/reconciled_stops"
PENDING_FILE="$DATA_DIR/prestop/records_pending"
# Written before the controller stops the roles, removed once their stop is verified: a stop
# that failed or was interrupted is verified on the next run instead of forgotten.
STOP_INTENT_FILE="$DATA_DIR/prestop/stop_intent"
CUTOVER_FILE="${MEMVID_CUTOVER_FILE:-$DATA_DIR/prestop/ingress_owns_8080}"
# Written by the controller when it starts a first cutover (before the legacy backend stops) and
# removed once the handover is recorded: a first cutover that failed after its stop is recognised
# as the controller's own interrupted run (topology "interrupted") and resumed by deploy.sh.
FIRST_CUTOVER_INTENT_FILE="$DATA_DIR/prestop/first_cutover_started"
RECEIPTS_FILE="${MEMVID_DEPLOY_RECEIPTS:-/opt/memvid/deploy-receipts.log}"
INGRESS_URL="${MEMVID_INGRESS_URL:-http://127.0.0.1:8080}"
INGRESS_CONTAINER=memvid_ingress
BACKEND_CONTAINER=memvid_backend
WORKER_CONTAINER=memvid_mindmap_worker
CONTROLLED=0      # 1 from the marker until every record of the run is written: failures HOLD
FIRST_CUTOVER=0   # 1 when this run moves 8080 from the legacy backend to the ingress

# What answers on 8080: forwarded (200 with the ingress's X-Upstream), closed (the ingress's own
# 503: Retry-After 5, its JSON error, no X-Upstream), legacy (200 without X-Upstream: the old
# backend publishing 8080 itself), unreachable (no HTTP answer), other (anything else).
ingress_probe() {
  local out code
  out="$(curl -s -D - --max-time 3 "$INGRESS_URL/health" 2>/dev/null || true)"
  out="$(printf '%s' "$out" | tr -d '\r')"
  code="$(printf '%s\n' "$out" | awk 'NR==1{print $2}')"
  if [ -z "$code" ]; then printf 'unreachable\n'; return 0; fi
  if [ "$code" = 200 ] && printf '%s\n' "$out" | grep -qi '^x-upstream: *backend$'; then
    printf 'forwarded\n'
  elif [ "$code" = 503 ] && ! printf '%s\n' "$out" | grep -qi '^x-upstream:' \
      && printf '%s\n' "$out" | grep -qi '^retry-after: *5$' \
      && printf '%s\n' "$out" | grep -q '"error":"ingress_unavailable"'; then
    printf 'closed\n'
  elif [ "$code" = 200 ] && ! printf '%s\n' "$out" | grep -qi '^x-upstream:'; then
    printf 'legacy\n'
  else
    printf 'other\n'
  fi
}

# A container's state: running, stopped, absent or unknown. A failed query is never "absent".
cstate() {
  local out
  if out="$(docker inspect --format '{{.State.Status}}' "$1" 2>/dev/null)"; then
    # Only two states are complete observations: running, and exited (stopped for good).
    # paused, restarting, created, removing and dead are not, and nothing acts on them.
    case "$out" in
      running) printf 'running\n' ;;
      exited) printf 'stopped\n' ;;
      *) printf 'unknown\n' ;;
    esac
    return
  fi
  if out="$(docker ps -a -q --filter "name=^/$1\$" 2>/dev/null)"; then
    [ -z "$out" ] && printf 'absent\n' || printf 'unknown\n'
    return
  fi
  printf 'unknown\n'
}
running() { [ "$(cstate "$1")" = running ]; }
# Whether a container publishes 8080 on the host: yes, no or unknown.
publishes_8080() {
  local out
  out="$(docker inspect --format '{{json .HostConfig.PortBindings}}' "$1" 2>/dev/null)" \
    || { printf 'unknown\n'; return; }
  case "$out" in *'"8080/tcp"'*) printf 'yes\n' ;; *) printf 'no\n' ;; esac
}

# Who owns 8080, from a complete observation of the containers (not from what answers):
#   ingress       the ingress runs and publishes 8080
#   ingress-down  8080 was handed to the ingress before (handover file), the ingress is not running
#   legacy        no ingress container, no handover, the backend runs and publishes 8080
#   down          no ingress container, no handover, no backend or worker running
#   interrupted   a first cutover this controller started (intent record) stopped after the legacy
#                 backend's stop and before the handover was recorded: marker present, no handover,
#                 every container observed, nothing but a running ingress publishes 8080, and no
#                 backend publishes 8080 at all. Only deploy.sh acts on it (it resumes the cutover).
#   unknown       anything else: Docker or a container query does not answer, an ingress container
#                 exists without the handover file and without the controller's intent, ports unclear.
# The handover record is a regular file holding exactly the UTC time the controller wrote: one
# 20-character line and its newline, 21 bytes. Any other entry at that path is not a handover
# (and still blocks a first cutover).
handover_recorded() {
  [ -f "$CUTOVER_FILE" ] && [ ! -L "$CUTOVER_FILE" ] && [ "$(wc -c <"$CUTOVER_FILE")" -eq 21 ] \
    && grep -qxE '[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z' "$CUTOVER_FILE"
}

first_cutover_intent_recorded() {
  [ -f "$FIRST_CUTOVER_INTENT_FILE" ] && [ ! -L "$FIRST_CUTOVER_INTENT_FILE" ] \
    && [ "$(wc -l <"$FIRST_CUTOVER_INTENT_FILE")" -eq 1 ] \
    && grep -qxE '[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z (legacy|down)' "$FIRST_CUTOVER_INTENT_FILE"
}

# The controller's own interrupted first cutover (see "interrupted" above), from container states
# already observed as complete (none unknown).
interrupted_first_cutover() { # interrupted_first_cutover <ingress-state> <backend-state>
  first_cutover_intent_recorded && [ -e "$PRESTOP_MARKER" ] && [ ! -e "$CUTOVER_FILE" ] || return 1
  if [ "$2" != absent ]; then [ "$(publishes_8080 "$BACKEND_CONTAINER")" = no ] || return 1; fi
  if [ "$1" = running ]; then [ "$(publishes_8080 "$INGRESS_CONTAINER")" = yes ] || return 1; fi
  return 0
}

ingress_topology() {
  local i b w
  docker info >/dev/null 2>&1 || { printf 'unknown\n'; return; }
  i="$(cstate "$INGRESS_CONTAINER")"; b="$(cstate "$BACKEND_CONTAINER")"; w="$(cstate "$WORKER_CONTAINER")"
  case "$i$b$w" in *unknown*) printf 'unknown\n'; return ;; esac
  # Checked first: an ingress or a replacement backend left by the controller's own first cutover
  # is resumable. (A cutover stopped before the replacement started still has the legacy backend's
  # 8080 binding on its stopped container, so it reads "down" and reruns as before.)
  interrupted_first_cutover "$i" "$b" && { printf 'interrupted\n'; return; }
  case "$i" in
    # A running ingress without the handover record is an interrupted first cutover: not a state
    # the regular path may act on (RELEASE_DAY_CHECKLIST.md, Interrupted first cutover).
    running) [ "$(publishes_8080 "$INGRESS_CONTAINER")" = yes ] && handover_recorded && printf 'ingress\n' || printf 'unknown\n'; return ;;
    stopped) handover_recorded && printf 'ingress-down\n' || printf 'unknown\n'; return ;;
  esac
  handover_recorded && { printf 'ingress-down\n'; return; }
  if [ "$b" = running ]; then
    [ "$(publishes_8080 "$BACKEND_CONTAINER")" = yes ] && printf 'legacy\n' || printf 'unknown\n'
    return
  fi
  [ "$w" = running ] && { printf 'unknown\n'; return; }
  printf 'down\n'
}

cid() { docker inspect --format '{{.Id}}' "$1" 2>/dev/null; }
# One stop of one container: its id and when it finished. The owner's reconciliation names this,
# so it never excuses a later stop of the same container. Usage: stop_event <name-or-id>
stop_event() { docker inspect --format '{{.Id}}@{{.State.FinishedAt}}' "$1" 2>/dev/null; }
reconciled() { [ -n "$1" ] && [ -f "$RECONCILED_FILE" ] && grep -qxF "$1" "$RECONCILED_FILE"; }

# A role that did not end by its own graceful exit is remembered until the owner reconciles it,
# so a later run cannot pass it just because it is already stopped (365-PD-001).
record_unclean() { # record_unclean <role> <container-id> <what was seen>
  printf '%s %s %s %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$1" "${2:-unknown-id}" "$3" >>"$UNCLEAN_FILE" \
    || record_incident "unclean stop of $1 ($3) could not be recorded in $UNCLEAN_FILE"
  log "UNCLEAN STOP recorded in $UNCLEAN_FILE: $1 ${2:-unknown-id} $3"
}

# Before the stop: a role that is already stopped must have ended with code 0, or be a container
# the owner has reconciled (its id in $RECONCILED_FILE). Fills WAS_RUNNING/WAS_ID with the roles
# this run will stop. A role absent outside topology `down` is recorded too, unless the owner
# reconciled it (`absent:<role>` in $RECONCILED_FILE, used once). Usage: roles_before_stop <topology>
roles_before_stop() {
  local c st code id topo="$1"
  WAS_RUNNING=(); WAS_ID=()
  for c in "$BACKEND_CONTAINER" "$WORKER_CONTAINER"; do
    st="$(cstate "$c")"
    case "$st" in
      running)
        id="$(cid "$c")" || die "cannot read the identity of $c before the stop; nothing stopped or migrated"
        WAS_RUNNING+=("$c"); WAS_ID+=("$id") ;;
      stopped)
        code="$(docker inspect --format '{{.State.ExitCode}}' "$c" 2>/dev/null || printf 'unknown')"
        id="$(stop_event "$c" || true)"
        if [ "$code" != 0 ] && ! reconciled "$id"; then
          record_unclean "$c" "$id" "already stopped before this run with exit code $code"
          die "$c is stopped with exit code $code and was never reconciled; nothing stopped or migrated"
        fi ;;
      absent)
        if [ "$topo" = down ] || [ "$topo" = interrupted ]; then
          log "$c absent before the stop (no roles on this host yet)"
        elif [ -f "$RECONCILED_FILE" ] && grep -qxF "absent:$c" "$RECONCILED_FILE"; then
          grep -vxF "absent:$c" "$RECONCILED_FILE" >"$RECONCILED_FILE.tmp" || true
          mv "$RECONCILED_FILE.tmp" "$RECONCILED_FILE" || die "could not update $RECONCILED_FILE; nothing stopped or migrated"
          log "$c absent before the stop, reconciled by the owner"
        else
          record_unclean "$c" "absent:$c" "absent before this run"
          die "$c is absent and was never reconciled; nothing stopped or migrated"
        fi ;;
      *) die "state of $c unknown before the stop; nothing stopped or migrated" ;;
    esac
  done
}

# After `compose stop`: each role this run stopped must be the same container, exited, with
# code 0. Anything else (still running, killed with 137, gone, replaced, not a terminal state) is
# recorded as an unclean stop. Uses WAS_RUNNING/WAS_ID from roles_before_stop.
roles_stopped_cleanly() {
  local k c st code id ok=0
  for k in "${!WAS_RUNNING[@]}"; do
    c="${WAS_RUNNING[$k]}"
    st="$(cstate "$c")"; id="$(cid "$c" || true)"
    if [ "$st" != stopped ]; then
      record_unclean "$c" "${WAS_ID[$k]}" "$st after the stop"; ok=1; continue
    fi
    if [ "$id" != "${WAS_ID[$k]}" ]; then
      record_unclean "$c" "${WAS_ID[$k]}" "replaced during the stop by ${id:-unknown}"; ok=1; continue
    fi
    code="$(docker inspect --format '{{.State.ExitCode}}' "$c" 2>/dev/null || printf 'unknown')"
    [ "$code" = 0 ] || { record_unclean "$c" "$(stop_event "$c" || printf '%s' "$id")" "stopped with exit code $code, not a graceful drain"; ok=1; }
  done
  return "$ok"
}

wait_probe() { # wait_probe <state> <seconds>: 0 once the probe reads <state>
  local want="$1" end last=""
  end=$(( $(date +%s) + $2 ))
  while [ "$(date +%s)" -le "$end" ]; do
    last="$(ingress_probe)"
    [ "$last" = "$want" ] && return 0
    sleep 0.25
  done
  PROBE_LAST="$last"
  return 1
}

record_incident() {
  printf '%s %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$*" >>"$INCIDENT_FILE"
  log "INCIDENT recorded in $INCIDENT_FILE: $*"
}

refuse_on_incident() {
  if [ -e "$RESTORE_STATE_FILE" ]; then
    cat "$RESTORE_STATE_FILE" >&2
    die "a restore awaits the owner's reconciliation, recorded in $RESTORE_STATE_FILE; nothing changed. The owner reads its report, settles every document it lists (docs/release/m1/RELEASE_DAY_CHECKLIST.md, Restore) and removes that file before any deploy, restart, rollback or restore"
  fi
  if [ -e "$INCIDENT_FILE" ]; then
    cat "$INCIDENT_FILE" >&2
    die "an ingress incident is recorded in $INCIDENT_FILE; nothing changed. The owner checks the host (docs/release/m1/RELEASE_DAY_CHECKLIST.md, Incident) and removes that file before any deploy, restart or rollback"
  fi
  if [ -e "$UNCLEAN_FILE" ]; then
    cat "$UNCLEAN_FILE" >&2
    die "an unclean stop is recorded in $UNCLEAN_FILE; nothing changed. The owner reconciles the Guided jobs of that container (docs/release/m1/RELEASE_DAY_CHECKLIST.md, Unclean stop) before any deploy, restart or rollback"
  fi
  if [ -e "$PENDING_FILE" ]; then
    cat "$PENDING_FILE" >&2
    die "a reopen whose records were not all written is recorded in $PENDING_FILE; nothing changed. The owner compares the receipts and ledger with the running roles (docs/release/m1/RELEASE_DAY_CHECKLIST.md, Records pending) before any deploy, restart or rollback"
  fi
}

# Re-establish a confirmed HOLD after a failure. Called by the EXIT traps once CONTROLLED=1.
hold_after_failure() {
  [ "$CONTROLLED" = 1 ] || return 0
  touch "$PRESTOP_MARKER" 2>/dev/null || { record_incident "failure after controlled change; marker could not be written"; return 0; }
  if running "$INGRESS_CONTAINER"; then
    if wait_probe closed "${MEMVID_WITHDRAW_TIMEOUT_SEC:-10}"; then
      log "HOLD confirmed after the failure: marker present, ingress answering its own 503"
    else
      record_incident "failure after controlled change; HOLD not confirmed (last probe: ${PROBE_LAST:-none})"
    fi
  elif [ "$FIRST_CUTOVER" = 1 ] && [ "$(ingress_topology)" = interrupted ] \
      && wait_probe unreachable "${MEMVID_PORT_RELEASE_TIMEOUT_SEC:-30}"; then
    log "first cutover stopped: no ingress running, nothing publishes or answers on 8080, marker and intent present. Deploy again (same or fixed commit) to resume it"
  elif [ "$FIRST_CUTOVER" = 1 ] && [ "$(cstate "$INGRESS_CONTAINER")" = absent ] \
      && ! running "$BACKEND_CONTAINER" && ! running "$WORKER_CONTAINER" \
      && [ "$(cstate "$BACKEND_CONTAINER")" != unknown ] && [ "$(cstate "$WORKER_CONTAINER")" != unknown ]; then
    log "first cutover stopped: old roles seen stopped, no ingress container; marker present. Rerun the authorized first cutover or deploy a fix"
  else
    record_incident "failure after controlled change; ingress not running"
  fi
}

first_cutover_authorized() {
  [ "$(env_value MEMVID_INGRESS_FIRST_CUTOVER)" = 1 ] && [ ! -e "$CUTOVER_FILE" ]
}

# A stop recorded by an earlier run that never verified it (the run failed or was killed during
# the stop): each container it names, by id, must now be exited with code 0; otherwise it is
# recorded as an unclean stop and nothing goes on, unless the owner reconciled that container.
verify_stop_intent() {
  [ -e "$STOP_INTENT_FILE" ] || return 0
  docker info >/dev/null 2>&1 || die "an unverified stop is recorded in $STOP_INTENT_FILE and Docker does not answer; nothing changed"
  local role id ev seen bad=0
  while read -r role id; do
    [ -n "${role:-}" ] || continue
    ev="$(stop_event "$id" || printf '%s@gone' "$id")"
    if reconciled "$ev"; then
      log "$role $ev from an unverified stop: reconciled by the owner"; continue
    fi
    seen="$(docker inspect --format '{{.State.Status}} {{.State.ExitCode}}' "$id" 2>/dev/null || printf 'gone')"
    [ "$seen" = "exited 0" ] || { record_unclean "$role" "$ev" "found $seen after an unverified stop"; bad=1; }
  done <"$STOP_INTENT_FILE"
  [ "$bad" = 0 ] || die "an earlier stop did not end cleanly (recorded in $UNCLEAN_FILE); nothing changed"
  rm -f "$STOP_INTENT_FILE"
  log "an earlier unverified stop checked: every role it stopped exited 0"
}

# Before any database or container change: take traffic off and stop the old roles, so no old
# runtime ever runs against a migrated schema. Refuses (nothing changed) on every state it does
# not recognise.
withdraw_before_mutation() { # withdraw_before_mutation [deploy]
  local topo probe stop_rc=0 action="${1:-}"
  refuse_on_incident
  verify_stop_intent
  topo="$(ingress_topology)"
  case "$topo" in
    ingress)
      roles_before_stop "$topo"
      CONTROLLED=1
      touch "$PRESTOP_MARKER"
      wait_probe closed "${MEMVID_WITHDRAW_TIMEOUT_SEC:-10}" \
        || die "withdrawal not observed at the ingress (last probe: ${PROBE_LAST:-none}); marker kept, nothing stopped or migrated"
      log "ingress closed: new requests get its 503, nothing forwarded"
      ;;
    legacy|down)
      first_cutover_authorized \
        || die "8080 is not owned by the ingress (topology: $topo) and the first cutover is not authorized (MEMVID_INGRESS_FIRST_CUTOVER=1 in $ENV_FILE, once); nothing changed"
      probe="$(ingress_probe)"
      if [ "$topo" = legacy ] && [ "$probe" != legacy ]; then
        die "legacy topology but 8080 answers '$probe', not the plain backend 200; nothing changed"
      fi
      if [ "$topo" = down ] && [ "$probe" != unreachable ]; then
        die "no ingress and no backend running but 8080 answers '$probe'; nothing changed"
      fi
      roles_before_stop "$topo"
      CONTROLLED=1
      FIRST_CUTOVER=1
      touch "$PRESTOP_MARKER"
      printf '%s %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$topo" >"$FIRST_CUTOVER_INTENT_FILE" \
        || die "could not record the first cutover in $FIRST_CUTOVER_INTENT_FILE; nothing stopped or migrated"
      log "authorized first cutover from topology '$topo': the legacy backend stops now (outage until the gate reopens)"
      ;;
    interrupted)
      [ "$action" = deploy ] \
        || die "an interrupted first cutover is resumed only by deploy.sh; nothing changed"
      first_cutover_authorized \
        || die "an interrupted first cutover is resumed only while it is still authorized (MEMVID_INGRESS_FIRST_CUTOVER=1 in $ENV_FILE); nothing changed"
      roles_before_stop "$topo"
      CONTROLLED=1
      FIRST_CUTOVER=1
      touch "$PRESTOP_MARKER"
      if running "$INGRESS_CONTAINER"; then
        wait_probe closed "${MEMVID_WITHDRAW_TIMEOUT_SEC:-10}" \
          || die "interrupted first cutover: the ingress runs but does not answer its own 503 (last probe: ${PROBE_LAST:-none}); nothing stopped or migrated"
      else
        wait_probe unreachable "${MEMVID_PORT_RELEASE_TIMEOUT_SEC:-30}" \
          || die "interrupted first cutover: no ingress runs but 8080 answers (last probe: ${PROBE_LAST:-none}); nothing stopped or migrated"
      fi
      log "resuming the interrupted first cutover recorded in $FIRST_CUTOVER_INTENT_FILE ($(cat "$FIRST_CUTOVER_INTENT_FILE")): HOLD confirmed, the replacement roles stop and the cutover runs again"
      ;;
    *)
      die "ingress topology '$topo' is not one this controller may change (established ingress not running, or a backend without 8080); nothing changed"
      ;;
  esac
  log "stopping the old roles before any migration (graceful, stop_grace_period): ${WAS_RUNNING[*]:-none running}"
  local k
  : >"$STOP_INTENT_FILE" || die "could not record the stop in $STOP_INTENT_FILE; nothing stopped or migrated"
  for k in "${!WAS_RUNNING[@]}"; do
    printf '%s %s\n' "${WAS_RUNNING[$k]}" "${WAS_ID[$k]}" >>"$STOP_INTENT_FILE" \
      || die "could not record the stop in $STOP_INTENT_FILE; nothing stopped or migrated"
  done
  compose stop backend mindmap-worker || stop_rc=$?
  # Verified whatever compose returned; the intent goes only once every stopped role is accounted for.
  roles_stopped_cleanly || die "old roles not seen stopped by a graceful exit (recorded in $UNCLEAN_FILE); nothing migrated"
  rm -f "$STOP_INTENT_FILE"
  [ "$stop_rc" = 0 ] || die "compose stop returned $stop_rc although every role it stopped exited 0; HOLD kept, nothing migrated"
  if [ "$topo" = interrupted ] && running "$INGRESS_CONTAINER"; then
    # The ingress of the interrupted run is started again only after the replacement backend,
    # with nothing else on 8080 (activate_replacement); until then nothing answers.
    compose stop ingress || die "could not stop the ingress of the interrupted first cutover; HOLD kept, nothing migrated"
    [ "$(cstate "$INGRESS_CONTAINER")" = stopped ] \
      || die "the ingress of the interrupted first cutover is not seen stopped; nothing migrated"
  fi
  if [ "$FIRST_CUTOVER" = 1 ]; then
    wait_probe unreachable "${MEMVID_PORT_RELEASE_TIMEOUT_SEC:-30}" || die "8080 still answers after the legacy backend stopped (last: ${PROBE_LAST:-none})"
  fi
}

# Start the replacement roles. On the first cutover the backend is recreated without its 8080
# publication first, and the ingress is started only once nothing publishes 8080.
activate_replacement() {
  if [ "$FIRST_CUTOVER" = 1 ]; then
    local owners
    compose up -d --no-deps backend mindmap-worker
    [ "$(publishes_8080 "$BACKEND_CONTAINER")" = no ] \
      || die "the replacement backend publishes 8080 (or its ports are unknown); ingress not started"
    owners="$(docker ps -q --filter publish=8080 2>/dev/null)" || die "cannot list who publishes 8080; ingress not started"
    [ -z "$owners" ] || die "something still publishes 8080; ingress not started"
    compose up -d --no-deps ingress
  fi
  compose up -d
}

# Receipts before reopening: both roles are running the selected image, the worker has
# heartbeated since it started and within the last 15 s (a stopped worker's last heartbeat does
# not count), the web reads /ready 503 with pre_stop as its only reason and /health 200 on this
# commit. Then the marker goes and the ingress must be seen forwarding, or the HOLD returns.
reopen_traffic() {
  local timeout="${MEMVID_REOPEN_TIMEOUT_SEC:-300}" end want_img b_img w_img w_start w_id probe
  want_img="$(docker image inspect "$BACKEND_IMAGE" --format '{{.Id}}' 2>/dev/null || true)"
  [ -n "$want_img" ] || die "selected image $BACKEND_IMAGE not present; HOLD kept"
  end=$(( $(date +%s) + timeout ))
  while :; do
    b_img="$(docker inspect --format '{{.Image}}' "$BACKEND_CONTAINER" 2>/dev/null || true)"
    w_img="$(docker inspect --format '{{.Image}}' "$WORKER_CONTAINER" 2>/dev/null || true)"
    w_start="$(docker inspect --format '{{.State.StartedAt}}' "$WORKER_CONTAINER" 2>/dev/null || true)"
    w_start="${w_start%Z}"
    w_id="$(docker inspect --format '{{.Id}}' "$WORKER_CONTAINER" 2>/dev/null || true)"; w_id="${w_id:0:12}"
    probe="$(compose exec -T backend python -I -c '
import json, sys, urllib.request, urllib.error
from datetime import datetime, timedelta
def get(p):
    try:
        r = urllib.request.urlopen("http://127.0.0.1:8080" + p, timeout=3); return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")
    except Exception:
        return None, {}
hb = "0"
try:
    sys.path.insert(0, "/app")  # -I drops the working directory; the app lives in /app
    from sqlalchemy import text
    from app.domains.jobs import guided_store
    whole, _, frac = sys.argv[1].partition(".")
    # Microsecond precision, rounded up, so no heartbeat from before the start can count.
    started = datetime.fromisoformat(whole + "+00:00") + timedelta(microseconds=int((frac + "000000")[:6]) + 1)
    with guided_store._get_engine().connect() as c:
        fresh = c.execute(text("SELECT max(heartbeat_at) > GREATEST(:s, NOW() - make_interval(secs => 15)) "
                               "FROM guided_mindmap_worker_heartbeats WHERE worker_id LIKE :w"),
                          {"s": started, "w": "mindmap-worker:" + sys.argv[2] + ":%"}).scalar()
    if len(sys.argv[2]) != 12:
        fresh = False
    hb = "1" if fresh else "0"
except Exception as exc:
    hb = "error:" + type(exc).__name__
rc, rb = get("/ready"); hc, hb_ = get("/health")
print(rc, rb.get("reason") or "-", hc, hb_.get("revision") or "-", "heartbeat=" + hb)' "$w_start" "$w_id" 2>/dev/null || true)"
    if running "$BACKEND_CONTAINER" && running "$WORKER_CONTAINER" \
        && [ "$b_img" = "$want_img" ] && [ "$w_img" = "$want_img" ] \
        && [ "$probe" = "503 pre_stop 200 $APP_BUILD_SHA heartbeat=1" ]; then
      break
    fi
    [ "$(date +%s)" -ge "$end" ] \
      && die "reopen receipts not met within ${timeout}s (web image ${b_img:-none}, worker image ${w_img:-none}, want $want_img; probe: ${probe:-no answer}); HOLD kept"
    sleep 2
  done
  log "reopen receipts met: web and worker running $want_img, fresh worker heartbeat, web on $APP_BUILD_SHA held only by the marker"
  # Durable until every record is written (controller_done), so an interrupted run that leaves
  # traffic open with records missing is refused later instead of trusted (365-PD-002).
  printf '%s %s %s ref=%s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$APP_BUILD_SHA" "$want_img" "${MEMVID_BACKEND_IMAGE:-local-build}" >"$PENDING_FILE" \
    || die "could not record the pending reopen in $PENDING_FILE; HOLD kept"
  rm -f "$PRESTOP_MARKER"
  if wait_probe forwarded "${MEMVID_FORWARD_TIMEOUT_SEC:-10}"; then
    log "ingress forwarding to the replacement again"
    # Still armed (CONTROLLED=1): a failure to write any record from here re-closes to a HOLD.
    if [ "$FIRST_CUTOVER" = 1 ]; then
      date -u '+%Y-%m-%dT%H:%M:%SZ' >"$CUTOVER_FILE" || die "could not record the handover in $CUTOVER_FILE; returning to HOLD"
      log "8080 now belongs to the ingress (recorded in $CUTOVER_FILE)"
      # With the handover recorded the intent no longer decides anything; a leftover is harmless.
      rm -f "$FIRST_CUTOVER_INTENT_FILE" || true
    fi
    return 0
  fi
  die "marker removed but the ingress is not forwarding (last: ${PROBE_LAST:-none}); returning to HOLD"
}

record_receipt() { # record_receipt <action>: what is running, for the owner and for rollback
  local img
  img="$(docker inspect --format '{{.Image}}' "$BACKEND_CONTAINER" 2>/dev/null)" || die "cannot read the running image; returning to HOLD"
  mkdir -p "$(dirname "$RECEIPTS_FILE")" 2>/dev/null || true
  printf '%s %s %s ref=%s image=%s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$APP_BUILD_SHA" "$1" \
    "${MEMVID_BACKEND_IMAGE:-local-build}" "$img" >>"$RECEIPTS_FILE" \
    || die "could not write the receipt to $RECEIPTS_FILE; returning to HOLD"
}

# Every record written: from here a failure no longer means traffic must be re-closed.
controller_done() {
  rm -f "$PENDING_FILE" 2>/dev/null; [ ! -e "$PENDING_FILE" ] || die "could not clear $PENDING_FILE; returning to HOLD"
  CONTROLLED=0
}

# What to start again is what the last receipt says is running, never just the checkout: a
# failed deploy can leave another commit checked out. The receipt, the backend container (running
# or stopped), the worker and the checkout must agree, and the local image must be the recorded
# one; sets APP_BUILD_SHA and BACKEND_IMAGE, or refuses with nothing changed. Used by restart.sh
# and restore.sh.
select_recorded_image() { # select_recorded_image <restart|restore>
  local r_sha r_img run_sha run_img w_img head_sha
  read -r _ r_sha _ _ r_img <<<"$(last_receipt)" || true
  r_img="${r_img#image=}"
  run_sha="$(docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$BACKEND_CONTAINER" 2>/dev/null | sed -n 's/^APP_BUILD_SHA=//p')"
  run_img="$(docker inspect --format '{{.Image}}' "$BACKEND_CONTAINER" 2>/dev/null || true)"
  w_img="$(docker inspect --format '{{.Image}}' "$WORKER_CONTAINER" 2>/dev/null || true)"
  head_sha="$(git -C "$REPO_ROOT" rev-parse HEAD)"
  [ -n "${r_sha:-}" ] && [ "$r_sha" = "$run_sha" ] && [ "$r_sha" = "$head_sha" ] && [ -n "$run_img" ] && [ "$r_img" = "$run_img" ] \
    || die "$1 refused: last receipt (${r_sha:-none} ${r_img:-none}), running backend (${run_sha:-none} ${run_img:-none}) and checkout ($head_sha) disagree; deploy instead; nothing changed"
  [ -z "$w_img" ] || [ "$w_img" = "$r_img" ] \
    || die "$1 refused: the worker container runs $w_img, not the recorded $r_img; deploy instead; nothing changed"
  APP_BUILD_SHA="$r_sha"
  export APP_BUILD_SHA
  BACKEND_IMAGE="memvid-backend:$APP_BUILD_SHA"
  export BACKEND_IMAGE
  [ "$(docker image inspect "$BACKEND_IMAGE" --format '{{.Id}}' 2>/dev/null || true)" = "$r_img" ] \
    || die "local image $BACKEND_IMAGE is not the recorded $r_img; nothing changed"
}

last_receipt() { # the last receipt line, or nothing
  [ -f "$RECEIPTS_FILE" ] && tail -n 1 "$RECEIPTS_FILE"
}

receipt_ref_for() { # the registry ref last recorded as deployed for <sha> (deploy or rollback), or nothing
  [ -f "$RECEIPTS_FILE" ] || return 0
  awk -v s="$1" '$2 == s && ($3 == "deploy" || $3 == "rollback") && $4 ~ /^ref=ghcr\.io\// { r = substr($4, 5) } END { if (r) print r }' "$RECEIPTS_FILE"
}

# Pull a registry image by digest, check its revision label is <sha>, and tag it for compose.
use_registry_image() { # use_registry_image <ref> <sha>
  [[ "$1" =~ ^ghcr\.io/[a-z0-9._-]+/[a-z0-9._-]+@sha256:[0-9a-f]{64}$ ]] \
    || die "backend image must be ghcr.io/<owner>/<name>@sha256:<64 hex>, got '$1'"
  docker pull "$1"
  local rev
  rev="$(docker image inspect "$1" --format '{{index .Config.Labels "org.opencontainers.image.revision"}}')"
  [ "$rev" = "$2" ] || die "image revision '$rev' is not the commit $2; nothing changed"
  docker tag "$1" "$BACKEND_IMAGE"
}
