"""SqliteSaver.from_conn_string là context manager — không dùng làm checkpointer trực tiếp cho compile()."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver

# V93-SEC-3 (GHSA-wwqv-p2pp-99h5 / CVE-2025-64439): langgraph-checkpoint 2.0.21 falls back to
# "json" mode when msgpack cannot encode the state (e.g. user text with a lone surrogate), and on
# load it imports and CALLS whatever {"lc": 2, "type": "constructor", "id": [...]} names. Revive
# only the stdlib / langgraph types JsonPlusSerializer itself writes, with the method it writes;
# anything else stays plain data. Removable once langgraph-checkpoint >= 3 (see SEC-3 matrix).
_SAFE_CONSTRUCTORS = {
    ("datetime", "datetime"): {"fromisoformat"},
    ("datetime", "date"): {None},
    ("datetime", "time"): {None},
    ("datetime", "timedelta"): {None},
    ("datetime", "timezone"): {None},
    ("zoneinfo", "ZoneInfo"): {None},
    ("uuid", "UUID"): {None},
    ("decimal", "Decimal"): {None},
    ("builtins", "set"): {None},
    ("builtins", "frozenset"): {None},
    ("collections", "deque"): {None},
    ("langgraph.types", "Send"): {None}, ("langgraph.types", "Interrupt"): {None},
    ("langgraph.constants", "Send"): {None},
}


class HardenedJsonPlusSerializer(JsonPlusSerializer):
    def _reviver(self, value: dict[str, Any]) -> Any:
        # lc=1 goes to langchain_core's Reviver: "secret" reads os.environ, "not_implemented"
        # raises. A checkpoint never legitimately holds either; keep them as plain data.
        if value.get("lc") == 1 and value.get("type") in ("secret", "not_implemented"):
            return value
        if value.get("lc") == 2 and value.get("type") == "constructor":
            ident = value.get("id")
            if not isinstance(ident, list) or len(ident) < 2 or not all(isinstance(p, str) for p in ident):
                return value
            allowed = _SAFE_CONSTRUCTORS.get((".".join(ident[:-1]), ident[-1]))
            method = value.get("method")
            if allowed is None or not (method is None or isinstance(method, str)) or method not in allowed:
                return value
        return super()._reviver(value)


def sqlite_saver_from_path(db_path: Path) -> SqliteSaver:
    conn = sqlite3.connect(str(db_path), check_same_thread=False, timeout=5.0)
    # busy_timeout: tolerate cross-process/-container writers on the shared DB.
    conn.execute("PRAGMA busy_timeout=5000")
    return SqliteSaver(conn, serde=HardenedJsonPlusSerializer())
