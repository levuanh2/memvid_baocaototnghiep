#!/usr/bin/env bash
# No real Docker. Exercises scripts/backup.sh and scripts/restore.sh against a
# temporary data directory and a docker shim that only logs its arguments.
# Set MEMVID_TEST_ROOT to test a mutated temporary copy.
set -euo pipefail

ROOT="${MEMVID_TEST_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
SHIM_DIR="$TMP/bin"
DOCKER_LOG="$TMP/docker.log"
OUTPUT="$TMP/output.log"
ENV_FILE="$TMP/deploy.env"
DATA_DIR="$TMP/opt/data"
BACKUP_DIR="$TMP/backups"
PY="${PYTHON:-python3}"

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
pass() { printf 'PASS: %s\n' "$*"; }

mkdir -p "$SHIM_DIR" "$BACKUP_DIR"
FAIL_UP_ONCE="$TMP/fail-up-once"
cat >"$SHIM_DIR/docker" <<EOF
#!/usr/bin/env bash
printf '%s\n' "\$*" >>"$DOCKER_LOG"
case "\$*" in *" up -d"*) if [ -f "$FAIL_UP_ONCE" ]; then rm -f "$FAIL_UP_ONCE"; exit 1; fi ;; esac
EOF
chmod +x "$SHIM_DIR/docker"
LOCK_FILE="$TMP/deploy.lock"
if ! command -v flock >/dev/null; then  # Git Bash on Windows only; CI uses the real flock
  printf '#!/usr/bin/env bash\nexit 0\n' >"$SHIM_DIR/flock"; chmod +x "$SHIM_DIR/flock"; NO_FLOCK=1
fi
: >"$ENV_FILE"
# A complete deploy env, so restore.sh's controller checks are reached (values are dummies).
printf '%s\n' DATABASE_URL=postgresql://u@db.example.invalid/d SUPABASE_URL=https://x.supabase.co \
  SUPABASE_SECRET_KEY=x SUPABASE_STORAGE_BUCKET=x AUTH_SECRET=x GEMINI_API_KEY=x FPT_AI_API_KEY=x \
  ALEMBIC_PRODUCTION_HOST=db.example.invalid ALEMBIC_PRODUCTION_DB=d INGRESS_TRUSTED_PROXIES=192.0.2.0/24 \
  TRUSTED_PROXY_CIDRS=192.0.2.0/24,172.31.250.2/32 >"$ENV_FILE"
MIG_ENV="$TMP/migration.env"
printf 'MIGRATION_DATABASE_URL=postgresql://o@db.example.invalid/d\n' >"$MIG_ENV"; chmod 600 "$MIG_ENV"
RECEIPTS="$TMP/deploy-receipts.log"

run() { # run <script> [args...]: exit status in $status, output in $OUTPUT
  local script="$1"; shift
  set +e
  PATH="$SHIM_DIR:$PATH" MEMVID_ENV_FILE="$ENV_FILE" MEMVID_DATA_DIR="$DATA_DIR" \
    MEMVID_BACKUP_DIR="$BACKUP_DIR" MEMVID_LOCK_FILE="$LOCK_FILE" MEMVID_MIGRATION_ENV_FILE="$MIG_ENV" \
    MEMVID_DEPLOY_RECEIPTS="$RECEIPTS" bash "$ROOT/scripts/$script" "$@" >"$OUTPUT" 2>&1
  status=$?
  set -e
}

seed_data() { # a live-looking data dir: index files + WAL-mode SQLite with uncheckpointed rows
  rm -rf "$DATA_DIR"
  mkdir -p "$DATA_DIR/index" "$DATA_DIR/memory" "$DATA_DIR/input_docs"
  printf 'vectors-v1' >"$DATA_DIR/index/faiss.bin"
  printf 'doc' >"$DATA_DIR/input_docs/a.pdf"
  "$PY" - "$DATA_DIR/memory" <<'PYEOF'
import sqlite3, sys, pathlib
d = pathlib.Path(sys.argv[1])
for name in ("checkpoints.sqlite", "jobs.sqlite"):
    c = sqlite3.connect(d / name)
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA wal_autocheckpoint=0")
    c.execute("CREATE TABLE t (v TEXT)")
    c.executemany("INSERT INTO t VALUES (?)", [(f"row{i}",) for i in range(50)])
    c.commit()
    # leave the connection open so the rows stay only in the -wal file
    globals().setdefault("keep", []).append(c)
import os
sys.stdout.flush()
os._exit(0)  # no close, no checkpoint: the main files lack the rows
PYEOF
}

