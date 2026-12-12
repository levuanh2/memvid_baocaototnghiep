"""Read-only checkpoint SQLite lifecycle analyzer and dry-run retention planner.

Inspects a LangGraph ``SqliteSaver`` database strictly via a ``mode=ro`` URI and
``PRAGMA query_only = ON``. Never writes, never vacuums, and never selects or
deserializes ``checkpoint``, ``metadata``, or ``writes.value`` payload blobs
(respecting V93-SEC-3 serde hardening and keeping private conversation content out
of reports).

Usage:
    python -m scripts.checkpoint_lifecycle_report path/to/checkpoints.sqlite
    python -m scripts.checkpoint_lifecycle_report --db path/to/checkpoints.sqlite --plan
    python -m scripts.checkpoint_lifecycle_report path/to/checkpoints.sqlite --plan --keep-latest-days 7 --delete-after-days 30
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import statistics
import sys
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

BE_ROOT = Path(__file__).resolve().parents[1]
_GREGORIAN_EPOCH = datetime(1582, 10, 15, tzinfo=timezone.utc)
_UNIX_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_INTERRUPT_CHANNEL = "__interrupt__"


def _default_db_path() -> Path:
    data_dir = (os.environ.get("DATA_DIR") or "").strip()
    base = Path(data_dir) if data_dir else BE_ROOT
    return base / "checkpoints.sqlite"


def _readonly_uri(db_path: Path, *, immutable: bool = False) -> str:
    suffix = "mode=ro&immutable=1" if immutable else "mode=ro"
    return f"{db_path.resolve().as_uri()}?{suffix}"


def _open_readonly(db_path: Path) -> tuple[sqlite3.Connection, bool]:
    """Open SQLite for inspection without writing anything next to the source DB.

    Returns (connection, wal_included_flag).
    - No live WAL: open the source with mode=ro&immutable=1 (no -wal/-shm is created).
    - Non-empty -wal: even mode=ro may create or update -shm beside the source (review
      Codex P1). Copy the DB and its -wal into a private temp dir and open the COPY; any
      sidecar is created there. The copy is a point-in-time snapshot: frames appended
      during the copy may be missing, so counts are approximate on a busy DB.
    """
    wal_path = Path(f"{db_path}-wal")
    has_live_wal = wal_path.is_file() and wal_path.stat().st_size > 0
    if not has_live_wal:
        conn = sqlite3.connect(_readonly_uri(db_path, immutable=True), uri=True, timeout=5.0)
        conn.execute("PRAGMA query_only = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        return conn, False

    import atexit
    import shutil
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="ckpt-report-"))
    atexit.register(shutil.rmtree, tmp, True)  # our own temp dir only
    copy = tmp / db_path.name
    shutil.copyfile(db_path, copy)
    shutil.copyfile(wal_path, Path(f"{copy}-wal"))
    conn = sqlite3.connect(_readonly_uri(copy, immutable=False), uri=True, timeout=5.0)
    conn.execute("PRAGMA query_only = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn, True


def _parse_iso_dt(raw: Any) -> Optional[datetime]:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _parse_checkpoint_timestamp(
    checkpoint_id: Optional[str], ts_raw: Any = None
) -> tuple[Optional[datetime], str]:
    """Derive UTC timestamp from checkpoint_id (UUIDv6/v1/v7) or optional ts column."""
    if checkpoint_id:
        try:
            u = uuid.UUID(str(checkpoint_id).strip())
        except (ValueError, AttributeError):
            u = None
        if u is not None:
            if u.version == 6:
                raw = u.int
                time_high = (raw >> 96) & 0xFFFFFFFF
                time_mid = (raw >> 80) & 0xFFFF
                time_low = (raw >> 64) & 0x0FFF
                ts_100ns = (time_high << 28) | (time_mid << 12) | time_low
                return _GREGORIAN_EPOCH + timedelta(microseconds=ts_100ns / 10), "uuidv6"
            if u.version == 1:
                return _GREGORIAN_EPOCH + timedelta(microseconds=u.time / 10), "uuidv1"
            if u.version == 7:
                ts_ms = (u.int >> 80) & 0xFFFFFFFFFFFF
                return _UNIX_EPOCH + timedelta(milliseconds=ts_ms), "uuidv7"

    parsed_ts = _parse_iso_dt(ts_raw)
    if parsed_ts is not None:
        return parsed_ts, "ts_column"
    return None, "unparseable"


def _sidecar_info(path: Path) -> dict[str, Any]:
    if path.is_file():
        st = path.stat()
        return {"present": True, "size_bytes": int(st.st_size)}
    return {"present": False, "size_bytes": None}


def _detect_header_wal(db_path: Path) -> bool:
    """Detect on-disk WAL mode from the 100-byte SQLite header without creating -wal/-shm."""
    with db_path.open("rb") as f:
        header = f.read(20)
    return len(header) >= 20 and header[:16] == b"SQLite format 3\x00" and (header[18] == 2 or header[19] == 2)


def _collect_pragmas(conn: sqlite3.Connection, db_path: Path) -> dict[str, Any]:
    page_count = int(conn.execute("PRAGMA page_count").fetchone()[0])
    page_size = int(conn.execute("PRAGMA page_size").fetchone()[0])
    freelist_count = int(conn.execute("PRAGMA freelist_count").fetchone()[0])
    jm_row = conn.execute("PRAGMA journal_mode").fetchone()
    journal_mode = str(jm_row[0]).lower() if jm_row and jm_row[0] is not None else None
    if journal_mode == "delete" and _detect_header_wal(db_path):
        journal_mode = "wal"
    logical_bytes = page_count * page_size
    reclaimable_bytes = freelist_count * page_size
    freelist_ratio = round(freelist_count / page_count, 6) if page_count > 0 else 0.0
    return {
        "page_count": page_count,
        "page_size": page_size,
        "freelist_count": freelist_count,
        "journal_mode": journal_mode,
        "logical_db_bytes": logical_bytes,
        "reclaimable_freelist_bytes": reclaimable_bytes,
        "freelist_ratio": freelist_ratio,
    }


def _collect_schema(conn: sqlite3.Connection) -> dict[str, Any]:
    tables = [
        str(row[0])
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
        ).fetchall()
    ]
    ckpt_cols: list[str] = []
    writes_cols: list[str] = []
    if "checkpoints" in tables:
        ckpt_cols = [str(r[1]) for r in conn.execute("PRAGMA table_info(checkpoints)").fetchall()]
    if "writes" in tables:
        writes_cols = [str(r[1]) for r in conn.execute("PRAGMA table_info(writes)").fetchall()]
    return {
        "tables": tables,
        "has_checkpoints_table": "checkpoints" in tables,
        "has_writes_table": "writes" in tables,
        "checkpoints_columns": ckpt_cols,
        "writes_columns": writes_cols,
    }


def _percentile(sorted_vals: list[float], pct: float) -> Optional[float]:
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    idx = (len(sorted_vals) - 1) * pct
    lo = int(idx)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = idx - lo
    return float(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac)


def _distribution_stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"min": None, "median": None, "mean": None, "p95": None, "p99": None, "max": None}
    ordered = sorted(float(v) for v in values)
    return {
        "min": round(ordered[0], 3),
        "median": round(statistics.median(ordered), 3),
        "mean": round(statistics.mean(ordered), 3),
        "p95": round(_percentile(ordered, 0.95) or ordered[-1], 3),
        "p99": round(_percentile(ordered, 0.99) or ordered[-1], 3),
        "max": round(ordered[-1], 3),
    }


def _bucket_checkpoints_per_thread(count: int) -> str:
    if count <= 1:
        return "1"
    if count <= 5:
        return "2-5"
    if count <= 10:
        return "6-10"
    if count <= 20:
        return "11-20"
    return "21+"


def _bucket_age_days(age_days: Optional[float]) -> str:
    if age_days is None:
        return "unknown"
    if age_days < 1.0:
        return "<1d"
    if age_days < 7.0:
        return "1-7d"
    if age_days < 30.0:
        return "7-30d"
    if age_days < 90.0:
        return "30-90d"
    return ">90d"


def _select_checkpoint_metadata(
    conn: sqlite3.Connection, ckpt_cols: list[str]
) -> list[tuple[str, str, str, Optional[str], int, int, Any]]:
    """Select structural checkpoint metadata without ever reading checkpoint/metadata blobs."""
    col_set = set(ckpt_cols)
    has_ns = "checkpoint_ns" in col_set
    has_parent = "parent_checkpoint_id" in col_set
    has_ck_blob = "checkpoint" in col_set
    has_md_blob = "metadata" in col_set
    has_ts = "ts" in col_set

    ns_expr = "COALESCE(checkpoint_ns, '')" if has_ns else "''"
    parent_expr = "parent_checkpoint_id" if has_parent else "NULL"
    ck_len_expr = "COALESCE(length(checkpoint), 0)" if has_ck_blob else "0"
    md_len_expr = "COALESCE(length(metadata), 0)" if has_md_blob else "0"
    ts_expr = "ts" if has_ts else "NULL"

    sql = (
        f"SELECT thread_id, {ns_expr}, checkpoint_id, {parent_expr}, "
        f"{ck_len_expr}, {md_len_expr}, {ts_expr} FROM checkpoints"
    )
    return [
        (
            str(r[0]),
            str(r[1]),
            str(r[2]),
            str(r[3]) if r[3] is not None else None,
            int(r[4] or 0),
            int(r[5] or 0),
            r[6],
        )
        for r in conn.execute(sql).fetchall()
    ]


def _select_write_metadata(
    conn: sqlite3.Connection, writes_cols: list[str]
) -> list[tuple[str, str, str, str, int]]:
    """Select structural write metadata without ever reading writes.value blobs."""
    col_set = set(writes_cols)
    ns_expr = "COALESCE(checkpoint_ns, '')" if "checkpoint_ns" in col_set else "''"
    ck_id_expr = "COALESCE(checkpoint_id, '')" if "checkpoint_id" in col_set else "''"
    ch_expr = "COALESCE(channel, '')" if "channel" in col_set else "''"
    val_len_expr = "COALESCE(length(value), 0)" if "value" in col_set else "0"

    sql = f"SELECT thread_id, {ns_expr}, {ck_id_expr}, {ch_expr}, {val_len_expr} FROM writes"
    return [
        (str(r[0]), str(r[1]), str(r[2]), str(r[3]), int(r[4] or 0))
        for r in conn.execute(sql).fetchall()
    ]


def _find_latest_checkpoint_id(rows: list[tuple[str, Optional[str], int, int, Optional[datetime]]]) -> str:
    """Identify head checkpoint_id matching SqliteSaver semantics without reading blobs."""
    cids = [r[0] for r in rows]
    parents = {r[1] for r in rows if r[1]}
    leaves = [cid for cid in cids if cid not in parents]
    if leaves:
        return max(leaves)
    return max(cids)


def analyze_checkpoints(
    db_path: Path,
    *,
    now: Optional[datetime] = None,
    include_plan: bool = False,
    keep_latest_days: int = 7,
    delete_after_days: int = 7,
) -> dict[str, Any]:
    """Inspect a checkpoints SQLite database read-only and return structured metadata JSON."""
    if not db_path.exists() or not db_path.is_file():
        raise FileNotFoundError(f"Checkpoint database does not exist: {db_path}")
    if keep_latest_days < 0 or delete_after_days < 0:
        raise ValueError("Retention days must be non-negative")

    ref_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    resolved = db_path.resolve()
    db_stat = resolved.stat()
    wal_info = _sidecar_info(Path(f"{resolved}-wal"))
    shm_info = _sidecar_info(Path(f"{resolved}-shm"))

    conn, wal_included = _open_readonly(resolved)
    wal_info["included_in_scan"] = wal_included
    try:
        pragmas = _collect_pragmas(conn, resolved)
        schema = _collect_schema(conn)
        ckpt_rows = (
            _select_checkpoint_metadata(conn, schema["checkpoints_columns"])
            if schema["has_checkpoints_table"]
            else []
        )
        write_rows = (
            _select_write_metadata(conn, schema["writes_columns"])
            if schema["has_writes_table"]
            else []
        )
    finally:
        conn.close()

    # Group structural records by (thread_id, checkpoint_ns) and aggregate sizes.
    ns_checkpoints: dict[tuple[str, str], list[tuple[str, Optional[str], int, int, Optional[datetime]]]] = defaultdict(list)
    ts_sources: Counter[str] = Counter()
    all_ts: list[datetime] = []
    total_ck_bytes = 0
    total_md_bytes = 0

    for tid, ns, cid, parent_cid, ck_len, md_len, ts_raw in ckpt_rows:
        dt, src_kind = _parse_checkpoint_timestamp(cid, ts_raw)
        ts_sources[src_kind] += 1
        if dt is not None:
            all_ts.append(dt)
        total_ck_bytes += ck_len
        total_md_bytes += md_len
        ns_checkpoints[(tid, ns)].append((cid, parent_cid, ck_len, md_len, dt))

    writes_by_ckpt: dict[tuple[str, str, str], list[tuple[str, int]]] = defaultdict(list)
    writes_by_thread: dict[str, list[tuple[str, str, int]]] = defaultdict(list)
    interrupt_threads_historical: set[str] = set()
    total_write_bytes = 0

    for tid, ns, cid, ch, val_len in write_rows:
        total_write_bytes += val_len
        writes_by_ckpt[(tid, ns, cid)].append((ch, val_len))
        writes_by_thread[tid].append((ns, cid, val_len))
        if ch == _INTERRUPT_CHANNEL:
            interrupt_threads_historical.add(tid)

    # Organize namespaces per thread_id.
    thread_namespaces: dict[str, list[tuple[str, list[tuple[str, Optional[str], int, int, Optional[datetime]]]]]] = defaultdict(list)
    for (tid, ns), items in ns_checkpoints.items():
        thread_namespaces[tid].append((ns, items))

    orphan_write_threads = sum(1 for tid in writes_by_thread if tid not in thread_namespaces)

    ckpts_per_thread_list: list[float] = []
    ckpt_count_hist: Counter[str] = Counter()
    thread_age_days_list: list[float] = []
    thread_age_hist: Counter[str] = Counter()
    pending_interrupt_threads = 0
    completed_threads = 0
    unknown_age_threads = 0

    # Retention dry-run counters (used only when include_plan=True).
    effective_delete_days = max(keep_latest_days, delete_after_days)
    plan_counts = {
        "pending_interrupt_threads": 0,
        "pending_interrupt_checkpoints": 0,
        "pending_interrupt_writes": 0,
        "unknown_age_threads": 0,
        "recent_completed_threads": 0,
        "recent_completed_latest_checkpoints": 0,
        "expired_completed_threads": 0,
        "expired_completed_checkpoints": 0,
        "expired_completed_writes": 0,
        "recent_completed_intermediate_checkpoints": 0,
        "recent_completed_intermediate_writes": 0,
        "expired_payload_bytes": 0,
        "intermediate_payload_bytes": 0,
    }

    for tid, ns_list in thread_namespaces.items():
        thread_ckpt_count = 0
        thread_has_pending_interrupt = False
        latest_cids_by_ns: dict[str, str] = {}
        head_timestamps: list[datetime] = []
        thread_ck_blob_bytes = 0

        for ns, items in ns_list:
            thread_ckpt_count += len(items)
            latest_cid = _find_latest_checkpoint_id(items)
            latest_cids_by_ns[ns] = latest_cid
            head_writes = writes_by_ckpt.get((tid, ns, latest_cid), ())
            if any(ch == _INTERRUPT_CHANNEL for ch, _ in head_writes):
                thread_has_pending_interrupt = True

            latest_dt: Optional[datetime] = None
            for cid, _parent, ck_len, md_len, dt in items:
                thread_ck_blob_bytes += ck_len + md_len
                if cid == latest_cid:
                    latest_dt = dt
            if latest_dt is None:
                # Fallback to newest parseable timestamp within this namespace if head failed to parse.
                parsed_in_ns = [dt for *_rest, dt in items if dt is not None]
                if parsed_in_ns:
                    latest_dt = max(parsed_in_ns)
            if latest_dt is not None:
                head_timestamps.append(latest_dt)

        ckpts_per_thread_list.append(float(thread_ckpt_count))
        ckpt_count_hist[_bucket_checkpoints_per_thread(thread_ckpt_count)] += 1

        if thread_has_pending_interrupt:
            pending_interrupt_threads += 1
        else:
            completed_threads += 1

        thread_dt = max(head_timestamps) if head_timestamps else None
        age_days: Optional[float] = None
        if thread_dt is not None:
            age_days = max(0.0, (ref_now - thread_dt).total_seconds() / 86400.0)
            thread_age_days_list.append(age_days)
        else:
            unknown_age_threads += 1
        thread_age_hist[_bucket_age_days(age_days)] += 1

        if include_plan:
            thread_writes = writes_by_thread.get(tid, ())
            thread_write_count = len(thread_writes)
            thread_write_bytes = sum(sz for _ns, _cid, sz in thread_writes)

            if thread_has_pending_interrupt:
                plan_counts["pending_interrupt_threads"] += 1
                plan_counts["pending_interrupt_checkpoints"] += thread_ckpt_count
                plan_counts["pending_interrupt_writes"] += thread_write_count
            elif age_days is None:
                plan_counts["unknown_age_threads"] += 1
            elif age_days > effective_delete_days:
                plan_counts["expired_completed_threads"] += 1
                plan_counts["expired_completed_checkpoints"] += thread_ckpt_count
                plan_counts["expired_completed_writes"] += thread_write_count
                plan_counts["expired_payload_bytes"] += thread_ck_blob_bytes + thread_write_bytes
            else:
                plan_counts["recent_completed_threads"] += 1
                kept_here = len(latest_cids_by_ns)
                plan_counts["recent_completed_latest_checkpoints"] += kept_here
                intermediate_ckpts = max(0, thread_ckpt_count - kept_here)
                plan_counts["recent_completed_intermediate_checkpoints"] += intermediate_ckpts
                for ns, items in ns_list:
                    head_cid = latest_cids_by_ns[ns]
                    for cid, _parent, ck_len, md_len, _dt in items:
                        if cid != head_cid:
                            plan_counts["intermediate_payload_bytes"] += ck_len + md_len
                for w_ns, w_cid, w_len in thread_writes:
                    if w_cid != latest_cids_by_ns.get(w_ns):
                        plan_counts["recent_completed_intermediate_writes"] += 1
                        plan_counts["intermediate_payload_bytes"] += w_len

    oldest_dt = min(all_ts) if all_ts else None
    newest_dt = max(all_ts) if all_ts else None

    report: dict[str, Any] = {
        "schema_version": 1,
        "read_only": True,
        "deserialized_payloads": False,
        "analyzed_at_utc": ref_now.isoformat(),
        "database": {
            "path": str(resolved),
            "size_bytes": int(db_stat.st_size),
            "mtime_utc": datetime.fromtimestamp(db_stat.st_mtime, tz=timezone.utc).isoformat(),
            "wal": wal_info,
            "shm": shm_info,
            "pragmas": pragmas,
            "schema": schema,
        },
        "threads": {
            "thread_count": len(thread_namespaces),
            "pending_interrupt_threads": pending_interrupt_threads,
            "completed_threads": completed_threads,
            "threads_with_historical_interrupt_writes": len(interrupt_threads_historical),
            "unknown_age_threads": unknown_age_threads,
            "orphan_write_threads": orphan_write_threads,
        },
        "checkpoints": {
            "checkpoint_count": len(ckpt_rows),
            "writes_count": len(write_rows),
            "checkpoints_per_thread": {
                **_distribution_stats(ckpts_per_thread_list),
                "histogram": {k: ckpt_count_hist[k] for k in ("1", "2-5", "6-10", "11-20", "21+") if ckpt_count_hist[k]},
            },
            "payload_bytes": {
                "checkpoints_blob_bytes": total_ck_bytes,
                "metadata_blob_bytes": total_md_bytes,
                "writes_value_blob_bytes": total_write_bytes,
                "total_blob_bytes": total_ck_bytes + total_md_bytes + total_write_bytes,
            },
        },
        "age": {
            "timestamp_sources": dict(sorted(ts_sources.items())),
            "unparseable_checkpoint_timestamps": int(ts_sources.get("unparseable", 0)),
            "oldest_checkpoint_utc": oldest_dt.isoformat() if oldest_dt else None,
            "newest_checkpoint_utc": newest_dt.isoformat() if newest_dt else None,
            "oldest_age_days": round(max(0.0, (ref_now - oldest_dt).total_seconds() / 86400.0), 3) if oldest_dt else None,
            "newest_age_days": round(max(0.0, (ref_now - newest_dt).total_seconds() / 86400.0), 3) if newest_dt else None,
            "thread_age_days": {
                **_distribution_stats(thread_age_days_list),
                "histogram": {
                    k: thread_age_hist[k]
                    for k in ("<1d", "1-7d", "7-30d", "30-90d", ">90d", "unknown")
                    if thread_age_hist[k]
                },
            },
        },
    }

    if include_plan:
        total_del_ckpts = (
            plan_counts["expired_completed_checkpoints"]
            + plan_counts["recent_completed_intermediate_checkpoints"]
        )
        total_del_writes = (
            plan_counts["expired_completed_writes"]
            + plan_counts["recent_completed_intermediate_writes"]
        )
        total_del_bytes = (
            plan_counts["expired_payload_bytes"]
            + plan_counts["intermediate_payload_bytes"]
        )
        report["plan"] = {
            "read_only": True,
            "vacuum_executed": False,
            "policy": {
                "never_delete_pending_interrupts": True,
                "keep_latest_days": int(keep_latest_days),
                "delete_completed_after_days": int(delete_after_days),
                "effective_delete_completed_after_days": int(effective_delete_days),
                "unknown_age_policy": "preserve",
            },
            "would_preserve": {
                "pending_interrupt_threads": plan_counts["pending_interrupt_threads"],
                "pending_interrupt_checkpoints": plan_counts["pending_interrupt_checkpoints"],
                "pending_interrupt_writes": plan_counts["pending_interrupt_writes"],
                "unknown_age_threads": plan_counts["unknown_age_threads"],
                "recent_completed_threads": plan_counts["recent_completed_threads"],
                "recent_completed_latest_checkpoints": plan_counts["recent_completed_latest_checkpoints"],
            },
            "would_delete": {
                "expired_completed_threads": plan_counts["expired_completed_threads"],
                "expired_completed_checkpoints": plan_counts["expired_completed_checkpoints"],
                "expired_completed_writes": plan_counts["expired_completed_writes"],
                "recent_completed_intermediate_checkpoints": plan_counts["recent_completed_intermediate_checkpoints"],
                "recent_completed_intermediate_writes": plan_counts["recent_completed_intermediate_writes"],
                "total_checkpoints": total_del_ckpts,
                "total_writes": total_del_writes,
            },
            "estimated_reclaimable_freelist_bytes": pragmas["reclaimable_freelist_bytes"],
            "estimated_deleted_payload_bytes": total_del_bytes,
            "vacuum_recommended": bool(
                pragmas["freelist_ratio"] >= 0.25 or total_del_ckpts > 0
            ),
        }

    return report


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only LangGraph checkpoints.sqlite lifecycle inspection and dry-run retention planner."
    )
    parser.add_argument("path", nargs="?", help="Path to checkpoints.sqlite (optional if --db is provided)")
    parser.add_argument("--db", dest="db_opt", help="Path to checkpoints.sqlite (defaults to DATA_DIR/checkpoints.sqlite)")
    parser.add_argument(
        "--plan",
        action="store_true",
        help="Include dry-run retention counts (still strictly read-only).",
    )
    parser.add_argument(
        "--keep-latest-days",
        type=int,
        default=7,
        help="Keep the latest checkpoint per completed thread for at least N days (default: 7).",
    )
    parser.add_argument(
        "--delete-after-days",
        type=int,
        default=7,
        help="Delete completed threads older than X days in --plan mode (default: 7).",
    )
    parser.add_argument(
        "--now",
        default=None,
        help="Override reference UTC timestamp (ISO 8601) for deterministic age calculations.",
    )
    parser.add_argument(
        "--compact",
        action="store_true",
        help="Emit compact single-line JSON instead of indented JSON.",
    )
    args = parser.parse_args(argv)

    if args.path and args.db_opt:
        print("Error: specify either positional path or --db, not both.", file=sys.stderr)
        return 2

    target = Path(args.db_opt or args.path) if (args.db_opt or args.path) else _default_db_path()
    ref_now: Optional[datetime] = None
    if args.now:
        ref_now = _parse_iso_dt(args.now)
        if ref_now is None:
            print(f"Error: invalid ISO timestamp for --now: {args.now!r}", file=sys.stderr)
            return 2

    try:
        report = analyze_checkpoints(
            target,
            now=ref_now,
            include_plan=bool(args.plan),
            keep_latest_days=args.keep_latest_days,
            delete_after_days=args.delete_after_days,
        )
    except (FileNotFoundError, ValueError, sqlite3.Error) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(report, ensure_ascii=False, indent=None if args.compact else 2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
