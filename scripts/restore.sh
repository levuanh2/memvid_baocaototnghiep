#!/usr/bin/env bash
# Restore /opt/memvid/data from a backup.sh archive, through the same M1 controller as a deploy
# or restart (Personal Dot 6477968361): deploy lock, the archive checked and staged first, the
# withdrawal seen at the ingress, the roles stopped gracefully, the data swapped, the roles
# started on the image the last receipt records, health and every reopen receipt before traffic.
# Destructive; requires explicit confirmation.
#
# Fail-closed: the archive is checked (checksum when a .sha256 exists, gzip/tar readability,
# every member under data/, required files present, SQLite integrity) and fully extracted into
# a staging directory BEFORE anything is stopped. A bad archive leaves the running stack and its
# data untouched.
#
# The controller's own state (data/prestop: the ingress handover record, the unclean-stop and
# incident records, the marker) is the live host's, never the archive's: the archive's copy is
# set aside next to the data directory, unread.
#
# After the swap nothing puts data back or starts the stack on its own: a failure keeps the
# HOLD and records an incident naming where the previous data and the restored data are, so
# the owner reconciles before any deploy, restart or rollback. This restores the EC2 data
# directory only; PostgreSQL and Storage have their own tools and cutoffs
# (docs/release/v9.5/BACKUP_RUNBOOK.md), and this script does not check them against it.
#
# Usage: scripts/restore.sh <path-to-archive.tar.gz> [--yes]
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=_lib.sh
source "$SCRIPT_DIR/_lib.sh"

ARCHIVE="${1:-}"
CONFIRM="${2:-}"

[ -n "$ARCHIVE" ] || die "usage: scripts/restore.sh <path-to-archive.tar.gz> [--yes]"
require_file "$ARCHIVE"
require_compose_file
require_env_file
command -v python3 >/dev/null || die "python3 is required to check SQLite integrity"
LOCK_FILE="${MEMVID_LOCK_FILE:-/opt/memvid/deploy.lock}"
acquire_deploy_lock "$LOCK_FILE"
validate_env
refuse_on_incident

DATA_NAME="$(basename "$DATA_DIR")"
PARENT="$(dirname "$DATA_DIR")"

if [ -f "$ARCHIVE.sha256" ]; then
  [ "$(awk '{print $2}' "$ARCHIVE.sha256" | sed 's/^\*//')" = "$(basename "$ARCHIVE")" ] \
    || die "$ARCHIVE.sha256 names another file"
  ( cd "$(dirname "$ARCHIVE")" && sha256sum -c --status "$(basename "$ARCHIVE").sha256" ) \
    || die "checksum mismatch: $ARCHIVE does not match $ARCHIVE.sha256"
  log "checksum ok"
elif [[ "$(basename "$ARCHIVE")" =~ ^memvid-data-[0-9]{8}-[0-9]{6}-[A-Za-z0-9]{6}\.tar\.gz$ ]]; then
  # backup.sh publishes this name only after its checksum (Codex V9.5 P2): no sidecar = unfinished.
  die "no $ARCHIVE.sha256: this backup never finished; refusing"
else
  log "WARNING: no $ARCHIVE.sha256 (archive made before checksums); relying on the checks below"
fi

MEMBERS="$(tar -tzf "$ARCHIVE")" || die "archive is not a readable .tar.gz: $ARCHIVE"
BAD="$(printf '%s\n' "$MEMBERS" | grep -Ev "^${DATA_NAME}(/|$)" || true)"
[ -z "$BAD" ] || die "archive has members outside ${DATA_NAME}/: $(printf '%s' "$BAD" | head -3 | tr '\n' ' ')"
if printf '%s\n' "$MEMBERS" | grep -Eq '(^|/)\.\.(/|$)'; then die "archive has '..' members"; fi
# Only plain files and directories: a symlink or hard link member could point the restored
# data/ at a file outside it (Codex #249).
LINKS="$(tar -tvzf "$ARCHIVE" | grep -Ev '^[-d]' || true)"
[ -z "$LINKS" ] || die "archive has link or special members; refusing"

