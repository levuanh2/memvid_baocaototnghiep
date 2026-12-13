"""PR-R3-09: scripts/checkpoint_lifecycle.py on synthetic checkpoint DBs.

Every DB here is written by the REAL query graph (tests/_qg_build.py) through the app's own
``sqlite_saver_from_path`` (HardenedJsonPlusSerializer), with HITL on so ReviewGate calls
``interrupt()``. Ground truth for "pending" comes from LangGraph itself (``get_state().next``
and ``app.graphs.hitl.pending_review``), not from the tool's own SQL.

Old threads are made by giving ``langgraph.checkpoint.base.id.uuid6`` a fake clock, so
their checkpoint ids encode a time 40 days ago, exactly as if they had been written then.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import shared.config as shared_config
from langgraph.checkpoint.base import id as lg_id
from langgraph.types import Command

from app.graphs.hitl import pending_review
from app.graphs.sqlite_checkpointer import sqlite_saver_from_path
from scripts import checkpoint_lifecycle as cl
from tests._qg_build import base_env, build, init_state

BE_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = BE_ROOT / "scripts" / "checkpoint_lifecycle.py"
LEGACY_FIXTURE = BE_ROOT / "tests" / "fixtures" / "checkpoints_lg0257_cp2021.sqlite"
SECRET_Q = "CANARY-question-text-7f3a"

PENDING = ("old-pending", "recent-pending")
RESUMED = ("old-done-a", "old-done-b", "recent-done")
PLAIN = ("recent-plain",)         # HITL off: finishes without any interrupt
ALL_THREADS = PENDING + RESUMED + PLAIN
OLD = {"old-pending", "old-done-a", "old-done-b"}


@pytest.fixture(autouse=True)
def _reload_config_after_test():
    """base_env() caches settings; re-read the restored env so no flag leaks to other tests."""
    yield
    shared_config.reload()


def _h(tid: str) -> str:
    return hashlib.sha256(tid.encode()).hexdigest()[:12]


def _dir_state(d: Path) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(d.iterdir()) if p.is_file()}


def _run(capsys, *argv: str) -> tuple[int, dict]:
    code = cl.main([str(a) for a in argv])
    out = capsys.readouterr().out
    return code, json.loads(out)


def _db_path(graph) -> Path:
    return Path(graph.checkpointer.conn.execute("PRAGMA database_list").fetchone()[2])


def _write_threads(mp, *, data_dir: Path | None = None, old_days: int = 40):
    """Write ALL_THREADS with the real graph. Returns (hitl_graph, db_path)."""
    base_env(mp, HITL_ENABLED="1")
    g, _ = build() if data_dir is None else build(data_dir=data_dir)
    db = _db_path(g)

    def ask(tid: str, resume: bool) -> None:
        cfg = {"configurable": {"thread_id": tid}}
        g.invoke(init_state(f"{SECRET_Q} {tid}", job_id=tid), config=cfg)
        if resume:
            g.invoke(Command(resume={"action": "approve"}), config=cfg)

    past = datetime.now(timezone.utc) - timedelta(days=old_days)
    clock = {"ns": int(past.timestamp() * 1e9)}

    def fake_time_ns() -> int:
        clock["ns"] += 1_000_000
        return clock["ns"]

    with pytest.MonkeyPatch.context() as old:
        old.setattr(lg_id, "_last_v6_timestamp", None)
        old.setattr(lg_id, "time", types.SimpleNamespace(time_ns=fake_time_ns))
        ask("old-pending", resume=False)
        ask("old-done-a", resume=True)
        ask("old-done-b", resume=True)
    ask("recent-pending", resume=False)
    ask("recent-done", resume=True)

    base_env(mp, HITL_ENABLED="0")
    plain, _ = build(data_dir=db.parent)
    plain.invoke(init_state(f"{SECRET_Q} recent-plain", job_id="recent-plain"),
                 config={"configurable": {"thread_id": "recent-plain"}})
    plain.checkpointer.conn.close()
    base_env(mp, HITL_ENABLED="1")
    return g, db


@pytest.fixture(scope="module")
def synthetic(tmp_path_factory):
    """A quiesced checkpoint DB (writer closed, WAL checkpointed) plus LangGraph's own truth."""
    with pytest.MonkeyPatch.context() as mp:
        g, db = _write_threads(mp)
        truth = {tid: bool(g.get_state({"configurable": {"thread_id": tid}}).next) for tid in ALL_THREADS}
        g.checkpointer.conn.close()
    shared_config.reload()
    assert not Path(f"{db}-wal").exists() or Path(f"{db}-wal").stat().st_size == 0
    master = tmp_path_factory.mktemp("ckpt-master") / "master.sqlite"
    shutil.copyfile(db, master)
    return master, truth


