"""M1 release safety (A): restore rehearsal per store, synthetic data only.

Each case writes marker A, takes the supported capture, writes marker B after the capture,
restores, and checks separately: marker A is back, marker B is gone (the cutoff), the
restored store passes its integrity check, and the application's own reader still reads it.
The data written after the capture is never deleted: ``restore.sh`` keeps it aside, and the
test asserts that too.

Stores covered here (see docs/release/m1/STORE-INVENTORY.md for the full list):
  * EC2 data directory through the real ``scripts/backup.sh`` and ``scripts/restore.sh``:
    ``memory/jobs.sqlite``, ``memory/conversations.sqlite``, ``index/``, ``input_docs/``.
  * ``checkpoints.sqlite`` when the writer reaches it through a second path, as the
    single-file bind mount in ``docker-compose.prod.yml`` does (known open finding
    ``mr-r3-checkpoint-bind-mount-wal-backup``): recorded as a strict xfail, a release
    blocker for any candidate that relies on checkpoints surviving a restore.
  * PostgreSQL through ``pg_dump`` with an exported snapshot on a loopback throwaway cluster.

Limits: one host, invented rows, no Docker, no Supabase, no Redis. Passing here is not a
production RTO/RPO, not a restore of production data, and not evidence for a specific
release candidate until it is rerun at that candidate's exact SHA.
"""
from __future__ import annotations

import importlib
import os
import sqlite3
import subprocess
import tarfile
from pathlib import Path

import pytest

from tests import _m1_release as m1

pytestmark = pytest.mark.timeout(240)

MARK_A = "m1-marker-A-before-capture"
MARK_B = "m1-marker-B-after-capture"


# --- helpers ------------------------------------------------------------------------------

def _jobs_store(path: Path, monkeypatch):
    monkeypatch.setenv("JOBS_DB_PATH", str(path))
    from app.domains.jobs import jobs_store
    return importlib.reload(jobs_store)


def _conversations(path: Path, monkeypatch):
    monkeypatch.setenv("CONVERSATIONS_DB_PATH", str(path))
    from app.domains.conversation import store
    return importlib.reload(store)


def _write_files(host: m1.DataHost, marker: str) -> None:
    (host.data / "input_docs" / f"{marker}.md").write_text(f"# {marker}\n", encoding="utf-8")
    (host.data / "index" / "index.json").write_text(f'{{"marker": "{marker}"}}', encoding="utf-8")


def _stat_version(p: Path) -> str:
    st = p.stat()
    return f"{st.st_mtime_ns}-{st.st_size}"


# --- (A1) EC2 data directory --------------------------------------------------------------