mkdir -p "$PARENT"
STAGE="$(mktemp -d "$PARENT/.restore-XXXXXX")"
SWAP=0          # 0 data untouched, 1 the restored data is in place
ASIDE=""
on_exit() {
  local rc=$?
  trap - EXIT
  if [ "$rc" -ne 0 ] && [ "$SWAP" = 1 ]; then
    record_incident "restore stopped after the data swap: restored data in $DATA_DIR, previous data at $ASIDE; nothing reopened; the owner reconciles before any deploy, restart or rollback"
  fi
  [ "$rc" -ne 0 ] && hold_after_failure || true
  rm -rf "$STAGE"
  exit "$rc"
}
trap on_exit EXIT
tar -xzf "$ARCHIVE" -C "$STAGE" || die "extraction failed; nothing was changed"
for f in "${REQUIRED_DATA_FILES[@]}"; do
  rel="${f#"$DATA_DIR"/}"
  [ -f "$STAGE/$DATA_NAME/$rel" ] || die "archive lacks required file $DATA_NAME/$rel; nothing was changed"
done
for d in "${REQUIRED_DATA_DIRS[@]}"; do
  [ "$d" = "$BACKUP_DIR" ] && continue
  rel="${d#"$DATA_DIR"/}"
  [ -d "$STAGE/$DATA_NAME/$rel" ] || die "archive lacks required directory $DATA_NAME/$rel; nothing was changed"
done
python3 - "$STAGE/$DATA_NAME" <<'PY' || die "SQLite integrity check failed; nothing was changed"
import pathlib, sqlite3, sys
for p in sorted(pathlib.Path(sys.argv[1]).rglob("*.sqlite")):
    try:
        ok = sqlite3.connect(p).execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    except sqlite3.DatabaseError as e:
        ok = False
    if not ok:
        sys.exit(f"bad SQLite file: {p.name}")
PY
log "archive validated and staged"

if [ "$CONFIRM" != "--yes" ]; then
  read -r -p "This REPLACES $DATA_DIR with the contents of $ARCHIVE. Continue? [y/N] " reply
  case "$reply" in
    [yY]|[yY][eE][sS]) ;;
    *) die "aborted" ;;
  esac
fi

STAMP="$(date '+%Y%m%d-%H%M%S')"
# Never reuse an existing destination: `mv dir existing-dir` nests instead of failing, which
# would hide the live data inside an old aside copy (Codex V9.5 P2). Checked before the stop.
ASIDE_NAME="${DATA_DIR}.pre-restore-${STAMP}"
ARCHIVE_STATE="${PARENT}/.restore-archive-prestop-${STAMP}"
for dest in "$ASIDE_NAME" "$ARCHIVE_STATE"; do
  [ ! -e "$dest" ] || die "$dest already exists; retry in a second. Nothing was changed"
done

# The roles start again on the image the last receipt records, as restart.sh does.
select_recorded_image restore
[ "$(ingress_topology)" = ingress ] \
  || die "restore needs the ingress to own 8080 (topology: $(ingress_topology)); nothing changed"

log "withdrawing traffic and stopping the roles before the data swap"
withdraw_before_mutation

# The controller state stays the live host's; the archive's copy is set aside, unread.
if [ -e "$STAGE/$DATA_NAME/prestop" ]; then
  mv -T "$STAGE/$DATA_NAME/prestop" "$ARCHIVE_STATE" || die "could not set the archive's controller state aside; data untouched, HOLD kept"
fi
cp -a "$DATA_DIR/prestop" "$STAGE/$DATA_NAME/prestop" || die "could not carry the live controller state over; data untouched, HOLD kept"

log "moving current data dir aside: $ASIDE_NAME"
mv -T "$DATA_DIR" "$ASIDE_NAME" || die "could not move the current data aside; data untouched, HOLD kept"
ASIDE="$ASIDE_NAME"
if ! mv -T "$STAGE/$DATA_NAME" "$DATA_DIR"; then
  mv -T "$ASIDE" "$DATA_DIR" || { log "ERROR: $DATA_DIR is missing; the previous data is at $ASIDE"; exit 1; }
  die "could not put the restored data in place; the previous data is back, HOLD kept"
fi
SWAP=1

log "starting the roles on the restored data (traffic still held)"
activate_replacement
"$SCRIPT_DIR/health.sh" || die "backend failed its health check on the restored data; HOLD kept"
reopen_traffic
record_receipt restore
controller_done
if [ -e "$ARCHIVE_STATE" ]; then
  log "restore complete — previous data kept at $ASIDE; the archive's controller state set aside at $ARCHIVE_STATE"
else
  log "restore complete — previous data kept at $ASIDE"
fi
