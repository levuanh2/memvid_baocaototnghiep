"""Checkpoint lifecycle tool for COPIES of the LangGraph checkpoint DB (PR-R3-09).

Works on a copy of ``checkpoints.sqlite`` only. It refuses any path that looks like a
production or app-default checkpoint DB, never writes to its input, and never selects or
deserializes the ``checkpoint``, ``metadata`` or ``writes.value`` blobs (only ``length()``),
so no question, answer or document text can leak into its output (V93-SEC-3).

Subcommands (all print one JSON report on stdout):

  inspect   PATH                integrity check, page stats, pending vs historical threads,
                                and a DRY-RUN retention plan (deletes nothing). Default.
  simulate  PATH                inspect + offline ``VACUUM INTO`` into a private temp dir:
                                size before, after a plain VACUUM INTO, and after the
                                retention plan + VACUUM. The temp dir is removed.
  apply     PATH --output NEW   ``VACUUM INTO`` the copy into NEW (which must not exist),
                                apply the retention plan to NEW only, VACUUM NEW, verify it.
                                The input is never written; its sha256 is checked.
  backup    PATH --output NEW   consistent snapshot of the copy into NEW with the SQLite
                                backup API (default) or ``VACUUM INTO``.

Opening rules (see docs/research/modular-rag/round3/CHECKPOINT-RUNBOOK.md):
  - no ``-wal`` (or an empty one): open the input ``mode=ro&immutable=1``; nothing is created
    beside it. The report says the WAL is not applicable.
  - a non-empty ``-wal``: copy the DB and its ``-wal`` into a private temp dir (refusing if
    either file changes during the copy) and open the temp copy, so committed WAL frames are
    included and any ``-shm`` is created in the temp dir, never beside the input.
  - ``--immutable`` forces ``immutable=1`` on the input even with a ``-wal``. SQLite then
    ignores the WAL: the report says so and never claims to show the latest WAL state.

Retention policy (dry-run unless ``apply``):
  - a thread whose head checkpoint (MAX(checkpoint_id) per (thread_id, checkpoint_ns), the
    row ``SqliteSaver.get_tuple`` returns) carries a ``__interrupt__`` write is a PENDING
    HITL review: kept whole, always;
  - a historical thread whose head is older than ``--older-than-days`` is deleted whole;
  - a recent historical thread keeps its last ``--keep-last`` checkpoints per namespace;
  - a thread whose age cannot be read is kept whole (fail closed);
  - writes with no checkpoint row (orphans) are reported and kept.

Usage:
  python scripts/checkpoint_lifecycle.py inspect /tmp/copy/checkpoints.sqlite
  python scripts/checkpoint_lifecycle.py simulate /tmp/copy/checkpoints.sqlite --keep-last 1 --older-than-days 7
  python scripts/checkpoint_lifecycle.py apply /tmp/copy/checkpoints.sqlite --output /tmp/out/compacted.sqlite
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

BE_ROOT = Path(__file__).resolve().parents[1]
INTERRUPT = "__interrupt__"
RESUME = "__resume__"
ERROR = "__error__"
REPORT_SCHEMA_VERSION = 1

_GREGORIAN_EPOCH = datetime(1582, 10, 15, tzinfo=timezone.utc)
_UNIX_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)

# Columns the installed langgraph-checkpoint-sqlite (3.x, SqliteSaver.setup) creates and this
# tool relies on. ``writes.task_path`` is newer and optional (the 0.2.x fixture lacks it).
_REQUIRED_CHECKPOINT_COLUMNS = {"thread_id", "checkpoint_ns", "checkpoint_id",
                                "parent_checkpoint_id", "type", "checkpoint", "metadata"}
_REQUIRED_WRITES_COLUMNS = {"thread_id", "checkpoint_ns", "checkpoint_id", "task_id", "idx",
                            "channel", "type", "value"}

# Paths the deployed stack uses (docker-compose.prod.yml, scripts/_lib.sh). Anything under
# these roots is treated as production and refused, whatever the file name.
_PRODUCTION_FILES = (
    "/app/checkpoints.sqlite",
    "/app/memory/checkpoints.sqlite",
    "/opt/memvid/data/memory/checkpoints.sqlite",
)
_PRODUCTION_ROOTS = ("/app", "/opt/memvid")

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_REFUSED = 2
EXIT_VERIFY_FAILED = 3


class Refused(Exception):
    """The tool will not run on this input or output (safety rule)."""


# --------------------------------------------------------------------------- paths

def _app_default_paths() -> list[Path]:
    """Where the running app would open its checkpointer (query_graph.py: DATA_DIR/checkpoints.sqlite)."""
    out = [BE_ROOT / "checkpoints.sqlite", BE_ROOT / "memory" / "checkpoints.sqlite"]
    data_dir = (os.environ.get("DATA_DIR") or "").strip()
    if data_dir:
        # scripts/_lib.sh backs up DATA_DIR/memory/checkpoints.sqlite (review P2-2, PR #304).
        out += [Path(data_dir) / "checkpoints.sqlite", Path(data_dir) / "memory" / "checkpoints.sqlite"]
    # Hard links to a production file are refused too: check every production path.
    out += [Path(p) for p in _PRODUCTION_FILES]
    return out


def _under(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip("/") + "/")


def production_reason(path: Path) -> Optional[str]:
    """Why ``path`` looks like a production / app-default checkpoint DB, or None."""
    raw = os.path.abspath(os.path.expanduser(str(path)))
    candidates = {raw}
    try:
        candidates.add(str(Path(raw).resolve()))
    except OSError:
        pass
    for cand in candidates:
        if cand in _PRODUCTION_FILES:
            return f"{cand} is a production checkpoint path"
        for root in _PRODUCTION_ROOTS:
            if _under(cand, root):
                return f"{cand} is under the production root {root}"
    for default in _app_default_paths():
        dflt = os.path.abspath(str(default))
        try:
            dflt_resolved = str(Path(dflt).resolve())
        except OSError:
            dflt_resolved = dflt
        if candidates & {dflt, dflt_resolved}:
            return f"{raw} is the app's default checkpointer path (DATA_DIR/checkpoints.sqlite)"
        try:
            if Path(raw).exists() and Path(dflt).exists() and os.path.samefile(raw, dflt):
                return f"{raw} is the same file (link) as the app's default checkpointer path"
        except OSError:
            pass
    return None


def _refuse_production(path: Path, role: str) -> None:
    reason = production_reason(path)
    if reason:
        raise Refused(f"refusing {role}: {reason}. Work on a copy outside production paths "
                      f"(see CHECKPOINT-RUNBOOK.md).")


def _sha256(path: Path) -> Optional[str]:
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _file_fingerprint(db: Path) -> dict[str, Any]:
    """sha256 of the DB and every sidecar that exists, keyed by suffix."""
    out: dict[str, Any] = {}
    for suffix in ("", "-wal", "-shm", "-journal"):
        p = Path(f"{db}{suffix}")
        if p.is_file():
            out[suffix or "db"] = {"size_bytes": p.stat().st_size, "sha256": _sha256(p)}
    return out


def _stat_key(p: Path) -> Optional[tuple[int, int]]:
    try:
        st = p.stat()
    except FileNotFoundError:
        return None
    return (st.st_size, st.st_mtime_ns)


# --------------------------------------------------------------------------- opening

@dataclass
class Source:
    path: Path
    conn: sqlite3.Connection
    mode: str                      # "immutable" | "snapshot"
    wal: dict[str, Any]
    notes: list[str] = field(default_factory=list)
    tmpdir: Optional[Path] = None
    hot_journal: bool = False

    def close(self) -> None:
        try:
            self.conn.close()
        finally:
            if self.tmpdir is not None:
                shutil.rmtree(self.tmpdir, ignore_errors=True)
                self.tmpdir = None


def _ro_uri(path: Path, *, immutable: bool) -> str:
    return f"{path.resolve().as_uri()}?{'mode=ro&immutable=1' if immutable else 'mode=ro'}"


def open_copy(path: Path, *, force_immutable: bool = False) -> Source:
    """Open a checkpoint DB copy for reading without writing anything beside it."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"checkpoint DB copy not found: {path}")
    _refuse_production(path, "input")
    wal_path = Path(f"{path}-wal")
    wal_size = wal_path.stat().st_size if wal_path.is_file() else None
    journal = Path(f"{path}-journal")
    hot_journal = journal.is_file() and journal.stat().st_size > 0
    notes: list[str] = []
    if hot_journal:
        notes.append("a non-empty -journal exists: the copy may hold an unfinished rollback-mode "
                     "transaction; immutable=1 ignores it. apply/backup refuse this input.")

    if wal_size and not force_immutable:
        tmp = Path(tempfile.mkdtemp(prefix="ckpt-lifecycle-"))
        try:
            before = (_stat_key(path), _stat_key(wal_path))
            snap = tmp / "snapshot.sqlite"
            shutil.copyfile(path, snap)
            shutil.copyfile(wal_path, Path(f"{snap}-wal"))
            after = (_stat_key(path), _stat_key(wal_path))
            if before != after:
                raise Refused("input DB or its -wal changed while the tool copied it: this is a "
                              "live database, not a quiesced copy. Take a consistent copy first "
                              "(backup API or VACUUM INTO) as the runbook says.")
            conn = sqlite3.connect(_ro_uri(snap, immutable=False), uri=True, timeout=5.0)
            conn.execute("PRAGMA query_only = ON")
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
        wal = {"present": True, "size_bytes": wal_size, "included": True,
               "latest_wal_state_visible": True,
               "freshness": "point-in-time: main file + -wal copied by this tool into a private "
                            "temp dir; current only if nothing was writing the input"}
        return Source(path, conn, "snapshot", wal, notes, tmp, hot_journal)

    conn = sqlite3.connect(_ro_uri(path, immutable=True), uri=True, timeout=5.0)
    conn.execute("PRAGMA query_only = ON")
    if wal_size:
        notes.append("opened with immutable=1 while a non-empty -wal exists: committed frames in "
                     "the -wal are NOT visible; this report shows the main file only and is not "
                     "the latest WAL state.")
        wal = {"present": True, "size_bytes": wal_size, "included": False,
               "latest_wal_state_visible": False,
               "freshness": "NOT latest: immutable=1 ignores the -wal"}
    else:
        wal = {"present": wal_path.is_file(), "size_bytes": wal_size, "included": False,
               "latest_wal_state_visible": None,
               "freshness": "not applicable: no non-empty -wal beside the input"}
    return Source(path, conn, "immutable", wal, notes, None, hot_journal)


