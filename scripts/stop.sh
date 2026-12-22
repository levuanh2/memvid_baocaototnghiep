#!/usr/bin/env bash
# Take the backend roles out of service through the M1 controller: deploy lock, withdrawal seen
# at the ingress, then the roles are stopped. The ingress keeps running and answers its own 503
# (HOLD). Data under /opt/memvid/data is untouched (bind mounts). Bring the roles back with
# scripts/restart.sh, which reopens only after the gate.
#
# Usage: scripts/stop.sh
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

LOCK_FILE="${MEMVID_LOCK_FILE:-/opt/memvid/deploy.lock}"
acquire_deploy_lock "$LOCK_FILE"
require_compose_file
require_env_file
refuse_on_incident

[ "$(ingress_topology)" = ingress ] \
  || die "stop needs the ingress to own 8080 (topology: $(ingress_topology)); nothing changed"
withdraw_before_mutation
log "stopped: backend roles down, marker present, ingress answering its own 503 (HOLD)"
compose ps
