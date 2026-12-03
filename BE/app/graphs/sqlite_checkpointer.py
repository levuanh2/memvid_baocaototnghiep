"""SqliteSaver.from_conn_string là context manager — không dùng làm checkpointer trực tiếp cho compile()."""

from __future__ import annotations

import importlib
import inspect
import sqlite3
from pathlib import Path
from typing import Any

import msgpack
from langgraph.checkpoint.serde import jsonplus as _jp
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

    def loads_typed(self, data: tuple[str, bytes]) -> Any:
        if data[0] == "msgpack":
            return msgpack.unpackb(data[1], ext_hook=_guarded_ext_hook, strict_map_key=False)
        return super().loads_typed(data)


# msgpack mode (Codex #243 P2): the stock `_msgpack_ext_hook` imports and calls whatever module /
# name an extension payload names. Only a raw checkpoint write can plant one (post-compromise,
# CVE-2026-28277 class), but refuse it here too: the target must be a CLASS in a trusted module
# (stdlib value types, langgraph, langchain_core, this app), plus re.compile; the only method call
# the encoder writes is datetime's fromisoformat. Refused or failing payloads load as None.
_EXT_EXACT = {("builtins", "set"), ("builtins", "frozenset"), ("collections", "deque"), ("re", "compile")}
_EXT_MODULES = {"datetime", "uuid", "decimal", "zoneinfo", "ipaddress", "pathlib"}
_EXT_PREFIXES = ("langgraph.", "langchain_core.", "app.", "services.", "shared.")


def _ext_target(module: Any, name: Any) -> Any:
    if not (isinstance(module, str) and isinstance(name, str)):
        return None
    if (module, name) not in _EXT_EXACT and module not in _EXT_MODULES and not module.startswith(_EXT_PREFIXES):
        return None
    try:
        target = getattr(importlib.import_module(module), name)
    except Exception:
        return None
    return target if inspect.isclass(target) or (module, name) == ("re", "compile") else None


def _guarded_ext_hook(code: int, data: bytes) -> Any:
    try:
        tup = msgpack.unpackb(data, ext_hook=_guarded_ext_hook, strict_map_key=False)
        target = _ext_target(tup[0], tup[1])
    except Exception:
        return None
    if target is None:
        return None
    try:
        if code == _jp.EXT_CONSTRUCTOR_SINGLE_ARG:
            return target(tup[2])
        if code == _jp.EXT_CONSTRUCTOR_POS_ARGS:
            return target(*tup[2])
        if code == _jp.EXT_CONSTRUCTOR_KW_ARGS:
            return target(**tup[2])
        if code == _jp.EXT_METHOD_SINGLE_ARG:
            if tup[0] == "datetime" and tup[3] == "fromisoformat":
                return target.fromisoformat(tup[2])
            return None
        if code in (_jp.EXT_PYDANTIC_V1, _jp.EXT_PYDANTIC_V2):
            try:
                return target(**tup[2])
            except Exception:
                build = target.construct if code == _jp.EXT_PYDANTIC_V1 else target.model_construct
                return build(**tup[2])
    except Exception:
        return None
    return None


def sqlite_saver_from_path(db_path: Path) -> SqliteSaver:
    conn = sqlite3.connect(str(db_path), check_same_thread=False, timeout=5.0)
    # busy_timeout: tolerate cross-process/-container writers on the shared DB.
    conn.execute("PRAGMA busy_timeout=5000")
    return SqliteSaver(conn, serde=HardenedJsonPlusSerializer())