@pytest.fixture()
def copy_db(synthetic, tmp_path):
    master, _ = synthetic
    d = tmp_path / "copy"
    d.mkdir()
    dst = d / "checkpoints-copy.sqlite"
    shutil.copyfile(master, dst)
    return dst


def test_langgraph_truth_matches_the_scenario(synthetic):
    _, truth = synthetic
    assert {t for t, paused in truth.items() if paused} == set(PENDING)


def test_pending_vs_historical_classification(synthetic, copy_db, capsys):
    _, truth = synthetic
    code, rep = _run(capsys, "inspect", copy_db, "--show-threads")
    assert code == 0, rep
    assert rep["integrity"]["ok"] is True
    assert rep["input"]["open_mode"] == "immutable"
    assert rep["input"]["wal"]["latest_wal_state_visible"] is None
    th = rep["threads"]
    assert th["thread_count"] == len(ALL_THREADS)
    assert th["pending_interrupt"] == 2
    assert th["historical"] == 4
    cats = {r["thread_sha256_12"]: r["category"] for r in rep["dry_run_plan"]["threads"]}
    for tid, paused in truth.items():
        assert (cats[_h(tid)] == "pending_interrupt_keep") is paused, tid
    # The resumed threads still hold an __interrupt__ write on an older checkpoint: the tool
    # must not count them as pending (round-2 finding, re-checked on langgraph 1.x).
    conn = sqlite3.connect(f"file:{copy_db}?mode=ro&immutable=1", uri=True)
    resumed_with_old_interrupt = {r[0] for r in conn.execute(
        "SELECT DISTINCT thread_id FROM writes WHERE channel = '__interrupt__'")}
    conn.close()
    assert set(RESUMED) <= resumed_with_old_interrupt


def test_dry_run_deletes_nothing_and_plans_by_policy(copy_db, capsys):
    before = _dir_state(copy_db.parent)
    mtime = copy_db.stat().st_mtime_ns
    code, rep = _run(capsys, "inspect", copy_db, "--show-threads", "--keep-last", "1",
                     "--older-than-days", "7")
    assert code == 0
    assert _dir_state(copy_db.parent) == before          # no byte changed, no sidecar created
    assert copy_db.stat().st_mtime_ns == mtime
    assert rep["input_unchanged"] is True
    plan = rep["dry_run_plan"]
    assert plan["deleted_anything"] is False
    cats = {r["thread_sha256_12"]: r["category"] for r in plan["threads"]}
    assert cats[_h("old-pending")] == "pending_interrupt_keep"     # old but pending: kept
    assert cats[_h("old-done-a")] == cats[_h("old-done-b")] == "expired_delete_thread"
    assert cats[_h("recent-done")] == cats[_h("recent-plain")] == "recent_keep_last"
    w = plan["would"]
    assert w["threads_deleted_whole"] == 2
    assert w["checkpoints_would_delete"] > 0 and w["writes_would_delete"] > 0
    assert w["checkpoints_would_keep"] + w["checkpoints_would_delete"] == w["checkpoints_total"]
    # The DB still holds every row afterwards.
    conn = sqlite3.connect(f"file:{copy_db}?mode=ro&immutable=1", uri=True)
    assert conn.execute("SELECT count(*) FROM checkpoints").fetchone()[0] == w["checkpoints_total"]
    conn.close()


def test_report_never_contains_payload_text_or_raw_thread_ids(copy_db, capsys):
    code = cl.main(["simulate", str(copy_db), "--show-threads"])
    out = capsys.readouterr().out
    assert code == 0
    assert SECRET_Q not in out
    for tid in ALL_THREADS:
        assert f'"{tid}"' not in out


def test_simulate_reports_sizes_and_leaves_no_files(copy_db, capsys, tmp_path):
    before = _dir_state(copy_db.parent)
    code, rep = _run(capsys, "simulate", copy_db)
    assert code == 0, rep
    sim = rep["vacuum_simulation"]
    assert sim["verification_problems"] == []
    assert sim["output_integrity_ok"] is True
    assert sim["size_after_retention_and_vacuum"] < sim["size_before"]
    assert sim["size_after_vacuum_into"] <= sim["size_before"]
    assert _dir_state(copy_db.parent) == before
    assert rep["input_unchanged"] is True


