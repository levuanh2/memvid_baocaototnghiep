#!/usr/bin/env bash
# Deploy the production backend from an exact, current-main commit whose
# successful main/push CI run is independently verified through GitHub's API.
# A human-only break-glass path is available for incidents and is ledgered.
#
# Usage: scripts/deploy.sh <full-main-sha>
# Env:   MEMVID_DEPLOY_SHA=<sha> is equivalent to the positional argument.
#        MEMVID_BREAK_GLASS=1 + MEMVID_BREAK_GLASS_REASON="<why>" allow an
#        unpinned deploy, or a pinned deploy whose CI evidence cannot be
#        verified. The attempt is ledgered before any change, the result after.
#        MEMVID_FORCE_RESET=1 discards tracked local edits before pinning; it
#        never permits modified, untracked or ignored BE/ build inputs.
set -euo pipefail

SUPERSEDED=0
normalize_reserved_status() {
  local rc=$?
  trap - EXIT
  # M1: once this run has withdrawn traffic or stopped a role, any failure re-establishes a
  # confirmed HOLD (or records an incident); it never leaves traffic open on an unproven state.
  if [ "$rc" -ne 0 ] && declare -F hold_after_failure >/dev/null; then
    hold_after_failure || true
  fi
  if [ "${BREAK_GLASS:-0}" = "1" ] && [ "$rc" -ne 0 ]; then
    ledger_record "$LEDGER_FILE" "${APP_BUILD_SHA:-${DEPLOY_SHA:-unpinned}}" break-glass-failed || true
  fi
  if [ "$rc" -eq 75 ] && [ "$SUPERSEDED" != "1" ]; then
    printf 'unexpected child exit 75 normalized to deployment failure 70\n' >&2
    exit 70
  fi
  exit "$rc"
}
trap normalize_reserved_status EXIT

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=_lib.sh
source "$SCRIPT_DIR/_lib.sh"

LOCK_FILE="${MEMVID_LOCK_FILE:-/opt/memvid/deploy.lock}"
LEDGER_FILE="${MEMVID_DEPLOY_LEDGER:-/opt/memvid/deployments.log}"
DEPLOY_SHA="${1:-${MEMVID_DEPLOY_SHA:-}}"
BREAK_GLASS=0

warn_break_glass() {
  require_break_glass_reason
  BREAK_GLASS=1
  ledger_record "$LEDGER_FILE" "${DEPLOY_SHA:-unpinned}" break-glass-attempt
  log "WARNING: BREAK GLASS DEPLOY authorized by $(whoami) at $(date -u '+%Y-%m-%dT%H:%M:%SZ'); CI-passed invariant is being bypassed"
}

superseded() {
  log "$*"
  SUPERSEDED=1
  exit 75
}

remote_repo_name() {
  local remote path owner repo
  remote="$(git -C "$REPO_ROOT" remote get-url origin 2>/dev/null)" || return 1
  case "$remote" in
    git@github.com:*) path="${remote#git@github.com:}" ;;
    ssh://git@github.com/*) path="${remote#ssh://git@github.com/}" ;;
    https://github.com/*) path="${remote#https://github.com/}" ;;
    http://github.com/*) path="${remote#http://github.com/}" ;;
    *) path="${remote//\\//}" ;;
  esac
  path="${path%.git}"
  repo="${path##*/}"
  path="${path%/*}"
  owner="${path##*/}"
  [[ "$owner" =~ ^[A-Za-z0-9_.-]+$ && "$repo" =~ ^[A-Za-z0-9_.-]+$ ]] || return 1
  printf '%s/%s\n' "$owner" "$repo"
}

verify_ci_success() {
  local repo api response count
  repo="$(remote_repo_name)" || return 1
  api="https://api.github.com/repos/${repo}/actions/workflows/ci.yml/runs?head_sha=${DEPLOY_SHA}&branch=main&event=push&status=success&per_page=1"
  response="$(curl -fsS --connect-timeout 10 --max-time 30 -H 'Accept: application/vnd.github+json' "$api")" \
    || { log "GitHub API request failed (network error, HTTP error or unauthenticated rate limit): $api"; return 1; }
  count="$(printf '%s' "$response" | python3 -c 'import json,sys; value=json.load(sys.stdin).get("total_count"); print(value if isinstance(value,int) else "")' 2>/dev/null)" || return 1
  [[ "$count" =~ ^[0-9]+$ ]] && [ "$count" -ge 1 ]
}

