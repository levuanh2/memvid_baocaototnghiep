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

# ---- M1 ingress: pre-stop marker and reopen gate (L-M1-5a) ----------------------------------
# This script (the deploy controller) is the only writer of the marker directory; the backend
# mounts it read-only. Startup never clears the marker, so a replacement started while it is
# present stays out of rotation until reopen_after_gate removes it.
PRESTOP_MARKER="$DATA_DIR/prestop/pre_stop"
INGRESS_URL="${MEMVID_INGRESS_URL:-http://127.0.0.1:8080}"

# forwarded: 200 from the backend through the ingress; closed: the ingress's own 503;
# none: nothing answers (no ingress yet, first rollout); other: anything else.
ingress_state() {
  local headers code
  headers="$(curl -s -o /dev/null -D - --max-time 3 "$INGRESS_URL/health" 2>/dev/null || true)"
  code="$(printf '%s' "$headers" | awk 'NR==1{print $2}')"
  if [ -z "$code" ]; then printf 'none\n'; return 0; fi
  if [ "$code" = 200 ] && printf '%s' "$headers" | grep -qi '^x-upstream: *backend'; then
    printf 'forwarded\n'
  elif [ "$code" = 503 ] && ! printf '%s' "$headers" | grep -qi '^x-upstream:'; then
    printf 'closed\n'
  else
    printf 'other\n'
  fi
}

# Set the marker and wait until the ingress is seen closed. Without that observation nothing
# is restarted: the marker stays, the running backend keeps serving nothing new, and the
# deploy fails for a human to look at.
ingress_running() {
  [ -n "$(compose ps --status running -q ingress 2>/dev/null || true)" ]
}

withdraw_before_restart() {
  local timeout="${MEMVID_WITHDRAW_TIMEOUT_SEC:-10}" end state
  touch "$PRESTOP_MARKER"
  # First rollout: no ingress container yet, the old backend still publishes 8080 itself and
  # ignores the marker, so there is nothing to withdraw from. Decided by the container, not by
  # what answers on 8080 (the old backend answers 200 there without X-Upstream).
  if ! ingress_running; then
    log "no ingress container running yet (first rollout): marker set, nothing to withdraw from"
    return 0
  fi
  end=$(( $(date +%s) + timeout ))
  while [ "$(date +%s)" -le "$end" ]; do
    state="$(ingress_state)"
    [ "$state" = closed ] && { log "ingress closed: new requests get its 503, nothing forwarded"; return 0; }
    sleep 0.25
  done
  die "withdrawal not observed at the ingress within ${timeout}s (last: $state); marker kept, backend NOT restarted"
}

# The replacement must read /ready 503 with pre_stop as its only reason and /health 200 on the
# deployed commit; only then is the marker removed and the ingress seen forwarding again.
reopen_after_gate() {
  local timeout="${MEMVID_REOPEN_TIMEOUT_SEC:-300}" end probe state
  end=$(( $(date +%s) + timeout ))
  while :; do
    probe="$(compose exec -T backend python -I -c '
import json, urllib.request, urllib.error
def get(p):
    try:
        r = urllib.request.urlopen("http://127.0.0.1:8080" + p, timeout=3); return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")
    except Exception:
        return None, {}
rc, rb = get("/ready"); hc, hb = get("/health")
print(rc, rb.get("reason") or "-", hc, hb.get("revision") or "-")' 2>/dev/null || true)"
    [ "$probe" = "503 pre_stop 200 $APP_BUILD_SHA" ] && break
    [ "$(date +%s)" -ge "$end" ] \
      && die "reopen criteria not met within ${timeout}s (last: ${probe:-no answer}); marker kept, traffic stays off"
    sleep 2
  done
  log "reopen criteria met: replacement on $APP_BUILD_SHA, held out only by the marker"
  rm -f "$PRESTOP_MARKER"
  end=$(( $(date +%s) + 10 ))
  while [ "$(date +%s)" -le "$end" ]; do
    state="$(ingress_state)"
    [ "$state" = forwarded ] && { log "ingress forwarding to the replacement again"; return 0; }
    sleep 0.25
  done
  die "marker removed but the ingress is not forwarding (last: $state)"
}