def test_apply_writes_only_a_new_verified_file(copy_db, capsys, tmp_path, monkeypatch):
    out = tmp_path / "out" / "compacted.sqlite"
    out.parent.mkdir()
    before = _dir_state(copy_db.parent)
    code, rep = _run(capsys, "apply", copy_db, "--output", out)
    assert code == 0, rep
    assert _dir_state(copy_db.parent) == before          # input sha256 unchanged, nothing added
    assert rep["input_unchanged"] is True
    ap = rep["apply"]
    assert ap["ok"] is True and ap["verification_problems"] == []
    assert ap["output_threads"]["pending_interrupt"] == 2
    assert ap["output_threads"]["thread_count"] == 4     # two expired threads gone
    assert out.stat().st_size == ap["size_after"] < ap["size_before"]

    # The compacted file still works with the app's checkpointer: pending reviews resume.
    base_env(monkeypatch, HITL_ENABLED="1")
    g, _ = build(checkpointer_factory=lambda _p: sqlite_saver_from_path(out))
    try:
        for tid in PENDING:
            review = pending_review(g, tid)
            assert review and review["type"] == "review"
        final = g.invoke(Command(resume={"action": "approve"}),
                         config={"configurable": {"thread_id": "recent-pending"}})
        assert final["payload"]["answer"] == "generated answer"
        assert pending_review(g, "recent-done") is None
        assert g.get_state({"configurable": {"thread_id": "recent-done"}}).values["payload"]["answer"]
        assert not g.get_state({"configurable": {"thread_id": "old-done-a"}}).values
    finally:
        g.checkpointer.conn.close()
    assert _dir_state(copy_db.parent) == before


@pytest.mark.parametrize("bad_output", ["same", "sidecar", "exists"])
def test_apply_refuses_bad_output(copy_db, capsys, bad_output):
    target = {"same": copy_db, "sidecar": Path(f"{copy_db}-wal"),
              "exists": copy_db.parent / "already.sqlite"}[bad_output]
    if bad_output == "exists":
        target.write_bytes(b"x")
    before = _dir_state(copy_db.parent)
    code, rep = _run(capsys, "apply", copy_db, "--output", target)
    assert code == cl.EXIT_REFUSED, rep
    assert "refused" in rep
    assert _dir_state(copy_db.parent) == before


@pytest.mark.parametrize("prod", [
    "/app/checkpoints.sqlite",
    "/app/memory/checkpoints.sqlite",
    "/opt/memvid/data/memory/checkpoints.sqlite",
    "/opt/memvid/backups/anything.sqlite",
])
@pytest.mark.parametrize("role", ["input", "output"])
def test_refuses_production_paths(copy_db, capsys, prod, role, tmp_path):
    if role == "input":
        code, rep = _run(capsys, "apply", prod, "--output", tmp_path / "o.sqlite")
    else:
        code, rep = _run(capsys, "apply", copy_db, "--output", prod)
    assert code == cl.EXIT_REFUSED
    assert "production" in rep["refused"]
    assert not (tmp_path / "o.sqlite").exists()


def test_refuses_app_default_path_and_links_to_it(synthetic, capsys, tmp_path, monkeypatch):
    master, _ = synthetic
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    default = data_dir / "checkpoints.sqlite"
    shutil.copyfile(master, default)
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    link = tmp_path / "innocent.sqlite"
    link.symlink_to(default)
    hard = tmp_path / "hard.sqlite"
    os.link(default, hard)
    before = _dir_state(data_dir)
    for cmd in ("inspect", "simulate"):
        for path in (default, link, hard):
            code, rep = _run(capsys, cmd, path)
            assert code == cl.EXIT_REFUSED, (cmd, path, rep)
            assert "default checkpointer path" in rep["refused"]
    code, rep = _run(capsys, "apply", tmp_path / "x.sqlite", "--output", default)
    assert code == cl.EXIT_REFUSED
    assert _dir_state(data_dir) == before


def test_integrity_check_fails_on_corrupted_copy(copy_db, capsys, tmp_path):
    page = 4096
    raw = bytearray(copy_db.read_bytes())
    assert len(raw) > 8 * page
    for pg in (2, 3, 5):
        raw[pg * page + 8: pg * page + 200] = os.urandom(192)
    copy_db.write_bytes(bytes(raw))
    before = _dir_state(copy_db.parent)
    code, rep = _run(capsys, "inspect", copy_db)
    assert code == cl.EXIT_ERROR
    assert rep["integrity"]["ok"] is False
    assert "dry_run_plan" not in rep
    out = tmp_path / "never.sqlite"
    code, rep = _run(capsys, "apply", copy_db, "--output", out)
    assert code == cl.EXIT_ERROR and rep["integrity"]["ok"] is False
    assert not out.exists()
    assert _dir_state(copy_db.parent) == before


