"""Tests for scripts/checkpoint_lifecycle_report.py (read-only dry-run tool).

Covers:
1. Synthetic checkpoint DB built with real LangGraph SqliteSaver + StateGraph
   (completed threads, resumed-and-completed thread, pending-interrupt thread,
   old vs recent UUIDv6 checkpoints, WAL presence, freelist pages, and
   V93-SEC-3 constructor / private payload strings).
2. Exact CLI output structure, counts, distribution, PRAGMAs, WAL stats, and
   --plan dry-run retention counts.
3. Strict read-only invariant: file mtime_ns and SHA-256 hash unchanged after
   execution (both DB and WAL sidecar).
4. Zero payload text leakage and zero unsafe deserialization.
5. Real-schema fixture tests/fixtures/checkpoints_lg0257_cp2021.sqlite copied to
   tmp_path (never mutated), verifying pending interrupt preservation even far
   past retention cutoff.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TypedDict

import pytest

from scripts.checkpoint_lifecycle_report import (
    _parse_checkpoint_timestamp,
    analyze_checkpoints,
    main as report_main,
)

BE_ROOT = Path(__file__).resolve().parents[1]
FIXTURE_DB = BE_ROOT / "tests" / "fixtures" / "checkpoints_lg0257_cp2021.sqlite"
_GREGORIAN_EPOCH = datetime(1582, 10, 15, tzinfo=timezone.utc)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _make_uuidv6(ts: datetime, seq: int = 0) -> str:
    """Construct a valid RFC 9562 UUIDv6 for deterministic timestamp tests."""
    ts_utc = ts.astimezone(timezone.utc)
    ts_100ns = int(round((ts_utc - _GREGORIAN_EPOCH).total_seconds() * 10_000_000))
    time_high = (ts_100ns >> 28) & 0xFFFFFFFF
    time_mid = (ts_100ns >> 12) & 0xFFFF
    time_low = ts_100ns & 0x0FFF
    ver_and_low = 0x6000 | time_low
    clock_seq = 0x8000 | (seq & 0x3FFF)
    node = 0x010203040506 + seq
    raw = (
        (time_high << 96)
        | (time_mid << 80)
        | (ver_and_low << 64)
        | (clock_seq << 48)
        | node
    )
    return str(uuid.UUID(int=raw))


def _rewrite_thread_timestamps(
    conn: sqlite3.Connection,
    thread_id: str,
    base_dt: datetime,
) -> None:
    """Replace checkpoint_id/parent_checkpoint_id on a synthetic thread with backdated UUIDv6 IDs."""
    rows = conn.execute(
        "SELECT checkpoint_ns, checkpoint_id, parent_checkpoint_id "
        "FROM checkpoints WHERE thread_id = ? ORDER BY checkpoint_id ASC",
        (thread_id,),
    ).fetchall()
    mapping: dict[str, str] = {}
    for idx, (_ns, cid, _parent) in enumerate(rows):
        mapping[cid] = _make_uuidv6(base_dt + timedelta(seconds=idx), seq=idx + 1)

    for ns, old_cid, old_parent in rows:
        new_cid = mapping[old_cid]
        new_parent = mapping.get(old_parent) if old_parent else None
        conn.execute(
            "UPDATE checkpoints SET checkpoint_id = ?, parent_checkpoint_id = ? "
            "WHERE thread_id = ? AND checkpoint_ns = ? AND checkpoint_id = ?",
            (new_cid, new_parent, thread_id, ns, old_cid),
        )
        conn.execute(
            "UPDATE writes SET checkpoint_id = ? "
            "WHERE thread_id = ? AND checkpoint_ns = ? AND checkpoint_id = ?",
            (new_cid, thread_id, ns, old_cid),
        )


def _build_synthetic_db(tmp_path: Path, now: datetime) -> tuple[Path, list[str]]:
    """Create a synthetic checkpoint DB via real LangGraph SqliteSaver if available."""
    db_path = tmp_path / "checkpoints.sqlite"
    secrets = [
        "SECRET_QUESTION_ALPHA_9911",
        "SECRET_CONTEXT_BETA_7722",
        "SECRET_PAUSED_REVIEW_3344",
        "SECRET_RESUMED_ANSWER_5566",
        "CRAFTED_PAYLOAD_MARKER_8800",
    ]

    try:
        from app.graphs.sqlite_checkpointer import sqlite_saver_from_path
        from langgraph.graph import END, StateGraph
        from langgraph.types import Command, interrupt
        have_langgraph = True
    except ImportError:
        have_langgraph = False

    if have_langgraph:
        class S(TypedDict, total=False):
            q: str
            ctx: str
            ans: str

        def step_retrieve(state: dict) -> dict:
            return {"ctx": f"{secrets[1]}::{state.get('q', '')}"}

        def step_answer(state: dict) -> dict:
            return {"ans": f"done::{state.get('ctx', '')}"}

        def step_review(state: dict) -> dict:
            decision = interrupt({"secret_review": secrets[2]})
            return {"ans": f"{secrets[3]}::{decision}"}

        # Plain completed workflow (no HITL interrupt) -> 2 nodes + start = 3 checkpoints/thread
        g_plain = StateGraph(S)
        g_plain.add_node("retrieve", step_retrieve)
        g_plain.add_node("answer", step_answer)
        g_plain.set_entry_point("retrieve")
        g_plain.add_edge("retrieve", "answer")
        g_plain.add_edge("answer", END)

        # HITL workflow -> pauses on review unless resumed
        g_hitl = StateGraph(S)
        g_hitl.add_node("retrieve", step_retrieve)
        g_hitl.add_node("review", step_review)
        g_hitl.set_entry_point("retrieve")
        g_hitl.add_edge("retrieve", "review")
        g_hitl.add_edge("review", END)

        saver = sqlite_saver_from_path(db_path)
        try:
            plain_app = g_plain.compile(checkpointer=saver)
            hitl_app = g_hitl.compile(checkpointer=saver)

            plain_app.invoke(
                {"q": f"{secrets[0]}_recent"},
                config={"configurable": {"thread_id": "thread-recent-completed"}},
            )
            plain_app.invoke(
                {"q": f"{secrets[0]}_old"},
                config={"configurable": {"thread_id": "thread-old-completed"}},
            )
            resumed_cfg = {"configurable": {"thread_id": "thread-old-resumed"}}
            hitl_app.invoke({"q": f"{secrets[0]}_resumed"}, config=resumed_cfg)
            hitl_app.invoke(Command(resume="approved"), config=resumed_cfg)
            hitl_app.invoke(
                {"q": f"{secrets[0]}_paused"},
                config={"configurable": {"thread_id": "thread-old-pending-interrupt"}},
            )
            plain_app.invoke(
                {"q": "ephemeral_freelist_seed_" + ("X" * 4096)},
                config={"configurable": {"thread_id": "thread-ephemeral-deleted"}},
            )
        finally:
            saver.conn.close()
    else:
        # Manual schema fallback mirroring SqliteSaver (checkpoints + writes tables)
        init_conn = sqlite3.connect(str(db_path))
        try:
            init_conn.execute(
                "CREATE TABLE checkpoints (thread_id TEXT NOT NULL, checkpoint_ns TEXT NOT NULL DEFAULT '', "
                "checkpoint_id TEXT NOT NULL, parent_checkpoint_id TEXT, type TEXT, checkpoint BLOB, metadata BLOB, "
                "PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id))"
            )
            init_conn.execute(
                "CREATE TABLE writes (thread_id TEXT NOT NULL, checkpoint_ns TEXT NOT NULL DEFAULT '', "
                "checkpoint_id TEXT NOT NULL, task_id TEXT NOT NULL, idx INTEGER NOT NULL, channel TEXT NOT NULL, "
                "type TEXT, value BLOB, PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx))"
            )
            for tid, n_steps in (
                ("thread-recent-completed", 3),
                ("thread-old-completed", 3),
                ("thread-old-resumed", 4),
                ("thread-old-pending-interrupt", 3),
                ("thread-ephemeral-deleted", 2),
            ):
                prev = None
                for i in range(n_steps):
                    cid = _make_uuidv6(now - timedelta(minutes=10 - i), seq=i + 1)
                    payload = f"{secrets[1]}:{tid}:{i}".encode("utf-8") + (b"X" * (4096 if "ephemeral" in tid else 16))
                    md = f'{{"q":"{secrets[0]}"}}'.encode("utf-8")
                    init_conn.execute(
                        "INSERT INTO checkpoints VALUES (?, '', ?, ?, 'msgpack', ?, ?)",
                        (tid, cid, prev, payload, md),
                    )
                    if tid in ("thread-old-resumed", "thread-old-pending-interrupt") and i == 2:
                        init_conn.execute(
                            "INSERT INTO writes (thread_id, checkpoint_ns, checkpoint_id, task_id, idx, channel, type, value) VALUES (?, '', ?, 'task-int', -3, '__interrupt__', 'msgpack', ?)",
                            (tid, cid, secrets[2].encode("utf-8")),
                        )
                    prev = cid
            init_conn.commit()
        finally:
            init_conn.close()

    # Post-seed timestamp setup + freelist generation + uncheckpointed WAL frame.
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        _rewrite_thread_timestamps(conn, "thread-recent-completed", now - timedelta(days=2))
        _rewrite_thread_timestamps(conn, "thread-old-completed", now - timedelta(days=20))
        _rewrite_thread_timestamps(conn, "thread-old-resumed", now - timedelta(days=25))
        _rewrite_thread_timestamps(conn, "thread-old-pending-interrupt", now - timedelta(days=40))

        # Inject a V93-SEC-3 constructor JSON row directly into an old completed thread
        # to guarantee unsafe payloads are neither executed nor leaked.
        crafted_blob = json.dumps(
            {
                "lc": 2,
                "type": "constructor",
                "id": ["os", "getcwd"],
                "marker": secrets[4],
            }
        ).encode("utf-8")
        conn.execute(
            "UPDATE checkpoints SET type='json', checkpoint=? WHERE thread_id='thread-old-completed'",
            (crafted_blob,),
        )

        # Delete ephemeral thread without VACUUM -> leaves freelist pages.
        conn.execute("DELETE FROM checkpoints WHERE thread_id='thread-ephemeral-deleted'")
        conn.execute("DELETE FROM writes WHERE thread_id='thread-ephemeral-deleted'")
        conn.commit()
    finally:
        conn.close()

    return db_path, secrets


def test_uuidv6_and_uuidv7_timestamp_parsing():
    target = datetime(2026, 6, 15, 12, 30, 45, tzinfo=timezone.utc)
    u6 = _make_uuidv6(target)
    dt6, kind6 = _parse_checkpoint_timestamp(u6)
    assert kind6 == "uuidv6"
    assert dt6 is not None
    assert abs((dt6 - target).total_seconds()) < 1e-4

    # UUIDv7: top 48 bits = Unix milliseconds, bits 79..76 = version 7, bits 63..62 = RFC 4122 variant (0b10)
    ms = int(target.timestamp() * 1000)
    raw7 = (ms << 80) | (0x7 << 76) | (0x2 << 62) | 0x12345
    dt7, kind7 = _parse_checkpoint_timestamp(str(uuid.UUID(int=raw7)))
    assert kind7 == "uuidv7"
    assert dt7 is not None
    assert abs((dt7 - target).total_seconds()) < 1e-2

    dt_bad, kind_bad = _parse_checkpoint_timestamp("not-a-uuid")
    assert dt_bad is None
    assert kind_bad == "unparseable"


def test_synthetic_db_report_counts_wal_freelist_immutability_and_no_payload_leak(tmp_path):
    now = datetime(2026, 12, 11, 12, 0, 0, tzinfo=timezone.utc)
    db_path, secrets = _build_synthetic_db(tmp_path, now)
    wal_path = Path(f"{db_path}-wal")

    # Simulate an active backend keeping a WAL writer connection open with uncheckpointed frames
    # (in SQLite, closing the last connection auto-checkpoints & removes -wal).
    wal_holder = sqlite3.connect(str(db_path))
    try:
        wal_holder.execute("PRAGMA journal_mode=WAL")
        wal_holder.execute("PRAGMA wal_autocheckpoint=0")
        wal_holder.execute(
            "INSERT INTO writes (thread_id, checkpoint_ns, checkpoint_id, task_id, idx, channel, type, value) VALUES ('thread-recent-completed', '', 'dummy-wal-cid', 't-wal', 99, 'status', 'msgpack', X'80')"
        )
        wal_holder.commit()

        pre_db_hash = _sha256(db_path)
        pre_db_mtime = db_path.stat().st_mtime_ns
        pre_wal_hash = _sha256(wal_path) if wal_path.is_file() else None
        pre_wal_mtime = wal_path.stat().st_mtime_ns if wal_path.is_file() else None

        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "scripts.checkpoint_lifecycle_report",
                str(db_path),
                "--plan",
                "--keep-latest-days",
                "7",
                "--delete-after-days",
                "7",
                "--now",
                now.isoformat(),
            ],
            cwd=str(BE_ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        payload_text = proc.stdout
        data = json.loads(payload_text)

        # Read-only immutability on DB + WAL sidecar
        assert db_path.stat().st_mtime_ns == pre_db_mtime
        assert _sha256(db_path) == pre_db_hash
        assert pre_wal_hash is not None
        assert wal_path.stat().st_mtime_ns == pre_wal_mtime
        assert _sha256(wal_path) == pre_wal_hash
    finally:
        wal_holder.close()

    # Zero private payload content or thread IDs in output
    for s in secrets:
        assert s not in payload_text
    for tid in (
        "thread-recent-completed",
        "thread-old-completed",
        "thread-old-resumed",
        "thread-old-pending-interrupt",
    ):
        assert tid not in payload_text

    assert data["read_only"] is True
    assert data["deserialized_payloads"] is False
    assert data["database"]["pragmas"]["page_size"] > 0
    assert data["database"]["pragmas"]["page_count"] > 0
    assert data["database"]["pragmas"]["freelist_count"] >= 1
    assert data["database"]["wal"]["present"] is True
    assert data["database"]["wal"]["size_bytes"] > 0

    # Counts:
    # 4 threads total:
    #   - thread-old-pending-interrupt -> pending_interrupt_threads = 1
    #   - thread-recent-completed, thread-old-completed, thread-old-resumed -> completed_threads = 3
    threads = data["threads"]
    assert threads["thread_count"] == 4
    assert threads["pending_interrupt_threads"] == 1
    assert threads["completed_threads"] == 3
    # Resumed thread still keeps an __interrupt__ row in parent writes, alongside active interrupt thread
    assert threads["threads_with_historical_interrupt_writes"] == 2
    assert threads["unknown_age_threads"] == 0

    # Plan assertions:
    # - 1 pending interrupt thread MUST be preserved even at 40 days old
    # - 2 expired completed threads (20d, 25d > 7d) -> would_delete
    # - 1 recent completed thread (2d <= 7d) -> latest checkpoint preserved, intermediate compacted
    plan = data["plan"]
    assert plan["read_only"] is True
    assert plan["vacuum_executed"] is False
    assert plan["would_preserve"]["pending_interrupt_threads"] == 1
    assert plan["would_preserve"]["recent_completed_threads"] == 1
    assert plan["would_preserve"]["recent_completed_latest_checkpoints"] == 1
    assert plan["would_delete"]["expired_completed_threads"] == 2
    assert plan["would_delete"]["expired_completed_checkpoints"] > 0
    assert plan["would_delete"]["recent_completed_intermediate_checkpoints"] > 0


def test_real_schema_fixture_copied_is_read_only_and_preserves_pending_interrupt(tmp_path):
    assert FIXTURE_DB.is_file(), f"Missing fixture: {FIXTURE_DB}"
    copied = tmp_path / "checkpoints_lg0257_cp2021.sqlite"
    shutil.copyfile(FIXTURE_DB, copied)

    pre_hash = _sha256(copied)
    pre_mtime = copied.stat().st_mtime_ns
    orig_hash = _sha256(FIXTURE_DB)
    orig_mtime = FIXTURE_DB.stat().st_mtime_ns

    # Run far in the future (1000 days after fixture creation) — pending interrupt must NEVER be deleted
    future_now = datetime(2030, 1, 1, tzinfo=timezone.utc)
    data = analyze_checkpoints(
        copied,
        now=future_now,
        include_plan=True,
        keep_latest_days=7,
        delete_after_days=7,
    )
    serialized = json.dumps(data, ensure_ascii=False)

    assert copied.stat().st_mtime_ns == pre_mtime
    assert _sha256(copied) == pre_hash
    assert FIXTURE_DB.stat().st_mtime_ns == orig_mtime
    assert _sha256(FIXTURE_DB) == orig_hash

    assert data["threads"]["thread_count"] == 1
    assert data["threads"]["pending_interrupt_threads"] == 1
    assert data["threads"]["completed_threads"] == 0
    assert data["checkpoints"]["checkpoint_count"] == 3
    assert data["checkpoints"]["writes_count"] == 5
    assert data["checkpoints"]["checkpoints_per_thread"]["min"] == 3.0
    assert data["checkpoints"]["checkpoints_per_thread"]["max"] == 3.0
    assert data["age"]["timestamp_sources"] == {"uuidv6": 3}
    assert data["database"]["pragmas"] == {
        "page_count": 5,
        "page_size": 4096,
        "freelist_count": 0,
        "journal_mode": "wal",
        "logical_db_bytes": 5 * 4096,
        "reclaimable_freelist_bytes": 0,
        "freelist_ratio": 0.0,
    }
    assert data["database"]["wal"] == {"present": False, "size_bytes": None, "included_in_scan": False}
    assert not Path(f"{copied}-wal").exists()
    assert not Path(f"{copied}-shm").exists()

    # Pending interrupt protection overrides age cutoff
    assert data["plan"]["would_preserve"]["pending_interrupt_threads"] == 1
    assert data["plan"]["would_preserve"]["pending_interrupt_checkpoints"] == 3
    assert data["plan"]["would_delete"]["expired_completed_threads"] == 0
    assert data["plan"]["would_delete"]["total_checkpoints"] == 0
    assert data["plan"]["would_delete"]["total_writes"] == 0

    # Zero fixture payload text in report
    for forbidden in ("Khái niệm", "chuong1.pdf", "legacy-thread-1", "duyệt"):
        assert forbidden not in serialized


def test_manual_schema_fallback_with_unknown_age_and_empty_db(tmp_path):
    # 1) Manual minimal schema without LangGraph helper + non-UUID thread checkpoint_ids + ts column
    manual_db = tmp_path / "manual.sqlite"
    conn = sqlite3.connect(str(manual_db))
    conn.execute(
        "CREATE TABLE checkpoints (thread_id TEXT, checkpoint_ns TEXT DEFAULT '', "
        "checkpoint_id TEXT, parent_checkpoint_id TEXT, type TEXT, checkpoint BLOB, metadata BLOB, ts TEXT)"
    )
    conn.execute(
        "CREATE TABLE writes (thread_id TEXT, checkpoint_ns TEXT DEFAULT '', "
        "checkpoint_id TEXT, task_id TEXT, idx INTEGER, channel TEXT, type TEXT, value BLOB)"
    )
    conn.execute(
        "INSERT INTO checkpoints VALUES ('t1', '', 'c1', NULL, 'msgpack', X'0102', X'03', '2026-12-01T00:00:00Z')"
    )
    conn.execute(
        "INSERT INTO checkpoints VALUES ('t2', '', 'opaque-id', NULL, 'msgpack', X'0102', X'03', NULL)"
    )
    conn.commit()
    conn.close()

    pre_hash = _sha256(manual_db)
    data = analyze_checkpoints(
        manual_db,
        now=datetime(2026, 12, 11, tzinfo=timezone.utc),
        include_plan=True,
        delete_after_days=7,
    )
    assert _sha256(manual_db) == pre_hash
    assert data["threads"]["thread_count"] == 2
    assert data["threads"]["completed_threads"] == 2
    assert data["threads"]["unknown_age_threads"] == 1
    assert data["age"]["timestamp_sources"] == {"ts_column": 1, "unparseable": 1}
    # Fail-closed retention: unknown-age thread t2 is preserved, 10-day-old t1 is expired
    assert data["plan"]["would_preserve"]["unknown_age_threads"] == 1
    assert plan_del(data)["expired_completed_threads"] == 1

    # 2) Empty 0-byte SQLite file (e.g., before first LangGraph write)
    empty_db = tmp_path / "empty.sqlite"
    empty_db.touch()
    rc = report_main([str(empty_db), "--plan"])
    assert rc == 0
    empty_report = analyze_checkpoints(empty_db, include_plan=True)
    assert empty_report["database"]["schema"]["has_checkpoints_table"] is False
    assert empty_report["threads"]["thread_count"] == 0
    assert empty_db.stat().st_size == 0

    # 3) Missing file fails cleanly without creating anything on disk
    missing = tmp_path / "does_not_exist.sqlite"
    assert report_main([str(missing)]) == 1
    assert not missing.exists()


def plan_del(report: dict) -> dict:
    return report["plan"]["would_delete"]


def test_readonly_connection_rejects_writes_and_vacuum(tmp_path):
    from scripts.checkpoint_lifecycle_report import _open_readonly

    db_path = tmp_path / "ro_check.sqlite"
    shutil.copyfile(FIXTURE_DB, db_path)
    conn, _wal_included = _open_readonly(db_path)
    try:
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("CREATE TABLE should_fail (x INT)")
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("VACUUM")
    finally:
        conn.close()


def test_live_wal_without_shm_never_writes_beside_the_source(tmp_path):
    """Review Codex P1: mode=ro on a live WAL may create -shm next to the source."""
    import hashlib
    import shutil
    import sqlite3

    from scripts import checkpoint_lifecycle_report as rep

    src_dir, target = tmp_path / "src", tmp_path / "target"
    src_dir.mkdir()
    target.mkdir()
    src = src_dir / "checkpoints.sqlite"
    w = sqlite3.connect(src)
    w.execute("PRAGMA journal_mode=WAL")
    w.execute("PRAGMA wal_autocheckpoint=0")
    w.execute("CREATE TABLE t (x)")
    w.execute("INSERT INTO t VALUES (1)")
    w.commit()
    # Copy DB + non-empty WAL, but NOT -shm, while the writer still holds them.
    shutil.copyfile(src, target / "checkpoints.sqlite")
    shutil.copyfile(f"{src}-wal", target / "checkpoints.sqlite-wal")
    w.close()
    db = target / "checkpoints.sqlite"
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in target.iterdir()}
    assert not (target / "checkpoints.sqlite-shm").exists()

    conn, wal_included = rep._open_readonly(db)
    try:
        assert wal_included is True
        assert conn.execute("SELECT count(*) FROM t").fetchone()[0] == 1
    finally:
        conn.close()

    after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in target.iterdir()}
    assert after == before  # no new sidecar, no modified file
