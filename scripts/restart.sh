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

APP_BUILD_SHA="$(git -C "$REPO_ROOT" rev-parse HEAD)"
export APP_BUILD_SHA
BACKEND_IMAGE="memvid-backend:$APP_BUILD_SHA"
export BACKEND_IMAGE
docker image inspect "$BACKEND_IMAGE" >/dev/null 2>&1 \
  || die "no local image $BACKEND_IMAGE for the checked-out commit; deploy instead; nothing changed"
[ "$(ingress_topology)" = ingress ] \
  || die "restart needs the ingress to own 8080 (topology: $(ingress_topology)); nothing changed"

withdraw_before_mutation
compose up -d
"$SCRIPT_DIR/health.sh" || die "backend failed its health check after restart; HOLD kept"
reopen_traffic
record_receipt restart
log "restart complete"
compose ps