rows() { "$PY" -c 'import sqlite3,sys; print(sqlite3.connect(sys.argv[1]).execute("select count(*) from t").fetchone()[0])' "$1"; }

latest_archive() { ls -1t "$BACKUP_DIR"/memvid-data-*.tar.gz | head -1; }

# 1. Backup of a live WAL database: the archive holds every row and has a checksum.
seed_data
run backup.sh
[ "$status" -eq 0 ] || { cat "$OUTPUT" >&2; fail "backup.sh exited $status"; }
ARCHIVE="$(latest_archive)"
[ -f "$ARCHIVE.sha256" ] || fail "backup wrote no checksum file"
if tar -tzf "$ARCHIVE" | grep -Eq -- '-(wal|shm)$'; then fail "archive carries raw -wal/-shm files"; fi
X="$TMP/extract"; mkdir -p "$X"; tar -xzf "$ARCHIVE" -C "$X"
[ "$(rows "$X/data/memory/checkpoints.sqlite")" = 50 ] || fail "archived checkpoints.sqlite lost WAL rows"
[ "$(rows "$X/data/memory/jobs.sqlite")" = 50 ] || fail "archived jobs.sqlite lost WAL rows"
[ "$(cat "$X/data/index/faiss.bin")" = vectors-v1 ] || fail "index not archived"
pass "live WAL backup archives every row, with checksum"

# What touches the stack, in the docker shim's log (inspections only read).
stack_touched() { grep -Eq '(^| )(stop|up|run|rm|kill|start|restart|down)( |$)' "$DOCKER_LOG"; }

restore_refused() { # restore_refused <archive> <label>: must fail before touching the stack or data
  local before
  before="$(cd "$DATA_DIR" && find . -type f | sort | xargs cat | cksum)"
  : >"$DOCKER_LOG"
  rm -rf "$DATA_DIR".pre-restore-*
  run restore.sh "$1" --yes
  [ "$status" -ne 0 ] || fail "$2: restore accepted a bad archive"
  ! stack_touched || { cat "$DOCKER_LOG" >&2; fail "$2: stack touched before the archive was validated"; }
  ! ls -d "$DATA_DIR".pre-restore-* >/dev/null 2>&1 || fail "$2: data dir moved aside"
  [ "$(cd "$DATA_DIR" && find . -type f | sort | xargs cat | cksum)" = "$before" ] || fail "$2: data dir changed"
  pass "$2: refused, stack and data untouched"
}

seed_data
GOOD="$(latest_archive)"

# 2. Truncated archive.
head -c 200 "$GOOD" >"$BACKUP_DIR/memvid-data-truncated.tar.gz"
restore_refused "$BACKUP_DIR/memvid-data-truncated.tar.gz" "truncated archive"

# 3. Checksum mismatch.
cp "$GOOD" "$BACKUP_DIR/memvid-data-tampered.tar.gz"
printf '%s  %s\n' 0000000000000000000000000000000000000000000000000000000000000000 \
  memvid-data-tampered.tar.gz >"$BACKUP_DIR/memvid-data-tampered.tar.gz.sha256"
restore_refused "$BACKUP_DIR/memvid-data-tampered.tar.gz" "checksum mismatch"

# 3b. Checksum file for another archive (copied sidecar).
cp "$GOOD" "$BACKUP_DIR/memvid-data-renamed.tar.gz"
cp "$GOOD" "$BACKUP_DIR/memvid-data-other.tar.gz"   # the named file exists and matches
sed 's/memvid-data-[0-9-]*\.tar\.gz/memvid-data-other.tar.gz/' "$GOOD.sha256" \
  | sed "s/^[0-9a-f]*/$(sha256sum "$GOOD" | cut -d' ' -f1)/" >"$BACKUP_DIR/memvid-data-renamed.tar.gz.sha256"