require_current_main() {
  local phase remote_main_sha
  phase="$1"
  git -C "$REPO_ROOT" fetch origin main
  remote_main_sha="$(git -C "$REPO_ROOT" rev-parse origin/main)"
  [ "$remote_main_sha" = "$DEPLOY_SHA" ] \
    || superseded "superseded ${phase}: verified=$DEPLOY_SHA origin/main=$remote_main_sha"
}

if [ -n "$DEPLOY_SHA" ] && [[ ! "$DEPLOY_SHA" =~ ^[0-9a-f]{40}$ ]]; then
  die "invalid deploy SHA '$DEPLOY_SHA' — expected exactly 40 lowercase hexadecimal characters"
fi
if [ -z "$DEPLOY_SHA" ] && [ "${MEMVID_BREAK_GLASS:-}" != "1" ]; then
  die "usage: scripts/deploy.sh <full-main-sha> (an unpinned deploy requires MEMVID_BREAK_GLASS=1)"
fi

acquire_deploy_lock "$LOCK_FILE"
require_compose_file
require_env_file

log "step 1/7: validating environment"
validate_env
refuse_on_incident
log "step 2/7: ensuring data directory layout"
ensure_data_layout

if [ -d "$REPO_ROOT/.git" ]; then
  CURRENT_REF="$(git -C "$REPO_ROOT" rev-parse --short HEAD 2>/dev/null || echo unknown)"
  if [ -n "$(git -C "$REPO_ROOT" status --porcelain)" ] && [ "${MEMVID_FORCE_RESET:-}" != "1" ]; then
    git -C "$REPO_ROOT" status --short >&2
    die "uncommitted changes in $REPO_ROOT — commit/stash them, or use MEMVID_FORCE_RESET=1 for tracked edits"
  fi
  if [ -n "$(git -C "$REPO_ROOT" status --porcelain)" ] && [ "${MEMVID_FORCE_RESET:-}" = "1" ]; then
    log "MEMVID_FORCE_RESET=1: discarding tracked local edits before pinning"
    git -C "$REPO_ROOT" reset --hard HEAD
  fi
  if [ -n "$DEPLOY_SHA" ]; then
    log "step 3/7: pinning code to $DEPLOY_SHA"
    require_current_main "before build"
    git -C "$REPO_ROOT" merge-base --is-ancestor "$DEPLOY_SHA" origin/main \
      || die "deploy SHA $DEPLOY_SHA is not an ancestor of origin/main"
    if ! verify_ci_success; then
      if [ "${MEMVID_BREAK_GLASS:-}" = "1" ]; then
        warn_break_glass
      else
        die "no successful main/push ci.yml run could be verified for $DEPLOY_SHA (or GitHub API was unreachable); use MEMVID_BREAK_GLASS=1 only for an audited emergency"
      fi
    fi
    git -C "$REPO_ROOT" checkout -B main "$DEPLOY_SHA"
    git -C "$REPO_ROOT" reset --hard "$DEPLOY_SHA"
    refuse_unclean_build_inputs
    APP_BUILD_SHA="$(git -C "$REPO_ROOT" rev-parse HEAD)"
    export APP_BUILD_SHA
    log "pinned to $APP_BUILD_SHA (was $CURRENT_REF)"
  else
    warn_break_glass
    log "step 3/7: syncing unpinned code to current origin/main"
    git -C "$REPO_ROOT" fetch origin main
    git -C "$REPO_ROOT" checkout -B main origin/main
    git -C "$REPO_ROOT" reset --hard origin/main
    refuse_unclean_build_inputs
    APP_BUILD_SHA="$(git -C "$REPO_ROOT" rev-parse HEAD)"
    export APP_BUILD_SHA
    log "unpinned break-glass deploy at $APP_BUILD_SHA (was $CURRENT_REF)"
  fi
else
  die "deployment requires a git clone at $REPO_ROOT"
fi

