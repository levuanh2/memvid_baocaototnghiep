#!/usr/bin/env bash
# Restart the production backend roles without rebuilding images, through the same M1
# controller as a deploy (365-PD-002): deploy lock, withdrawal seen at the ingress, roles
# stopped, started on the image they ran, health and every reopen receipt before traffic.
# Any failure leaves a confirmed HOLD or a recorded incident.
#
# Usage: scripts/restart.sh
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=_lib.sh
source "$SCRIPT_DIR/_lib.sh"

on_exit() {
  local rc=$?
  trap - EXIT
  [ "$rc" -ne 0 ] && hold_after_failure || true
  exit "$rc"
}
trap on_exit EXIT

[ "$#" -eq 0 ] || die "usage: scripts/restart.sh (roles are restarted together; single-service restarts bypassed the ingress controller)"
LOCK_FILE="${MEMVID_LOCK_FILE:-/opt/memvid/deploy.lock}"
acquire_deploy_lock "$LOCK_FILE"
require_compose_file
require_env_file
validate_env
refuse_on_incident

# What to restart is what the last receipt says is running, never just the checkout: a failed
# deploy can leave another commit checked out. All three must agree, or nothing changes.
read -r _ R_SHA _ _ R_IMG <<<"$(last_receipt)" || true
R_IMG="${R_IMG#image=}"
RUN_SHA="$(docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$BACKEND_CONTAINER" 2>/dev/null | sed -n 's/^APP_BUILD_SHA=//p')"
RUN_IMG="$(docker inspect --format '{{.Image}}' "$BACKEND_CONTAINER" 2>/dev/null || true)"
W_IMG="$(docker inspect --format '{{.Image}}' "$WORKER_CONTAINER" 2>/dev/null || true)"
HEAD_SHA="$(git -C "$REPO_ROOT" rev-parse HEAD)"
[ -n "${R_SHA:-}" ] && [ "$R_SHA" = "$RUN_SHA" ] && [ "$R_SHA" = "$HEAD_SHA" ] && [ -n "$RUN_IMG" ] && [ "$R_IMG" = "$RUN_IMG" ] \
  || die "restart refused: last receipt (${R_SHA:-none} ${R_IMG:-none}), running backend (${RUN_SHA:-none} ${RUN_IMG:-none}) and checkout ($HEAD_SHA) disagree; deploy instead; nothing changed"
[ -z "$W_IMG" ] || [ "$W_IMG" = "$R_IMG" ] \
  || die "restart refused: the worker container runs $W_IMG, not the recorded $R_IMG; deploy instead; nothing changed"
APP_BUILD_SHA="$R_SHA"
export APP_BUILD_SHA
BACKEND_IMAGE="memvid-backend:$APP_BUILD_SHA"
export BACKEND_IMAGE
[ "$(docker image inspect "$BACKEND_IMAGE" --format '{{.Id}}' 2>/dev/null || true)" = "$R_IMG" ] \
  || die "local image $BACKEND_IMAGE is not the recorded $R_IMG; nothing changed"
[ "$(ingress_topology)" = ingress ] \
  || die "restart needs the ingress to own 8080 (topology: $(ingress_topology)); nothing changed"

withdraw_before_mutation
compose up -d
"$SCRIPT_DIR/health.sh" || die "backend failed its health check after restart; HOLD kept"
reopen_traffic
record_receipt restart
controller_done
log "restart complete"
compose ps
