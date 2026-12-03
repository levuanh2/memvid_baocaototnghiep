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

DATA_NAME="$(basename "$DATA_DIR")"
PARENT="$(dirname "$DATA_DIR")"

if [ -f "$ARCHIVE.sha256" ]; then
  ( cd "$(dirname "$ARCHIVE")" && sha256sum -c --status "$(basename "$ARCHIVE").sha256" ) \
    || die "checksum mismatch: $ARCHIVE does not match $ARCHIVE.sha256"
  log "checksum ok"
else
  log "WARNING: no $ARCHIVE.sha256 (archive made before checksums); relying on the checks below"
fi

MEMBERS="$(tar -tzf "$ARCHIVE")" || die "archive is not a readable .tar.gz: $ARCHIVE"
BAD="$(printf '%s\n' "$MEMBERS" | grep -Ev "^${DATA_NAME}(/|$)" || true)"
[ -z "$BAD" ] || die "archive has members outside ${DATA_NAME}/: $(printf '%s' "$BAD" | head -3 | tr '\n' ' ')"
if printf '%s\n' "$MEMBERS" | grep -Eq '(^|/)\.\.(/|$)'; then die "archive has '..' members"; fi

mkdir -p "$PARENT"
STAGE="$(mktemp -d "$PARENT/.restore-XXXXXX")"
trap 'rm -rf "$STAGE"' EXIT
tar -xzf "$ARCHIVE" -C "$STAGE" || die "extraction failed; nothing was changed"
for f in "${REQUIRED_DATA_FILES[@]}"; do
  rel="${f#"$DATA_DIR"/}"
  [ -f "$STAGE/$DATA_NAME/$rel" ] || die "archive lacks required file $DATA_NAME/$rel; nothing was changed"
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

log "stopping services"
compose stop

STAMP="$(date '+%Y%m%d-%H%M%S')"
if [ -d "$DATA_DIR" ]; then
  log "moving current data dir aside: ${DATA_DIR}.pre-restore-${STAMP}"
  mv "$DATA_DIR" "${DATA_DIR}.pre-restore-${STAMP}"
fi
mv "$STAGE/$DATA_NAME" "$DATA_DIR"

log "starting services"
compose up -d

log "restore complete — previous data kept at ${DATA_DIR}.pre-restore-${STAMP}"
