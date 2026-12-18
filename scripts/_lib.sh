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
ledger_record() { # ledger_record <ledger-file> <sha> <action> [release-image]
  local reason image=""
  reason="$(printf '%s' "${MEMVID_BREAK_GLASS_REASON:-}" | tr -c 'A-Za-z0-9._:/-' '_' | cut -c1-200)"
  if [ -n "${4:-}" ]; then
    valid_release_image "$4" || die "refusing to ledger an invalid release image reference"
    image=" image=$4"
  fi
  mkdir -p "$(dirname "$1")"
  printf '%s %s %s user=%s reason=%s%s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$2" "$3" "$(whoami)" "${reason:--}" "$image" >>"$1"
}

# Release images (owner decision 2026-12-15, draft): CI builds the backend image ONCE per
# deployable main SHA, pushes it to this repository's GHCR package and hands the deploy
# its digest. The host then pulls those exact bytes instead of running `compose build`,
# and the ledger keeps the digest, so a rollback runs the image that actually ran. Only a
# digest reference to that one package is accepted: never a tag, never another registry.
RELEASE_IMAGE_REPO="ghcr.io/levuanh2/memvid-backend"
RELEASE_IMAGE_RE='^ghcr\.io/levuanh2/memvid-backend@sha256:[0-9a-f]{64}$'
valid_release_image() { [[ "${1:-}" =~ $RELEASE_IMAGE_RE ]]; }

# use_release_image <image-ref> <expected-commit>: pull the exact digest and prove it was
# built from the commit being activated (OCI revision label written by deploy.yml). On any
# failure there is no fallback to a server build: a digest deploy fails closed.
use_release_image() {
  local ref="$1" want="$2" rev
  valid_release_image "$ref" \
    || die "release image must be $RELEASE_IMAGE_REPO@sha256:<64 hex> (a digest, not a tag); got '$ref'"
  docker pull "$ref" >/dev/null \
    || die "could not pull $ref (is the host logged in to ghcr.io with read-only package access?); not falling back to a server build"
  rev="$(docker image inspect --format '{{ index .Config.Labels "org.opencontainers.image.revision" }}' "$ref")" \
    || die "could not inspect $ref"
  [ "$rev" = "$want" ] || die "release image $ref was built from '$rev', not $want; refusing"
  MEMVID_BACKEND_IMAGE="$ref"
  export MEMVID_BACKEND_IMAGE
}

# ledger_image <ledger-file> <sha>: the release image recorded with the newest successful
# deploy, rollback or break-glass line for <sha>, or nothing (a server-built deploy).
# Only use_release_image may choose the image compose runs: drop any value
# inherited from the caller, and refuse one set in the env file (compose would
# read it from --env-file and tag or run that name instead).
reset_release_image_env() {
  unset MEMVID_BACKEND_IMAGE
  [ -z "$(env_value MEMVID_BACKEND_IMAGE)" ] \
    || die "MEMVID_BACKEND_IMAGE must not be set in $ENV_FILE; deploy.sh and rollback.sh choose the image"
}
# PD-013: before a success ledger line on the release-image lane, observe what is
# actually running: both long-running roles must be running the pulled image
# (same image id), not merely have had it pulled and label-checked. Identity only;
# this is not a readiness or pre-traffic check.
RELEASE_ROLE_CONTAINERS="memvid_backend memvid_mindmap_worker"
verify_running_image() { # verify_running_image <release-image-ref>
  local ref="$1" want got c
  want="$(docker image inspect --format '{{.Id}}' "$ref" 2>/dev/null)" || want=""
  [[ "$want" =~ ^sha256:[0-9a-f]{64}$ ]] || die "could not read the image id of $ref; not recording success"
  for c in $RELEASE_ROLE_CONTAINERS; do
    got="$(docker inspect --format '{{.Image}} {{.State.Running}}' "$c" 2>/dev/null)" || got=""
    [ "$got" = "$want true" ] \
      || die "$c is not running $ref (expected '$want true', observed '${got:-no container}'); not recording success"
  done
  log "observed both roles running $ref ($want)"
}
# The newest successful ledger line as "<sha> <image-or-empty>" (empty output: none).
ledger_latest() {
  awk '$3 == "deploy" || $3 == "rollback" || $3 == "break-glass" {
    img = ""; for (i = 4; i <= NF; i++) if ($i ~ /^image=/) img = substr($i, 7); line = $2 " " img
  } END { print line }' "$1" 2>/dev/null
}
ledger_image() {
  awk -v sha="$2" '$2 == sha && ($3 == "deploy" || $3 == "rollback" || $3 == "break-glass") {
    img = ""; for (i = 4; i <= NF; i++) if ($i ~ /^image=/) img = substr($i, 7); last = img
  } END { print last }' "$1" 2>/dev/null
}
