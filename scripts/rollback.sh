#!/usr/bin/env bash
# Roll back to an exact, previously ledgered deployment SHA. An unledgered SHA
# requires the same explicit, audited break-glass flag as deploy.sh, plus
# MEMVID_BREAK_GLASS_REASON. The ledger starts empty: until the first pinned
# deploy is recorded, every rollback is a break-glass rollback.
# Usage: scripts/rollback.sh <full-sha>
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=_lib.sh
source "$SCRIPT_DIR/_lib.sh"

on_exit() {
  local rc=$?
  trap - EXIT
  if [ "$rc" -ne 0 ]; then
    hold_after_failure || true
    [ "${BREAK_GLASS:-0}" = "1" ] && { ledger_record "$LEDGER_FILE" "${SHA:-$REF}" break-glass-failed || true; }
  fi
  exit "$rc"
}
trap on_exit EXIT

REF="${1:-}"
LOCK_FILE="${MEMVID_LOCK_FILE:-/opt/memvid/deploy.lock}"
LEDGER_FILE="${MEMVID_DEPLOY_LEDGER:-/opt/memvid/deployments.log}"
BREAK_GLASS=0

[[ "$REF" =~ ^[0-9a-f]{40}$ ]] || die "usage: scripts/rollback.sh <full-40-character-lowercase-sha>"
acquire_deploy_lock "$LOCK_FILE"

require_compose_file
require_env_file
refuse_on_incident
[ -d "$REPO_ROOT/.git" ] || die "no .git directory at $REPO_ROOT — cannot rollback"
SHA="$(git -C "$REPO_ROOT" rev-parse --verify "$REF^{commit}" 2>/dev/null)" \
  || die "unknown commit SHA: $REF"
[ "$SHA" = "$REF" ] || die "rollback requires the exact full commit SHA"

if ! awk -v sha="$SHA" '$2 == sha && ($3 == "deploy" || $3 == "rollback" || $3 == "break-glass") { found=1 } END { exit !found }' "$LEDGER_FILE" 2>/dev/null; then
  if [ "${MEMVID_BREAK_GLASS:-}" = "1" ]; then
    require_break_glass_reason
    BREAK_GLASS=1
    ledger_record "$LEDGER_FILE" "$SHA" break-glass-attempt
    log "WARNING: BREAK GLASS ROLLBACK authorized by $(whoami) at $(date -u '+%Y-%m-%dT%H:%M:%SZ'); $SHA is not in $LEDGER_FILE"
  else
    die "rollback SHA $SHA is not in the deployment ledger; use MEMVID_BREAK_GLASS=1 only for an audited emergency"
  fi
fi

# M1 floor (RG-07, 365-PD-002): the first ingress release is forward-only. A target whose tree has
# no ingress service would publish 8080 from the backend again and bypass the controller; no
# break-glass path skips this. Decide before any checkout or build.
git -C "$REPO_ROOT" show "$SHA:docker-compose.prod.yml" 2>/dev/null | grep -qx '  ingress:' \
  || die "rollback refused: $SHA predates the M1 ingress (forward-only, RG-07); deploy a fixed commit instead; nothing was checked out"

# Archive rollback floor (issue #18, migrations 20261118/20261119; owner 2026-11-19).
# Code older than the review-topic archive deletes a regenerated plan, and the cascade
# would take archived topics with their practice history (the database guard refuses
# that too; this is the second layer). Decide BEFORE any checkout or build. Fail closed:
# no break-glass path skips it. A target is archive-aware only if ITS tree carries both
# migrations and the contract marker BE/shared/archive_contract.py (version 1), whose
# behaviour CI enforces on every deployable SHA (Codex task50: a keyword was not proof).
target_supports_archive() {
  git -C "$REPO_ROOT" cat-file -e "$1:BE/alembic/versions/20261118_review_item_archive.py" 2>/dev/null \
    && git -C "$REPO_ROOT" cat-file -e "$1:BE/alembic/versions/20261119_review_item_guard.py" 2>/dev/null \
    && git -C "$REPO_ROOT" show "$1:BE/shared/archive_contract.py" 2>/dev/null \
         | grep -x 'ARCHIVE_CONTRACT_VERSION = 1' >/dev/null
}
log "archive preflight: reading archive facts from the database (read-only)"
PREFLIGHT_ERR="$(mktemp)"
PREFLIGHT_OK=1
PREFLIGHT="$(compose_migration -T backend \
  python -m scripts.rollback_preflight --moi-truong production 2>"$PREFLIGHT_ERR")" || PREFLIGHT_OK=0
