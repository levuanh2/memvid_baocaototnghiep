"""Tầng truy cập text DUY NHẤT cho chunk.

Thứ tự nguồn: (1) chunks.sqlite (runtime, ghi lúc ingest); (2) index.json inline `text`
(tương thích index cũ). append_to_index ghi cả hai nơi, nên (2) luôn là bản sao hợp lệ.
"""
from __future__ import annotations

import os
import sqlite3
import threading
from pathlib import Path
from typing import Iterable, Optional

_lock = threading.RLock()
# Round 3 PR-R3-04: one connection PER PATH. A single module-level handle was closed and
# reopened whenever the path changed, so an evaluation reading a private index copy and
# a production request in the same process kept swapping each other's handle.
_conns: dict[str, sqlite3.Connection] = {}


def _db_path() -> str:
    from app.domains.vectorstore import store
    return str(store.active_index_dir() / "chunks.sqlite")


def _get_conn() -> sqlite3.Connection:
    path = _db_path()
    with _lock:
        conn = _conns.get(path)
        if conn is not None:
            return conn
        os.makedirs(os.path.dirname(path), exist_ok=True)
        conn = sqlite3.connect(path, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE IF NOT EXISTS chunks (chunk_id INTEGER PRIMARY KEY, text TEXT)")
        conn.commit()
        _conns[path] = conn
        return conn


def open_paths() -> list[str]:
    with _lock:
        return sorted(_conns)


def init() -> None:
    _get_conn()


def reset_cache(index_dir=None) -> None:
    """Close cached handles: all of them, or only the one for `index_dir`."""
    with _lock:
        if index_dir is None:
            paths = list(_conns)
        else:
            paths = [str(Path(index_dir) / "chunks.sqlite")]
        for p in paths:
            conn = _conns.pop(p, None)
            if conn is not None:
                try: conn.close()
                except Exception: pass


def put_many(items: list[tuple[int, str]]) -> None:
    if not items:
        return
    from app.domains.vectorstore import store
    if store.index_override_active():
        raise RuntimeError("chunk_text_store: write refused under a read-only index override")
    with _lock:
        conn = _get_conn()
        conn.executemany(
            "INSERT OR REPLACE INTO chunks (chunk_id, text) VALUES (?, ?)",
            [(int(cid), str(t or "")) for cid, t in items],
        )
        conn.commit()


def _from_sqlite(chunk_id: int) -> Optional[str]:
    with _lock:
        conn = _get_conn()
        row = conn.execute("SELECT text FROM chunks WHERE chunk_id=?", (int(chunk_id),)).fetchone()
    return row[0] if row else None


def _from_inline(chunk_id: int) -> Optional[str]:
    from app.domains.vectorstore import store
    meta = store.load_meta() or {}
    entry = meta.get(str(int(chunk_id)))
    if not isinstance(entry, dict):
        return None
    return (entry.get("text") or "").strip() or None


def get_text(chunk_id: int) -> Optional[str]:
    t = _from_sqlite(chunk_id)
    if t is not None:
        return t
    return _from_inline(chunk_id)


def get_texts(ids: Iterable[int]) -> dict[int, str]:
    out: dict[int, str] = {}
    for cid in ids:
        t = get_text(int(cid))
        if t is not None:
            out[int(cid)] = t
    return out


def iter_all() -> Iterable[tuple[int, str]]:
    with _lock:
        conn = _get_conn()
        rows = conn.execute("SELECT chunk_id, text FROM chunks").fetchall()
    if rows:
        for cid, t in rows:
            yield int(cid), t or ""
        return
    # sqlite trống → fallback index.json inline (index cũ)
    from app.domains.vectorstore import store
    meta = store.load_meta() or {}
    for k, v in meta.items():
        if isinstance(k, str) and k.isdigit() and isinstance(v, dict):
            t = (v.get("text") or "").strip()
            if t:
                yield int(k), t


def mtime() -> float:
    p = _db_path()
    if os.path.exists(p):
        return os.path.getmtime(p)
    from app.domains.vectorstore import store
    meta = store.active_meta_path()
    return os.path.getmtime(meta) if os.path.exists(meta) else 0.0