restore_refused "$BACKUP_DIR/memvid-data-renamed.tar.gz" "checksum file names another archive"

# 4. Member outside data/ (path escape).
mkdir -p "$TMP/evil/data/memory" "$TMP/evil/data/index" "$TMP/evil/data/input_docs" "$TMP/evil/etc"
cp "$DATA_DIR/memory/checkpoints.sqlite" "$TMP/evil/data/memory/"
printf x >"$TMP/evil/etc/cron"
tar -czf "$BACKUP_DIR/memvid-data-escape.tar.gz" -C "$TMP/evil" data etc
restore_refused "$BACKUP_DIR/memvid-data-escape.tar.gz" "member outside data/"

# 5. Required file missing.
mkdir -p "$TMP/nockpt/data/index" "$TMP/nockpt/data/memory" "$TMP/nockpt/data/input_docs"
printf x >"$TMP/nockpt/data/index/faiss.bin"
tar -czf "$BACKUP_DIR/memvid-data-nockpt.tar.gz" -C "$TMP/nockpt" data
restore_refused "$BACKUP_DIR/memvid-data-nockpt.tar.gz" "missing checkpoints.sqlite"

# 5b. Required directory missing (index/).
mkdir -p "$TMP/noidx/data/memory" "$TMP/noidx/data/input_docs"
cp "$DATA_DIR/memory/checkpoints.sqlite" "$TMP/noidx/data/memory/"
tar -czf "$BACKUP_DIR/memvid-data-noidx.tar.gz" -C "$TMP/noidx" data
restore_refused "$BACKUP_DIR/memvid-data-noidx.tar.gz" "missing index/ directory"

# 6. Corrupt SQLite inside a well-formed archive.
mkdir -p "$TMP/badsql/data/memory" "$TMP/badsql/data/index" "$TMP/badsql/data/input_docs"
head -c 4096 /dev/urandom >"$TMP/badsql/data/memory/checkpoints.sqlite"
tar -czf "$BACKUP_DIR/memvid-data-badsql.tar.gz" -C "$TMP/badsql" data
restore_refused "$BACKUP_DIR/memvid-data-badsql.tar.gz" "corrupt SQLite"

# 7. Link member (symlink to a file outside data/) in a well-formed archive.
"$PY" - "$BACKUP_DIR/memvid-data-link.tar.gz" "$DATA_DIR/memory/checkpoints.sqlite" <<'PYEOF'
import sys, tarfile
with tarfile.open(sys.argv[1], "w:gz") as t:
    for name in ("data", "data/memory", "data/index", "data/input_docs"):
        d = tarfile.TarInfo(name); d.type = tarfile.DIRTYPE; t.addfile(d)
    l = tarfile.TarInfo("data/memory/checkpoints.sqlite"); l.type = tarfile.SYMTYPE
    l.linkname = sys.argv[2]; t.addfile(l)
PYEOF
restore_refused "$BACKUP_DIR/memvid-data-link.tar.gz" "symlink member"

# 8. A valid archive, but the controller's preconditions are not met (no receipt of what runs,
# so no recorded image to start again): refused after validation, stack and data untouched.
# The swap, the HOLD on failure and the reopen run on real Docker in scripts/qualify.
seed_data
restore_refused "$GOOD" "valid archive, no recorded image to start again"
grep -q "restore refused: last receipt" "$OUTPUT" || { cat "$OUTPUT" >&2; fail "refused for another reason"; }

# 9. Concurrent deploy/restore holds the lock: backup and restore refuse.
if [ -z "${NO_FLOCK:-}" ]; then
  exec 8>"$LOCK_FILE"; flock -n 8
  run backup.sh; [ "$status" -ne 0 ] || fail "backup ran while the deploy lock was held"
  : >"$DOCKER_LOG"; run restore.sh "$GOOD" --yes
  [ "$status" -ne 0 ] && ! stack_touched || fail "restore ran while the deploy lock was held"
  exec 8>&-
  pass "deploy lock held: backup and restore refuse"