# Exactly one stdout line, exactly this shape (diagnostics go to stderr).
FACTS_RE='^archive_schema=([01]) history_topics=([0-9]+) guard=([01])$'
if [ "$PREFLIGHT_OK" = 1 ] && [[ "$PREFLIGHT" =~ $FACTS_RE ]]; then
  SCHEMA="${BASH_REMATCH[1]}" HISTORY="${BASH_REMATCH[2]}" GUARD="${BASH_REMATCH[3]}"
  rm -f "$PREFLIGHT_ERR"
  if [ "$SCHEMA" = 1 ] && [ "$GUARD" != 1 ]; then
    die "rollback refused: the archive guard is missing or disabled (guard=0); restore it first (docs/RUNBOOK_REVIEW_ITEM_ARCHIVE.md, section 2); nothing was checked out"
  fi
  # The floor exists once the archive schema does (before #194 nothing is archived and
  # old code is the deployed code). It does not wait for history: history can appear
  # while this rollback builds (Codex task54), and the schema itself only changes under
  # the deploy lock this script holds.
  if [ "$SCHEMA" = 1 ] && ! target_supports_archive "$SHA"; then
    die "rollback refused: $SHA predates the review-topic archive, which this database already has ($HISTORY topic(s) hold practice history now; more can appear while a rollback builds). Older code regenerates by deleting plans, which the database guard refuses, breaking the feature. Roll back to a SHA carrying migrations 20261118/20261119 and BE/shared/archive_contract.py, or roll forward (docs/RUNBOOK_REVIEW_ITEM_ARCHIVE.md)"
  fi
  log "archive preflight: archive_schema=$SCHEMA history_topics=$HISTORY guard=$GUARD; target $SHA accepted"
else
  tail -n 5 "$PREFLIGHT_ERR" >&2 2>/dev/null || true
  rm -f "$PREFLIGHT_ERR"
  # Unknown facts: only a target that is safe whatever they are (archive-aware) may go,
  # so a database outage does not block an emergency rollback to a safe SHA.
  target_supports_archive "$SHA" \
    || die "rollback refused: the archive preflight could not read the database (or its output was not exactly one facts line), and $SHA is not archive-aware; nothing was checked out (docs/RUNBOOK_REVIEW_ITEM_ARCHIVE.md)"
  log "WARNING: archive facts unreadable; target is archive-aware ($SHA), rollback continues"
fi

if [ -n "$(git -C "$REPO_ROOT" status --porcelain)" ]; then
  git -C "$REPO_ROOT" status --short >&2
  die "uncommitted changes in $REPO_ROOT — commit/stash them before rolling back"
fi

CURRENT="$(git -C "$REPO_ROOT" rev-parse --short HEAD)"
log "rolling back from $CURRENT to $SHA"
git -C "$REPO_ROOT" checkout --detach "$SHA"
refuse_unclean_build_inputs
APP_BUILD_SHA="$(git -C "$REPO_ROOT" rev-parse HEAD)"
export APP_BUILD_SHA
log "repo is now intentionally detached at $APP_BUILD_SHA"

# The artifact that ran for this commit before (365-PD-003), by digest from the receipts; a
# local build only under break glass.
BACKEND_IMAGE="memvid-backend:$APP_BUILD_SHA"
export BACKEND_IMAGE
ROLLBACK_REF="$(receipt_ref_for "$APP_BUILD_SHA")"
if [ -n "$ROLLBACK_REF" ]; then
  log "using the recorded artifact $ROLLBACK_REF"
  export MEMVID_BACKEND_IMAGE="$ROLLBACK_REF"
  use_registry_image "$ROLLBACK_REF" "$APP_BUILD_SHA"
elif [ "$BREAK_GLASS" = "1" ]; then
  log "BREAK GLASS: no recorded artifact for $APP_BUILD_SHA; building on this host"
  compose build
else
  die "rollback refused: no recorded registry artifact for $APP_BUILD_SHA in $RECEIPTS_FILE; use break glass only for an audited emergency"
fi

# Same controller as a deploy, without a migration (code-only rollback). Any failure exits
# through on_exit: HOLD (or incident), and a failed break-glass attempt is ledgered.
withdraw_before_mutation
activate_replacement
"$SCRIPT_DIR/health.sh" || die "backend failed its health check after rollback to $SHA (was at $CURRENT); HOLD kept"
reopen_traffic
action=rollback
[ "$BREAK_GLASS" = "1" ] && action=break-glass
ledger_record "$LEDGER_FILE" "$APP_BUILD_SHA" "$action"
record_receipt "$action"
log "rollback complete, recorded in $LEDGER_FILE"