def test_not_a_database_is_an_integrity_failure(tmp_path, capsys):
    junk = tmp_path / "junk.sqlite"
    junk.write_bytes(os.urandom(8192))
    code, rep = _run(capsys, "inspect", junk)
    assert code == cl.EXIT_ERROR
    assert rep["integrity"]["ok"] is False


@pytest.fixture()
def wal_copy(tmp_path):
    """Copy a DB whose writer is still open and idle, so its rows live in the -wal file."""
    data_dir = tmp_path / "live"
    data_dir.mkdir()
    with pytest.MonkeyPatch.context() as mp:
        g, db = _write_threads(mp, data_dir=data_dir)
        wal = Path(f"{db}-wal")
        assert wal.stat().st_size > 0            # still un-checkpointed
        d = tmp_path / "walcopy"
        d.mkdir()
        dst = d / "copy.sqlite"
        shutil.copyfile(db, dst)
        shutil.copyfile(wal, Path(f"{dst}-wal"))
        main_only = tmp_path / "mainonly"
        main_only.mkdir()
        shutil.copyfile(db, main_only / "copy.sqlite")
        g.checkpointer.conn.close()
    shared_config.reload()
    return dst, main_only / "copy.sqlite"


def test_wal_copy_is_read_through_a_private_snapshot(wal_copy, capsys, tmp_path):
    dst, _ = wal_copy
    before = _dir_state(dst.parent)
    code, rep = _run(capsys, "inspect", dst)
    assert code == 0, rep
    assert rep["input"]["open_mode"] == "snapshot"
    assert rep["input"]["wal"]["included"] is True
    assert rep["input"]["wal"]["latest_wal_state_visible"] is True
    assert rep["threads"]["pending_interrupt"] == 2
    assert rep["threads"]["thread_count"] == len(ALL_THREADS)
    assert _dir_state(dst.parent) == before            # no -shm created beside the copy
    assert not Path(f"{dst}-shm").exists()

    out = tmp_path / "from-wal.sqlite"
    code, rep = _run(capsys, "apply", dst, "--output", out)
    assert code == 0, rep
    assert rep["apply"]["output_threads"]["pending_interrupt"] == 2
    assert _dir_state(dst.parent) == before

    bk = tmp_path / "bk.sqlite"
    code, rep = _run(capsys, "backup", dst, "--output", bk)
    assert code == 0, rep
    assert rep["backup"]["includes_wal_frames"] is True
    assert rep["backup"]["integrity"]["ok"] is True
    assert rep["backup"]["checkpoint_rows"] > 0
    assert rep["backup"]["header_journal_mode"] == "rollback"
    assert not Path(f"{bk}-wal").exists()
    assert _dir_state(dst.parent) == before


def test_immutable_open_never_claims_wal_state(wal_copy, capsys, tmp_path):
    dst, _ = wal_copy
    before = _dir_state(dst.parent)
    code, rep = _run(capsys, "inspect", dst, "--immutable")
    assert rep["input"]["open_mode"] == "immutable"
    assert rep["input"]["wal"]["included"] is False
    assert rep["input"]["wal"]["latest_wal_state_visible"] is False
    assert "NOT latest" in rep["input"]["wal"]["freshness"]
    assert any("not the latest WAL state" in n for n in rep["input"]["notes"])
    # Here every row is still in the -wal, so the main file alone is not even a valid
    # checkpoint DB yet; either way the tool must not report the WAL rows.
    assert rep.get("threads", {}).get("thread_count", 0) < len(ALL_THREADS)
    code, rep = _run(capsys, "apply", dst, "--immutable", "--output", tmp_path / "o.sqlite")
    assert code in (cl.EXIT_REFUSED, cl.EXIT_ERROR)
    assert not (tmp_path / "o.sqlite").exists()
    assert _dir_state(dst.parent) == before
    # backup refuses the same combination (review P2-1, PR #304).
    code, rep = _run(capsys, "backup", dst, "--immutable", "--output", tmp_path / "b.sqlite")
    assert code == cl.EXIT_REFUSED
    assert not (tmp_path / "b.sqlite").exists()
    assert _dir_state(dst.parent) == before


@pytest.mark.parametrize("rel", ["checkpoints.sqlite", "memory/checkpoints.sqlite"])
def test_refuses_data_dir_layout_paths(rel, tmp_path, monkeypatch):
    target = tmp_path / "data" / rel
    target.parent.mkdir(parents=True)
    target.write_bytes(b"")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    assert cl.production_reason(target)
    link = tmp_path / "link.sqlite"
    os.link(target, link)
    assert cl.production_reason(link)


