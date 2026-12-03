#!/usr/bin/env bash
# Archive /opt/memvid/data (index, memory/sqlite, checkpoints, input_docs)
# into a timestamped tarball under /opt/memvid/backups, with a .sha256 file.
# Business data lives in Supabase (Postgres + Storage); this script only covers
# this instance's local bind-mounted state. On the Supabase Free plan nothing
# backs Postgres or Storage up automatically: see docs/AWS_DEPLOYMENT.md.
#
# The stack may keep running: every *.sqlite file is copied with SQLite's online
# backup API (a consistent snapshot that includes rows still in the -wal file),
# never tarred raw. The archive is verified before it gets its final name.
#
# Usage: scripts/backup.sh
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=_lib.sh
source "$SCRIPT_DIR/_lib.sh"

[ -d "$DATA_DIR" ] || die "data directory not found: $DATA_DIR"
command -v python3 >/dev/null || die "python3 is required for consistent SQLite snapshots"
# The deploy/rollback/restore lock: no restore or deploy can swap data/ mid-backup (Codex #249).
LOCK_FILE="${MEMVID_LOCK_FILE:-/opt/memvid/deploy.lock}"
acquire_deploy_lock "$LOCK_FILE"

mkdir -p "$BACKUP_DIR"
STAMP="$(date '+%Y%m%d-%H%M%S')"
NAME="memvid-data-${STAMP}.tar.gz"
ARCHIVE="$BACKUP_DIR/$NAME"
DATA_NAME="$(basename "$DATA_DIR")"
STAGE="$(mktemp -d "$BACKUP_DIR/.stage-XXXXXX")"
trap 'rm -rf "$STAGE" "$ARCHIVE.partial"' EXIT

log "snapshotting SQLite files under $DATA_DIR"
python3 - "$DATA_DIR" "$STAGE/$DATA_NAME" <<'PY'
import pathlib, sqlite3, sys
src_root, dst_root = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
for src in sorted(src_root.rglob("*.sqlite")):
    dst = dst_root / src.relative_to(src_root)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(src, timeout=30) as s, sqlite3.connect(dst) as d:
        s.backup(d)
        d.execute("PRAGMA journal_mode=DELETE")
        if d.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            sys.exit(f"integrity_check failed on snapshot of {src.relative_to(src_root)}")
PY

log "archiving $DATA_DIR -> $ARCHIVE"
# Raw SQLite files (and their -wal/-shm) come from the snapshot, everything else from DATA_DIR.
# (--exclude would also drop the snapshots, so they are appended in a second step.)
tar -cf "$STAGE/data.tar" \
  --exclude='*.sqlite' --exclude='*.sqlite-wal' --exclude='*.sqlite-shm' --exclude='*.sqlite-journal' \
  -C "$(dirname "$DATA_DIR")" "$DATA_NAME"
if [ -d "$STAGE/$DATA_NAME" ]; then tar -rf "$STAGE/data.tar" -C "$STAGE" "$DATA_NAME"; fi
gzip -c "$STAGE/data.tar" >"$ARCHIVE.partial"
tar -tzf "$ARCHIVE.partial" >/dev/null || die "archive verification failed"
mv "$ARCHIVE.partial" "$ARCHIVE"
( cd "$BACKUP_DIR" && sha256sum "$NAME" >"$NAME.sha256" )

log "backup complete: $ARCHIVE ($(du -h "$ARCHIVE" | cut -f1)), checksum $ARCHIVE.sha256"