else
  printf 'NOTE: flock unavailable on this machine; lock scenario runs in CI only\n'
fi

# 10. Two backups in the same second: two archives, each with its own valid checksum.
FIXED="$TMP/fixed-date"; mkdir -p "$FIXED"
printf '#!/usr/bin/env bash\necho 20261205-120000\n' >"$FIXED/date"; chmod +x "$FIXED/date"
seed_data
PATH="$FIXED:$PATH" run backup.sh; [ "$status" -eq 0 ] || { cat "$OUTPUT" >&2; fail "first same-second backup"; }
PATH="$FIXED:$PATH" run backup.sh; [ "$status" -eq 0 ] || { cat "$OUTPUT" >&2; fail "second same-second backup"; }
SAME=( "$BACKUP_DIR"/memvid-data-20261205-120000-*.tar.gz )
[ "${#SAME[@]}" -eq 2 ] || fail "same-second backups: expected 2 archives, got ${#SAME[@]}"
for a in "${SAME[@]}"; do
  ( cd "$BACKUP_DIR" && sha256sum -c --status "$(basename "$a").sha256" ) || fail "same-second archive $a: bad checksum"
done
pass "same-second backups never overwrite each other"

# 11. Checksum step fails: no archive is left under a final name.
BROKEN="$TMP/broken-sha"; mkdir -p "$BROKEN"
printf '#!/usr/bin/env bash\nexit 1\n' >"$BROKEN/sha256sum"; chmod +x "$BROKEN/sha256sum"
printf '#!/usr/bin/env bash\necho 20261205-130000\n' >"$BROKEN/date"; chmod +x "$BROKEN/date"
PATH="$BROKEN:$PATH" run backup.sh
[ "$status" -ne 0 ] || fail "backup reported success without a checksum"
! ls "$BACKUP_DIR"/memvid-data-20261205-130000-* >/dev/null 2>&1 || fail "failed backup left files behind"
pass "checksum failure: nothing published"

# 12. A new-format archive without its checksum is an unfinished backup: refused.
cp "${SAME[0]}" "$BACKUP_DIR/memvid-data-20261205-140000-AbC123.tar.gz"
restore_refused "$BACKUP_DIR/memvid-data-20261205-140000-AbC123.tar.gz" "new-format archive without checksum"

# 13. The aside destination already exists: refused before the stack stops; old copy intact.
seed_data
mkdir -p "$DATA_DIR.pre-restore-20261205-120000"; printf keep >"$DATA_DIR.pre-restore-20261205-120000/marker"
before="$(cd "$DATA_DIR" && find . -type f | sort | xargs cat | cksum)"
: >"$DOCKER_LOG"
PATH="$FIXED:$PATH" run restore.sh "${SAME[0]}" --yes
[ "$status" -ne 0 ] || fail "restore reused an existing aside directory"
! stack_touched || fail "aside collision: stack touched"
[ "$(cat "$DATA_DIR.pre-restore-20261205-120000/marker")" = keep ] || fail "aside collision: old copy changed"
[ ! -e "$DATA_DIR.pre-restore-20261205-120000/$(basename "$DATA_DIR")" ] || fail "aside collision: live data nested"
[ "$(cd "$DATA_DIR" && find . -type f | sort | xargs cat | cksum)" = "$before" ] || fail "aside collision: data changed"
pass "existing aside destination: refused, nothing nested"

# 14. A restore that awaits the owner's reconciliation (its record lives outside the data
# directory): another restore is refused before validation, stack and data untouched.
seed_data
STATE_REC="$(dirname "$DATA_DIR")/restore-awaiting-owner"
printf '2026-12-23T00:00:00Z restore HELD: test record\n' >"$STATE_REC"
restore_refused "$GOOD" "a restore awaiting the owner's reconciliation"
grep -q "awaits the owner's reconciliation" "$OUTPUT" || { cat "$OUTPUT" >&2; fail "refused for another reason"; }
[ "$(cat "$STATE_REC")" = "2026-12-23T00:00:00Z restore HELD: test record" ] || fail "the owner's record was changed"
rm -f "$STATE_REC"
pass "pending restore record outside the data directory: refused, record kept"
