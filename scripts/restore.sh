#!/usr/bin/env bash
# Restore /opt/memvid/data from a backup.sh archive. Destructive — stops the
# stack, replaces the data directory, restarts. Requires explicit confirmation.
#
# Fail-closed: the archive is checked (checksum when a .sha256 exists, gzip/tar
# readability, every member under data/, required files present, SQLite
# integrity) and fully extracted into a staging directory BEFORE the stack is
# stopped. A bad archive leaves the running stack and its data untouched.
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
trap 'rm -rf "$STAGE"' EXIT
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
ASIDE=""
# Never reuse an existing destination: `mv dir existing-dir` nests instead of failing, which
# would hide the live data inside an old aside copy (Codex V9.5 P2). Checked before the stop.
ASIDE_NAME="${DATA_DIR}.pre-restore-${STAMP}"
FAILED_NAME="${DATA_DIR}.failed-restore-${STAMP}"
for dest in "$ASIDE_NAME" "$FAILED_NAME"; do
  [ ! -e "$dest" ] || die "$dest already exists; retry in a second. Nothing was changed"
done
# After `compose stop` every failure puts the previous data back and restarts (Codex #249).
activation_failed() {
  log "ERROR: activation failed; putting the previous data back"
  if [ -n "$ASIDE" ] && [ -d "$ASIDE" ]; then
    [ ! -e "$DATA_DIR" ] || mv -T "$DATA_DIR" "$FAILED_NAME"
    mv -T "$ASIDE" "$DATA_DIR"
  fi
  compose up -d || log "ERROR: the stack did not start; data in $DATA_DIR is the previous data"
  die "restore failed during activation; previous data is back in $DATA_DIR"
}

log "stopping services"
compose stop || activation_failed

if [ -d "$DATA_DIR" ]; then
  log "moving current data dir aside: $ASIDE_NAME"
  mv -T "$DATA_DIR" "$ASIDE_NAME" || activation_failed
  ASIDE="$ASIDE_NAME"
fi
mv -T "$STAGE/$DATA_NAME" "$DATA_DIR" || activation_failed

log "starting services"
compose up -d || activation_failed

log "restore complete — previous data kept at ${ASIDE:-<none>}"