# --------------------------------------------------------------------------- reading

def integrity(conn: sqlite3.Connection) -> dict[str, Any]:
    try:
        rows = [str(r[0]) for r in conn.execute("PRAGMA integrity_check").fetchall()]
    except sqlite3.DatabaseError as exc:
        return {"ok": False, "messages": [f"{type(exc).__name__}: {exc}"]}
    return {"ok": rows == ["ok"], "messages": rows[:20], "message_count": len(rows)}


def _header_journal_mode(path: Path) -> Optional[str]:
    with path.open("rb") as f:
        h = f.read(20)
    if len(h) < 20 or h[:16] != b"SQLite format 3\x00":
        return None
    return "wal" if (h[18] == 2 or h[19] == 2) else "rollback"


def page_stats(conn: sqlite3.Connection) -> dict[str, Any]:
    page_count = int(conn.execute("PRAGMA page_count").fetchone()[0])
    page_size = int(conn.execute("PRAGMA page_size").fetchone()[0])
    freelist = int(conn.execute("PRAGMA freelist_count").fetchone()[0])
    return {
        "page_count": page_count,
        "page_size": page_size,
        "freelist_count": freelist,
        "logical_bytes": page_count * page_size,
        "freelist_bytes": freelist * page_size,
        "freelist_ratio": round(freelist / page_count, 6) if page_count else 0.0,
    }


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {str(r[1]) for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def check_schema(conn: sqlite3.Connection) -> dict[str, Any]:
    tables = {str(r[0]) for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()}
    if not {"checkpoints", "writes"} <= tables:
        raise Refused(f"not a LangGraph SqliteSaver DB: tables {sorted(tables)}")
    ck, wr = _columns(conn, "checkpoints"), _columns(conn, "writes")
    missing = sorted((_REQUIRED_CHECKPOINT_COLUMNS - ck) | (_REQUIRED_WRITES_COLUMNS - wr))
    if missing:
        raise Refused(f"unknown checkpoint schema, missing columns {missing}")
    return {"tables": sorted(tables), "checkpoints_columns": sorted(ck),
            "writes_columns": sorted(wr), "writes_has_task_path": "task_path" in wr}


def _uuid_time(checkpoint_id: str) -> Optional[datetime]:
    """UTC time encoded in a LangGraph checkpoint id (UUIDv6 from langgraph.checkpoint.base.id)."""
    try:
        u = uuid.UUID(str(checkpoint_id))
    except (ValueError, AttributeError, TypeError):
        return None
    if u.version == 6:
        raw = u.int
        ts = (((raw >> 96) & 0xFFFFFFFF) << 28) | (((raw >> 80) & 0xFFFF) << 12) | ((raw >> 64) & 0x0FFF)
        return _GREGORIAN_EPOCH + timedelta(microseconds=ts / 10)
    if u.version == 1:
        return _GREGORIAN_EPOCH + timedelta(microseconds=u.time / 10)
    if u.version == 7:
        return _UNIX_EPOCH + timedelta(milliseconds=(u.int >> 80) & 0xFFFFFFFFFFFF)
    return None


@dataclass
class ThreadInfo:
    thread_id: str
    by_ns: dict[str, list[str]] = field(default_factory=dict)   # ns -> checkpoint ids, ascending
    heads: dict[str, str] = field(default_factory=dict)          # ns -> MAX(checkpoint_id)
    pending: bool = False
    resume_on_head: bool = False
    error_on_head: bool = False
    head_time: Optional[datetime] = None

    @property
    def checkpoint_count(self) -> int:
        return sum(len(v) for v in self.by_ns.values())


@dataclass
class Structure:
    threads: dict[str, ThreadInfo]
    ck_bytes: dict[tuple[str, str, str], int]
    writes: dict[tuple[str, str, str], list[tuple[str, int]]]   # ck key -> [(channel, value_len)]
    orphan_write_rows: int
    orphan_write_threads: int


def load_structure(conn: sqlite3.Connection) -> Structure:
    """Structural columns only: ids, channel names and blob lengths, never blob content."""
    threads: dict[str, ThreadInfo] = {}
    ck_bytes: dict[tuple[str, str, str], int] = {}
    for tid, ns, cid, nbytes in conn.execute(
        "SELECT thread_id, checkpoint_ns, checkpoint_id, "
        "COALESCE(length(checkpoint), 0) + COALESCE(length(metadata), 0) FROM checkpoints "
        "ORDER BY thread_id, checkpoint_ns, checkpoint_id"
    ):
        info = threads.setdefault(str(tid), ThreadInfo(str(tid)))
        info.by_ns.setdefault(str(ns), []).append(str(cid))
        ck_bytes[(str(tid), str(ns), str(cid))] = int(nbytes or 0)

    writes: dict[tuple[str, str, str], list[tuple[str, int]]] = defaultdict(list)
    for tid, ns, cid, channel, nbytes in conn.execute(
        "SELECT thread_id, checkpoint_ns, checkpoint_id, channel, COALESCE(length(value), 0) FROM writes"
    ):
        writes[(str(tid), str(ns), str(cid))].append((str(channel), int(nbytes or 0)))

    orphan_rows = 0
    orphan_threads: set[str] = set()
    for key, items in writes.items():
        if key not in ck_bytes:
            orphan_rows += len(items)
            orphan_threads.add(key[0])

    for info in threads.values():
        head_times = []
        for ns, ids in info.by_ns.items():
            head = max(ids)   # SqliteSaver.get_tuple: ORDER BY checkpoint_id DESC LIMIT 1
            info.heads[ns] = head
            channels = {ch for ch, _ in writes.get((info.thread_id, ns, head), ())}
            info.pending |= INTERRUPT in channels
            info.resume_on_head |= RESUME in channels
            info.error_on_head |= ERROR in channels
            t = _uuid_time(head)
            if t is not None:
                head_times.append(t)
        info.head_time = max(head_times) if head_times else None
    return Structure(threads, ck_bytes, dict(writes), orphan_rows, len(orphan_threads))


# --------------------------------------------------------------------------- plan

@dataclass
class Plan:
    keep_last: int
    older_than_days: int
    now: datetime
    delete_keys: set[tuple[str, str, str]]
    categories: dict[str, str]             # thread_id -> category
    counts: dict[str, int]


def _thread_hash(tid: str) -> str:
    return hashlib.sha256(tid.encode("utf-8")).hexdigest()[:12]


def make_plan(s: Structure, *, keep_last: int, older_than_days: int, now: datetime) -> Plan:
    if keep_last < 1:
        raise ValueError("--keep-last must be >= 1 (the head checkpoint is always kept)")
    if older_than_days < 1:
        raise ValueError("--older-than-days must be >= 1")
    cutoff = now - timedelta(days=older_than_days)
    delete: set[tuple[str, str, str]] = set()
    cats: dict[str, str] = {}
    for tid, info in s.threads.items():
        if info.pending:
            cats[tid] = "pending_interrupt_keep"
            continue
        if info.head_time is None:
            cats[tid] = "unknown_age_keep"
            continue
        if info.head_time < cutoff:
            cats[tid] = "expired_delete_thread"
            for ns, ids in info.by_ns.items():
                delete.update((tid, ns, cid) for cid in ids)
            continue
        cats[tid] = "recent_keep_last"
        for ns, ids in info.by_ns.items():
            delete.update((tid, ns, cid) for cid in ids[:-keep_last])

    del_writes = sum(len(s.writes.get(k, ())) for k in delete)
    del_bytes = sum(s.ck_bytes[k] for k in delete) + sum(
        n for k in delete for _ch, n in s.writes.get(k, ()))
    c = Counter(cats.values())
    counts = {
        "threads_total": len(s.threads),
        "threads_pending_interrupt_kept": c["pending_interrupt_keep"],
        "threads_unknown_age_kept": c["unknown_age_keep"],
        "threads_recent_trimmed_or_kept": c["recent_keep_last"],
        "threads_deleted_whole": c["expired_delete_thread"],
        "checkpoints_total": len(s.ck_bytes),
        "checkpoints_would_delete": len(delete),
        "checkpoints_would_keep": len(s.ck_bytes) - len(delete),
        "writes_total": sum(len(v) for v in s.writes.values()),
        "writes_would_delete": del_writes,
        "orphan_write_rows_kept": s.orphan_write_rows,
        "blob_bytes_would_delete": del_bytes,
    }
    return Plan(keep_last, older_than_days, now, delete, cats, counts)


# --------------------------------------------------------------------------- report

def _versions() -> dict[str, Optional[str]]:
    out: dict[str, Optional[str]] = {}
    try:
        from importlib import metadata
    except ImportError:  # pragma: no cover
        return out
    for name in ("langgraph", "langgraph-checkpoint", "langgraph-checkpoint-sqlite"):
        try:
            out[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            out[name] = None
    out["sqlite"] = sqlite3.sqlite_version
    return out


def thread_summary(s: Structure) -> dict[str, Any]:
    pending = [t for t in s.threads.values() if t.pending]
    hist = [t for t in s.threads.values() if not t.pending]
    return {
        "thread_count": len(s.threads),
        "pending_interrupt": len(pending),
        "pending_with_resume_started": sum(1 for t in pending if t.resume_on_head),
        "historical": len(hist),
        "historical_error_on_head": sum(1 for t in hist if t.error_on_head),
        "unknown_age": sum(1 for t in s.threads.values() if t.head_time is None),
        "orphan_write_threads": s.orphan_write_threads,
        "orphan_write_rows": s.orphan_write_rows,
        "rule": "pending = head checkpoint (MAX(checkpoint_id) per thread_id+checkpoint_ns, as "
                "SqliteSaver.get_tuple) has a '__interrupt__' write; an interrupt write on an "
                "older checkpoint is a resumed review and counts as historical",
    }


def build_report(report: dict[str, Any], src: Source, *, keep_last: int, older_than_days: int,
                 now: datetime, show_threads: bool) -> tuple[Optional[Structure], Optional[Plan]]:
    """Fill ``report`` in place, so a refusal half-way still shows what was read."""
    report.update({
        "schema_version": REPORT_SCHEMA_VERSION,
        "tool": "checkpoint_lifecycle",
        "read_payload_blobs": False,
        "analyzed_at_utc": now.isoformat(),
        "versions": _versions(),
        "input": {
            "path": str(src.path),
            "size_bytes": src.path.stat().st_size,
            "header_journal_mode": _header_journal_mode(src.path),
            "open_mode": src.mode,
            "wal": src.wal,
            "hot_journal": src.hot_journal,
            "notes": list(src.notes),
        },
    })
    report["integrity"] = integrity(src.conn)
    if not report["integrity"]["ok"]:
        return None, None
    report["pages"] = page_stats(src.conn)
    report["schema"] = check_schema(src.conn)
    s = load_structure(src.conn)
    report["threads"] = thread_summary(s)
    plan = make_plan(s, keep_last=keep_last, older_than_days=older_than_days, now=now)
    report["dry_run_plan"] = {
        "deleted_anything": False,
        "policy": {"keep_pending_interrupt": True, "keep_unknown_age": True,
                   "keep_last_per_thread_ns": keep_last, "delete_historical_older_than_days": older_than_days,
                   "age_source": "UUIDv6 time of the head checkpoint_id",
                   "orphan_writes": "kept"},
        "would": plan.counts,
    }
    if show_threads:
        report["dry_run_plan"]["threads"] = sorted(
            ({"thread_sha256_12": _thread_hash(t), "category": c,
              "checkpoints": s.threads[t].checkpoint_count,
              "head_time_utc": s.threads[t].head_time.isoformat() if s.threads[t].head_time else None}
             for t, c in plan.categories.items()),
            key=lambda r: (r["category"], r["thread_sha256_12"]))
    return s, plan


# --------------------------------------------------------------------------- writing (own files only)

def _vacuum_into(conn: sqlite3.Connection, out: Path) -> None:
    """VACUUM INTO a NEW file. The source connection is read-only (mode=ro), so SQLite cannot
    write the source; query_only is lifted only for this statement because it also blocks
    VACUUM INTO."""
    if out.exists():
        raise Refused(f"output already exists: {out}")
    conn.execute("PRAGMA query_only = OFF")
    try:
        conn.execute("VACUUM INTO ?", (str(out),))
    finally:
        conn.execute("PRAGMA query_only = ON")


def _delete_planned(out_conn: sqlite3.Connection, keys: Iterable[tuple[str, str, str]]) -> None:
    keys = sorted(keys)
    with out_conn:
        for i in range(0, len(keys), 500):
            batch = keys[i:i + 500]
            out_conn.executemany(
                "DELETE FROM writes WHERE thread_id = ? AND checkpoint_ns = ? AND checkpoint_id = ?", batch)
            out_conn.executemany(
                "DELETE FROM checkpoints WHERE thread_id = ? AND checkpoint_ns = ? AND checkpoint_id = ?", batch)


def _pending_heads(s: Structure) -> dict[str, dict[str, str]]:
    return {t: dict(i.heads) for t, i in s.threads.items() if i.pending}


def _retain_into(src: Source, plan: Plan, out: Path) -> dict[str, Any]:
    """VACUUM INTO ``out`` (new file), delete the plan there, VACUUM it, verify it."""
    _vacuum_into(src.conn, out)
    size_vacuum_into = out.stat().st_size
    oc = sqlite3.connect(str(out), timeout=5.0)
    try:
        _delete_planned(oc, plan.delete_keys)
        oc.execute("VACUUM")
        chk = integrity(oc)
        s2 = load_structure(oc)
    finally:
        oc.close()
    return {"size_after_vacuum_into": size_vacuum_into, "size_after_retention_vacuum": out.stat().st_size,
            "integrity": chk, "structure": s2}


def _verify(before: Structure, plan: Plan, after: Structure, chk: dict[str, Any]) -> list[str]:
    problems = []
    if not chk["ok"]:
        problems.append("integrity_check failed on output")
    if _pending_heads(before) != _pending_heads(after):
        problems.append("pending-interrupt threads or their head checkpoints differ")
    expect_ck = set(before.ck_bytes) - plan.delete_keys
    if set(after.ck_bytes) != expect_ck:
        problems.append("remaining checkpoint keys differ from the plan")
    exp_w = sum(len(v) for v in before.writes.values()) - plan.counts["writes_would_delete"]
    if sum(len(v) for v in after.writes.values()) != exp_w:
        problems.append("remaining writes count differs from the plan")
    return problems


def run_simulate(src: Source, report: dict[str, Any], s: Structure, plan: Plan) -> None:
    tmp = Path(tempfile.mkdtemp(prefix="ckpt-vacuum-sim-"))
    try:
        res = _retain_into(src, plan, tmp / "simulated.sqlite")
        problems = _verify(s, plan, res["structure"], res["integrity"])
        report["vacuum_simulation"] = {
            "where": "private temp dir, removed after the run",
            "size_before": src.path.stat().st_size,
            "logical_bytes_before": report["pages"]["logical_bytes"],
            "size_after_vacuum_into": res["size_after_vacuum_into"],
            "size_after_retention_and_vacuum": res["size_after_retention_vacuum"],
            "output_integrity_ok": res["integrity"]["ok"],
            "verification_problems": problems,
        }
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _check_output(out: Path, inp: Path) -> None:
    _refuse_production(out, "output")
    if out.exists() or any(Path(f"{out}{s}").exists() for s in ("-wal", "-shm", "-journal")):
        raise Refused(f"output or one of its sidecars already exists: {out}")
    if not out.parent.is_dir():
        raise Refused(f"output directory does not exist: {out.parent}")
    ri, ro = os.path.abspath(inp), os.path.abspath(out)
    if ro == ri or ro.startswith(ri + "-"):
        raise Refused("output must be a new file, not the input or its sidecar")


def run_apply(src: Source, report: dict[str, Any], s: Structure, plan: Plan, out: Path) -> int:
    _check_output(out, src.path)
    if src.hot_journal:
        raise Refused("input has a non-empty -journal; take a clean copy first")
    if src.mode == "immutable" and src.wal["present"] and src.wal["size_bytes"]:
        raise Refused("apply with --immutable on an input that has a non-empty -wal would drop "
                      "committed WAL frames; run without --immutable")
    try:
        res = _retain_into(src, plan, out)
    except BaseException:
        for sfx in ("", "-wal", "-shm", "-journal"):
            Path(f"{out}{sfx}").unlink(missing_ok=True)   # our own new file only
        raise
    problems = _verify(s, plan, res["structure"], res["integrity"])
    report["apply"] = {
        "output": str(out),
        "created_by": "VACUUM INTO from the input copy; retention deletes and VACUUM ran on the output only",
        "size_before": src.path.stat().st_size,
        "size_after_vacuum_into": res["size_after_vacuum_into"],
        "size_after": res["size_after_retention_vacuum"],
        "output_integrity": res["integrity"],
        "output_threads": thread_summary(res["structure"]),
        "verification_problems": problems,
        "ok": not problems,
    }
    if problems:
        for sfx in ("", "-wal", "-shm", "-journal"):
            Path(f"{out}{sfx}").unlink(missing_ok=True)
        report["apply"]["output_removed"] = True
        return EXIT_VERIFY_FAILED
    return EXIT_OK


def run_backup(src: Source, report: dict[str, Any], out: Path, method: str) -> int:
    _check_output(out, src.path)
    if src.mode == "immutable" and src.wal["present"] and src.wal["size_bytes"]:
        # Same rule as apply (review P2-1, PR #304): a backup that silently drops committed
        # WAL frames is not a backup.
        raise Refused("backup with --immutable on an input that has a non-empty -wal would drop "
                      "committed WAL frames; run without --immutable")
    if src.hot_journal:
        raise Refused("input has a non-empty -journal; take a clean copy first")
    if method == "vacuum-into":
        _vacuum_into(src.conn, out)
    else:
        dst = sqlite3.connect(str(out))
        try:
            src.conn.backup(dst)
            dst.execute("PRAGMA journal_mode=DELETE")   # one self-contained file, as scripts/backup.sh
        finally:
            dst.close()
    dc = sqlite3.connect(_ro_uri(out, immutable=True), uri=True)
    try:
        chk = integrity(dc)
        rows = int(dc.execute("SELECT count(*) FROM checkpoints").fetchone()[0])
    finally:
        dc.close()
    report["backup"] = {"output": str(out), "method": method, "size_bytes": out.stat().st_size,
                        "sha256": _sha256(out), "header_journal_mode": _header_journal_mode(out),
                        "integrity": chk, "checkpoint_rows": rows,
                        "includes_wal_frames": bool(src.wal["included"])}
    return EXIT_OK if chk["ok"] else EXIT_ERROR


# --------------------------------------------------------------------------- CLI

def _parse_now(raw: Optional[str]) -> datetime:
    if not raw:
        return datetime.now(timezone.utc)
    text = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    dt = datetime.fromisoformat(text)
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def main(argv: Optional[list[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Checkpoint lifecycle tool for COPIES of checkpoints.sqlite.")
    p.add_argument("command", choices=("inspect", "simulate", "apply", "backup"))
    p.add_argument("path", help="path to a COPY of the checkpoint DB (production paths are refused)")
    p.add_argument("--output", help="new file for apply/backup (must not exist)")
    p.add_argument("--keep-last", type=int, default=1)
    p.add_argument("--older-than-days", type=int, default=7)
    p.add_argument("--now", help="reference UTC time (ISO 8601) for ages")
    p.add_argument("--immutable", action="store_true",
                   help="open the input with immutable=1 even if a -wal exists (WAL frames are ignored)")
    p.add_argument("--method", choices=("backup-api", "vacuum-into"), default="backup-api")
    p.add_argument("--show-threads", action="store_true",
                   help="list threads by sha256 prefix and category (no raw thread ids)")
    a = p.parse_args(argv)

    if a.command in ("apply", "backup") and not a.output:
        p.error(f"{a.command} needs --output NEW_FILE")
    report: dict[str, Any] = {"command": a.command}
    code = EXIT_OK
    inp = Path(a.path)
    try:
        now = _parse_now(a.now)
        _refuse_production(inp, "input")   # before reading a single byte
        if a.output:
            _check_output(Path(a.output), inp)
        fp_before = _file_fingerprint(inp) if inp.is_file() else {}
        src = open_copy(inp, force_immutable=a.immutable)
        try:
            s, plan = build_report(report, src, keep_last=a.keep_last,
                                   older_than_days=a.older_than_days, now=now,
                                   show_threads=a.show_threads)
            if not report["integrity"]["ok"]:
                code = EXIT_ERROR
            elif a.command == "simulate":
                run_simulate(src, report, s, plan)
            elif a.command == "apply":
                code = run_apply(src, report, s, plan, Path(a.output))
            elif a.command == "backup":
                code = run_backup(src, report, Path(a.output), a.method)
        finally:
            src.close()
        fp_after = _file_fingerprint(inp)
        report["input_unchanged"] = fp_before == fp_after
        report["input_fingerprint"] = fp_after
        if not report["input_unchanged"]:
            report.setdefault("errors", []).append("input files changed during the run")
            code = EXIT_ERROR
    except Refused as exc:
        report["refused"] = str(exc)
        code = EXIT_REFUSED
    except (FileNotFoundError, ValueError, sqlite3.Error) as exc:
        report.setdefault("errors", []).append(f"{type(exc).__name__}: {exc}")
        code = EXIT_ERROR
    report["exit_code"] = code
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