def test_ec2_data_dir_restore_returns_marker_a_and_drops_marker_b(tmp_path, monkeypatch):
    host = m1.make_data_host(tmp_path)
    jobs_db = host.data / "memory" / "jobs.sqlite"
    conv_db = host.data / "memory" / "conversations.sqlite"
    js = _jobs_store(jobs_db, monkeypatch)
    cs = _conversations(conv_db, monkeypatch)
    (host.data / "memory" / "checkpoints.sqlite").touch()  # required bind-mount file

    js.create_job(MARK_A, "query", status="done", user_id="m1-user-a")
    cs.ensure_conversation(MARK_A, user_id="m1-user-a")
    _write_files(host, MARK_A)
    version_a = _stat_version(host.data / "index" / "index.json")

    res = host.run("backup.sh")
    assert res.returncode == 0, res.stderr
    archive = host.latest_archive()
    sidecar = archive.with_name(archive.name + ".sha256")
    assert sidecar.is_file()
    check = subprocess.run(["sha256sum", "-c", "--status", sidecar.name], cwd=archive.parent,
                           capture_output=True, check=False)
    assert check.returncode == 0, "archive does not match its published checksum"

    # Writes after the capture (marker B). The index file is replaced with new content.
    js.create_job(MARK_B, "query", status="done", user_id="m1-user-a")
    cs.ensure_conversation(MARK_B, user_id="m1-user-a")
    _write_files(host, MARK_B)
    version_b = _stat_version(host.data / "index" / "index.json")

    res = host.run("restore.sh", str(archive), "--yes")
    assert res.returncode == 0, res.stderr

    # 1. Marker A is back, through the application's own readers.
    js = _jobs_store(jobs_db, monkeypatch)
    cs = _conversations(conv_db, monkeypatch)
    assert js.get_job(MARK_A)["status"] == "done"
    assert cs.get_conversation(MARK_A)["user_id"] == "m1-user-a"
    assert (host.data / "input_docs" / f"{MARK_A}.md").is_file()
    assert MARK_A in (host.data / "index" / "index.json").read_text(encoding="utf-8")
    # 2. Marker B is gone (the cutoff is the capture).
    assert js.get_job(MARK_B) is None
    assert cs.get_conversation(MARK_B) is None
    assert not (host.data / "input_docs" / f"{MARK_B}.md").exists()
    # 3. Integrity.
    assert m1.sqlite_integrity(jobs_db) == "ok"
    assert m1.sqlite_integrity(conv_db) == "ok"
    # 4. The cache's index version (`llm_cache.index_version`: mtime_ns-size of index.json)
    #    differs from marker B's, so no answer cached against B's index can match. tar keeps
    #    whole seconds only, so the restored version is not the captured one either: answers
    #    cached before the capture miss too (conservative, a cold cache after a restore).
    restored_version = _stat_version(host.data / "index" / "index.json")
    assert restored_version != version_b
    assert restored_version.split("-")[0] == str(int(version_a.split("-")[0]) // 10**9 * 10**9)
    # 5. Nothing written after the capture was deleted: restore.sh kept it aside.
    asides = list(host.data.parent.glob("data.pre-restore-*"))
    assert len(asides) == 1
    kept = asides[0]
    assert (kept / "input_docs" / f"{MARK_B}.md").is_file()
    assert m1.sqlite_rows(kept / "memory" / "jobs.sqlite",
                          "SELECT count(*) FROM jobs WHERE job_id=?", (MARK_B,))[0][0] == 1
    # 6. The stack was stopped before the swap and started after it (docker shim log).
    calls = host.docker_log.read_text(encoding="utf-8").splitlines()
    assert any(" stop" in c for c in calls) and any(" up -d" in c for c in calls)
    assert [i for i, c in enumerate(calls) if " stop" in c][0] < \
        [i for i, c in enumerate(calls) if " up -d" in c][-1]


def test_ec2_capture_includes_rows_still_in_the_wal_of_the_same_path(tmp_path, monkeypatch):
    """Consistent capture for the stores the backend opens through the bind-mounted
    directory (same path on both sides): a committed row that sits only in the -wal file
    is in the archive."""
    host = m1.make_data_host(tmp_path)
    (host.data / "memory" / "checkpoints.sqlite").touch()
    db = host.data / "memory" / "jobs.sqlite"
    writer = sqlite3.connect(db)
    writer.execute("PRAGMA journal_mode=WAL")
    writer.execute("PRAGMA wal_autocheckpoint=0")
    writer.execute("CREATE TABLE m1_marker (v TEXT)")
    writer.execute("INSERT INTO m1_marker VALUES (?)", (MARK_A,))
    writer.commit()  # committed, still only in the WAL while the writer stays open
    try:
        assert Path(f"{db}-wal").stat().st_size > 0
        res = host.run("backup.sh")
        assert res.returncode == 0, res.stderr
    finally:
        writer.close()
    archive = host.latest_archive()
    with tarfile.open(archive, "r:gz") as t:
        names = t.getnames()
        assert not any(n.endswith(("-wal", "-shm")) for n in names)
        member = t.extractfile("data/memory/jobs.sqlite")
        snap = tmp_path / "snap.sqlite"
        snap.write_bytes(member.read())
    assert m1.sqlite_rows(snap, "SELECT v FROM m1_marker") == [(MARK_A,)]
    assert m1.sqlite_integrity(snap) == "ok"


# --- (A2) pending state after a restore -----------------------------------------------------

def test_job_running_at_capture_is_not_left_running_after_restore(tmp_path, monkeypatch):
    """A job in flight at capture time comes back as `running` with no worker. The
    single-process startup path (`mark_interrupted_jobs`, run by `app.main` at import) must
    turn it into a resumable, non-running state; nothing may report it as live."""
    host = m1.make_data_host(tmp_path)
    (host.data / "memory" / "checkpoints.sqlite").touch()
    jobs_db = host.data / "memory" / "jobs.sqlite"
    js = _jobs_store(jobs_db, monkeypatch)
    js.create_job("m1-inflight", "query", status="running", user_id="m1-user-a")
    js.create_job("m1-finished", "query", status="done", user_id="m1-user-a")
    assert host.run("backup.sh").returncode == 0
    js.update_job("m1-inflight", status="done")  # finished after the capture
    assert host.run("restore.sh", str(host.latest_archive()), "--yes").returncode == 0

    js = _jobs_store(jobs_db, monkeypatch)
    assert js.get_job("m1-inflight")["status"] == "running"  # as captured
    js.mark_interrupted_jobs()  # what the backend does on start
    assert js.get_job("m1-inflight")["status"] == "interrupted"
    assert js.get_job("m1-finished")["status"] == "done"


# --- (A3) checkpoints.sqlite behind a single-file bind mount --------------------------------

@pytest.mark.xfail(strict=True, reason=(
    "M1-RB-01 (open, release blocker for checkpoint-dependent paths; HITL_ENABLED "
    "defaults to on in code, see RG-02): the backend opens "
    "checkpoints.sqlite through the single-file bind mount, so its WAL is not beside the "
    "host path that scripts/backup.sh snapshots. A committed checkpoint can be missing from "
    "the archive; the checkpoint store has no defined cutoff. See "
    ".playbook/known-issues.d/mr-r3-checkpoint-bind-mount-wal-backup.md."))
def test_checkpoint_committed_through_the_bind_mount_path_is_in_the_archive(tmp_path):
    host = m1.make_data_host(tmp_path)
    host_path = host.data / "memory" / "checkpoints.sqlite"
    container_dir = tmp_path / "container_app"
    container_dir.mkdir()
    container_path = container_dir / "checkpoints.sqlite"
    con = sqlite3.connect(host_path)
    con.execute("CREATE TABLE checkpoints (thread_id TEXT, v TEXT)")
    con.commit()
    con.close()
    try:
        os.link(host_path, container_path)  # same inode, second path: the bind mount
    except OSError as exc:
        pytest.skip(f"hard links unavailable here: {exc}")
    # The "backend" commits marker A through its own path and keeps the connection open,
    # as the long-running process does; the row stays in the WAL beside container_path.
    writer = subprocess.Popen(
        ["python3", "-I", "-c",
         "import sqlite3,sys\n"
         "c=sqlite3.connect(sys.argv[1]); c.execute('PRAGMA journal_mode=WAL');"
         "c.execute('PRAGMA wal_autocheckpoint=0');"
         "c.execute('INSERT INTO checkpoints VALUES (?,?)', ('m1-thread', sys.argv[2]));"
         "c.commit(); print('committed', flush=True); sys.stdin.read()",
         str(container_path), MARK_A],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert writer.stdout.readline().strip() == "committed"
        res = host.run("backup.sh")
        assert res.returncode == 0, res.stderr
    finally:
        writer.stdin.close()
        writer.wait(timeout=30)
    with tarfile.open(host.latest_archive(), "r:gz") as t:
        snap = tmp_path / "ckpt.sqlite"
        snap.write_bytes(t.extractfile("data/memory/checkpoints.sqlite").read())
    assert m1.sqlite_rows(snap, "SELECT v FROM checkpoints") == [(MARK_A,)]


# --- (A4) PostgreSQL ------------------------------------------------------------------------

@pytest.fixture()
def pg(tmp_path):
    cluster = m1.start_pg_cluster(tmp_path)
    try:
        yield cluster
    finally:
        cluster.stop()


def test_postgres_snapshot_capture_excludes_a_commit_made_after_the_snapshot(pg, tmp_path):
    """Consistent capture: pg_dump with the snapshot exported by a REPEATABLE READ READ ONLY
    transaction (the method of BE/scripts/pg_restore_drill.py) holds marker A, and does not
    hold marker B even though B commits before pg_dump starts. Restored into a fresh
    database, A is readable, B is not, and the row counts equal the snapshot's."""
    pg.psql("postgres", "CREATE DATABASE m1_src_test")
    pg.psql("postgres", "CREATE DATABASE m1_dst_test")
    pg.psql("m1_dst_test", "DROP SCHEMA public")  # the dump recreates it
    pg.psql("m1_src_test", "CREATE TABLE documents (id text PRIMARY KEY, user_id text NOT NULL,"
                           " title text NOT NULL)")
    pg.psql("m1_src_test", f"INSERT INTO documents VALUES ('{MARK_A}', 'm1-user-a', 'synthetic')")

    holder = subprocess.Popen(
        [pg.tool("psql"), "-X", "-q", "-A", "-t", "-h", "127.0.0.1", "-p", str(pg.port),
         "-U", "postgres", "-d", "m1_src_test"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        holder.stdin.write("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;\n"
                           "SELECT pg_export_snapshot();\n"
                           "SELECT count(*) FROM documents;\n")
        holder.stdin.flush()
        snapshot = holder.stdout.readline().strip()
        count_at_snapshot = int(holder.stdout.readline().strip())
        assert snapshot and count_at_snapshot == 1

        # Marker B commits after the snapshot, before the dump starts.
        pg.psql("m1_src_test", f"INSERT INTO documents VALUES ('{MARK_B}', 'm1-user-a', 'later')")

        dump = tmp_path / "m1.dump"
        res = subprocess.run([pg.tool("pg_dump"), "-h", "127.0.0.1", "-p", str(pg.port),
                              "-U", "postgres", "--format=custom", "--schema=public",
                              f"--snapshot={snapshot}", "-f", str(dump), "m1_src_test"],
                             capture_output=True, text=True, timeout=120, check=False)
        assert res.returncode == 0, res.stderr
    finally:
        holder.stdin.write("COMMIT;\n")
        holder.stdin.close()
        holder.wait(timeout=30)

    assert dump.read_bytes()[:5] == b"PGDMP"
    res = subprocess.run([pg.tool("pg_restore"), "-h", "127.0.0.1", "-p", str(pg.port),
                          "-U", "postgres", "--no-owner", "--no-acl", "--exit-on-error",
                          "--single-transaction", "-d", "m1_dst_test", str(dump)],
                         capture_output=True, text=True, timeout=120, check=False)
    assert res.returncode == 0, res.stderr
    restored = pg.psql("m1_dst_test", "SELECT id FROM documents ORDER BY id").splitlines()
    assert restored == [MARK_A]
    assert len(restored) == count_at_snapshot
    # The source still holds B: the capture never changed it.
    assert pg.psql("m1_src_test", "SELECT count(*) FROM documents") == "2"