# One image for backend, worker and migrations (365-PD-003): the image built once in CI from this
# commit, pulled by digest (MEMVID_BACKEND_IMAGE, from .github/workflows/deploy.yml) and refused
# unless its revision label is this commit. Building here is break glass only.
BACKEND_IMAGE="memvid-backend:$APP_BUILD_SHA"
export BACKEND_IMAGE
if [ -n "${MEMVID_BACKEND_IMAGE:-}" ]; then
  log "step 4/7: pulling backend image $MEMVID_BACKEND_IMAGE"
  use_registry_image "$MEMVID_BACKEND_IMAGE" "$APP_BUILD_SHA"
elif [ "$BREAK_GLASS" = "1" ]; then
  log "step 4/7: BREAK GLASS: building the backend image on this host"
  compose build
else
  die "no selected image: a deploy runs the image built once in CI by digest (MEMVID_BACKEND_IMAGE); building here needs break glass; nothing changed"
fi

if [ -n "$DEPLOY_SHA" ]; then
  require_current_main "before migration"
fi
# V9.5 Phase D: no migration without a fresh, intact backup of THIS project for THIS release
# (PostgreSQL dump, Storage, EC2 data). No override, break-glass included: fix the backup and
# rerun. docs/release/v9.5/BACKUP_RUNBOOK.md, "Pre-migration backup gate".
BACKUP_MANIFEST="${MEMVID_BACKUP_MANIFEST:-$BACKUP_DIR/release-backup.json}"
log "step 5a/7: checking the pre-migration backup ($BACKUP_MANIFEST)"
# -B: the gate imports BE/scripts/storage_backup from this checkout. Without it python writes
# BE/scripts/__pycache__ here, and the next deploy's clean-tree check (step 3) refuses.
python3 -B "$SCRIPT_DIR/backup_gate.py" check --manifest "$BACKUP_MANIFEST" --env-file "$ENV_FILE" \
  --release-sha "$APP_BUILD_SHA" \
  || die "pre-migration backup gate refused — migration NOT run; the running backend was left as is"
# M1 (Dot Business 7962782415 item 3, 365-PD-003): traffic off and the old roles stopped BEFORE
# the schema changes, so no old runtime ever runs against a migrated database. From here on any
# failure is a HOLD (scripts/_lib.sh hold_after_failure): an outage, never a half-open state.
log "step 5c/7: withdrawing traffic and stopping the old roles before the migration"
withdraw_before_mutation deploy
log "step 5/7: running database migration (scripts.run_migrations — the sanctioned production entry point)"
compose_migration backend python -m scripts.run_migrations --moi-truong production

# `alembic upgrade head` exiting 0 only proves the revision was stamped. Prove the schema
# from the catalogs before the new backend starts; read-only, never repairs anything. On
# failure nothing is started and the HOLD stays (the old roles are already stopped).
log "step 5b/7: verifying the database schema (scripts.verify_db_schema, read-only)"
if ! compose_migration backend python -m scripts.verify_db_schema --moi-truong production; then
  die "database verification failed after migration — new backend NOT started; HOLD kept (old roles stopped). Do not downgrade; follow docs/RUNBOOK_SUBMIT_KEY_INDEX.md"
fi

log "step 6/7: starting backend"
if [ -n "$DEPLOY_SHA" ]; then
  require_current_main "before activation"
  ACTIVE_SHA="$(git -C "$REPO_ROOT" rev-parse HEAD)"
  [ "$ACTIVE_SHA" = "$DEPLOY_SHA" ] \
    || die "activation refused: HEAD moved after build (expected $DEPLOY_SHA, found $ACTIVE_SHA)"
  log "activation SHA verified: $ACTIVE_SHA"
fi
activate_replacement

# Health and every reopen receipt BEFORE traffic: a failure here keeps the HOLD.
log "step 7/7: health check (traffic still held)"
if ! "$SCRIPT_DIR/health.sh"; then
  die "backend failed its health check — deploy did NOT complete; HOLD kept"
fi
reopen_traffic
record_receipt deploy

if [ "$BREAK_GLASS" = "1" ]; then
  ledger_record "$LEDGER_FILE" "$APP_BUILD_SHA" break-glass
  BREAK_GLASS=0 # recorded as a success; the EXIT trap must not add a failure line
else
  ledger_record "$LEDGER_FILE" "$APP_BUILD_SHA" deploy
fi
controller_done
log "deploy complete; recorded $APP_BUILD_SHA in $LEDGER_FILE"
compose ps || log "WARNING: deploy succeeded, but compose ps diagnostics failed"