def test_main_file_copy_without_wal_misses_committed_rows(wal_copy, capsys):
    """Why the runbook forbids copying only checkpoints.sqlite from a live stack."""
    dst, main_only = wal_copy
    _, with_wal = _run(capsys, "inspect", dst)
    code, alone = _run(capsys, "inspect", main_only)
    assert with_wal["threads"]["thread_count"] == len(ALL_THREADS)
    assert alone.get("threads", {}).get("thread_count", 0) < len(ALL_THREADS)


def test_input_changing_during_snapshot_is_refused(wal_copy, capsys, monkeypatch):
    dst, _ = wal_copy
    real_copy = shutil.copyfile
    calls = {"n": 0}

    def copy_then_grow(src, target, *a, **k):
        r = real_copy(src, target, *a, **k)
        calls["n"] += 1
        if calls["n"] == 2:                      # a "writer" appends to the -wal mid-copy
            with open(f"{dst}-wal", "ab") as f:
                f.write(b"\0" * 4096)
        return r

    monkeypatch.setattr(cl.shutil, "copyfile", copy_then_grow)
    code, rep = _run(capsys, "inspect", dst)
    assert code == cl.EXIT_REFUSED
    assert "not a quiesced copy" in rep["refused"]


def test_legacy_langgraph_02_fixture_copy(tmp_path, capsys):
    dst = tmp_path / "legacy.sqlite"
    shutil.copyfile(LEGACY_FIXTURE, dst)
    code, rep = _run(capsys, "simulate", dst, "--now", "2030-01-01T00:00:00Z")
    assert code == 0, rep
    assert rep["schema"]["writes_has_task_path"] is False
    assert rep["threads"]["pending_interrupt"] == 1
    assert rep["dry_run_plan"]["would"]["checkpoints_would_delete"] == 0   # pending: kept far past cutoff
    assert hashlib.sha256(dst.read_bytes()).digest() == hashlib.sha256(LEGACY_FIXTURE.read_bytes()).digest()


def test_rejects_bad_policy_values(copy_db, capsys):
    for flag in (["--keep-last", "0"], ["--older-than-days", "0"]):
        code, rep = _run(capsys, "inspect", copy_db, *flag)
        assert code == cl.EXIT_ERROR
        assert rep["errors"]


def test_cli_runs_as_a_plain_script(copy_db):
    proc = subprocess.run([sys.executable, str(SCRIPT), "inspect", str(copy_db)],
                          capture_output=True, text=True, timeout=60, cwd=str(BE_ROOT))
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["threads"]["pending_interrupt"] == 2


_WRITER = r"""
import os, sqlite3, sys
db, other = sys.argv[1], sys.argv[2]
w = sqlite3.connect(db)
w.execute("PRAGMA journal_mode=WAL")
w.execute("CREATE TABLE t(x)")
w.commit()
w.execute("PRAGMA wal_checkpoint(TRUNCATE)")
os.link(db, other)          # same inode under a second path, like the single-file bind mount
w.executemany("INSERT INTO t VALUES (?)", [(i,) for i in range(50)])
w.commit()                  # these rows now live only in <db>-wal
print("ready", flush=True)
sys.stdin.readline()
w.close()                   # clean close checkpoints the WAL into the shared main file
"""


def test_second_path_to_the_live_file_misses_the_writers_wal(tmp_path):
    """Evidence for the runbook: docker-compose.prod.yml bind-mounts the single file
    checkpoints.sqlite, so the backend's -wal sits in the container, not beside the host
    path. A reader on the other path (host-side backup API) sees a stale DB until the
    writer closes cleanly."""
    (tmp_path / "container").mkdir()
    (tmp_path / "host").mkdir()
    db = tmp_path / "container" / "checkpoints.sqlite"
    other = tmp_path / "host" / "checkpoints.sqlite"
    proc = subprocess.Popen([sys.executable, "-c", _WRITER, str(db), str(other)],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert proc.stdout.readline().strip() == "ready"
        src = sqlite3.connect(str(other))
        dst = sqlite3.connect(str(tmp_path / "host-backup.sqlite"))
        src.backup(dst)
        stale = dst.execute("SELECT count(*) FROM t").fetchone()[0]
        src.close()
        dst.close()
    finally:
        proc.communicate("go\n", timeout=30)
    assert stale == 0                                    # committed rows missed
    after = sqlite3.connect(f"file:{other}?mode=ro&immutable=1", uri=True)
    assert after.execute("SELECT count(*) FROM t").fetchone()[0] == 50   # after clean close
    after.close()
