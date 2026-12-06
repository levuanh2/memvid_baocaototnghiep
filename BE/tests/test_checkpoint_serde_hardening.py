"""V93-SEC-3: checkpoint (de)serialization must not construct arbitrary objects.

langgraph-checkpoint 2.0.21's JsonPlusSerializer writes a checkpoint in "json" mode whenever
msgpack cannot encode it, and on load revives constructor-shaped dicts by importing and calling
what they name (GHSA-wwqv-p2pp-99h5 / CVE-2025-64439). Checkpoint 4.x no longer WRITES json mode,
but json rows written by the deployed 2.x stack stay in the database and are still LOADED. The
security invariant is therefore about loading json rows, on any version:
  * a constructor-shaped dict outside the exact allowlist stays plain data (nothing is called);
  * the types 2.x itself wrote (datetime via fromisoformat, uuid, Decimal, set, Interrupt,
    Document) revive to the same values on both pins.
The json rows below are either the real bytes the 2.0.21 encoder wrote
(`fixtures/checkpoint_json_rows_cp2021.json`, regenerate on the OLD pins only:
`python -m tests.test_checkpoint_serde_hardening <out.json>`) or a hand-made row of plain JSON,
which is exactly how 2.x serialises plain dicts. Details of the app-side path are kept in the
private QA record.
"""
import base64
import datetime
import json
import sys
import uuid
import warnings
from decimal import Decimal
from importlib.metadata import version
from pathlib import Path
from typing import TypedDict

import pytest

warnings.filterwarnings("ignore", message=".*allowed_objects.*")

from langgraph.graph import END, StateGraph  # noqa: E402

from app.graphs.sqlite_checkpointer import sqlite_saver_from_path  # noqa: E402

JSON_MODE_TEXT = "text msgpack cannot encode: \ud800"  # made checkpoint 2.x fall back to json mode
# Benign stand-in for a malicious callable: before the fix, loading this CALLED os.getcwd().
CRAFTED = {"lc": 2, "type": "constructor", "id": ["os", "getcwd"]}
JSON_ROWS = Path(__file__).parent / "fixtures" / "checkpoint_json_rows_cp2021.json"
# What the fixture rows were made from (besides the json-mode trigger text in "q").
ENCODER_TYPES = {
    "when": datetime.datetime(2026, 12, 3, 8, 0, tzinfo=datetime.timezone.utc),
    "day": datetime.date(2026, 12, 3),
    "span": datetime.timedelta(seconds=5),
    "id": uuid.UUID(int=7),
    "amount": Decimal("1.5"),
    "tags": {"a", "b"},
}
INTERRUPT_VALUE = {"type": "review", "answer": "bản nháp", "job_id": "j1"}
DOC_TEXT, DOC_META = "đoạn văn", {"page": 1}


@pytest.fixture
def saver(tmp_path):
    return sqlite_saver_from_path(tmp_path / "checkpoints.sqlite")


def json_row(obj) -> tuple:
    """A json-mode checkpoint row as 2.x wrote it for plain data (dicts, lists, str, numbers)."""
    return "json", json.dumps(obj).encode()


def legacy_row(name: str) -> tuple:
    return "json", base64.b64decode(json.loads(JSON_ROWS.read_text(encoding="utf-8"))[name])


def test_json_mode_is_written_only_by_checkpoint_2x(saver):
    """2.x: unencodable text forces json mode (the advisory's write path). 4.x: never json; the
    advisory then lives on only through legacy rows, which the tests below load explicitly."""
    mode, _ = saver.serde.dumps_typed({"q": JSON_MODE_TEXT})
    major = int(version("langgraph-checkpoint").split(".")[0])
    assert (mode == "json") if major < 3 else (mode != "json")


def test_crafted_constructor_is_not_called_on_load(saver):
    back = saver.serde.loads_typed(json_row({"q": "x", "meta": [CRAFTED]}))
    assert back["meta"][0] == CRAFTED  # stays plain data
    assert not isinstance(back["meta"][0], str)


@pytest.mark.parametrize("payload", [
    {"lc": 2, "type": "constructor", "id": ["subprocess", "list2cmdline"], "args": [["a"]]},
    {"lc": 2, "type": "constructor", "id": ["datetime", "datetime"], "method": "now"},
    {"lc": 2, "type": "constructor", "id": ["builtins", "set"], "method": "clear", "args": [[1]]},
    {"lc": 2, "type": "constructor", "id": ["builtins", "eval"], "args": ["1+1"]},
    {"lc": 2, "type": "constructor", "id": ["app", "graphs", "sqlite_checkpointer",
                                            "HardenedJsonPlusSerializer"]},
])
def test_other_callables_and_methods_are_refused(saver, payload):
    assert saver.serde.loads_typed(json_row({"x": payload}))["x"] == payload


def test_types_2x_wrote_in_json_mode_still_revive(saver):
    back = saver.serde.loads_typed(legacy_row("encoder_types"))
    # json mode itself cannot keep the trigger character (pre-existing, unrelated to SEC-3)
    assert {k: v for k, v in back.items() if k != "q"} == ENCODER_TYPES


def test_msgpack_mode_is_unchanged(saver):
    state = {"q": "plain text", "meta": [CRAFTED], "n": 3}
    mode, blob = saver.serde.dumps_typed(state)
    assert mode == "msgpack"
    assert saver.serde.loads_typed((mode, blob)) == state


class _S(TypedDict):
    q: str
    meta: list


def test_graph_get_state_does_not_revive(saver):
    """The path main._detect_query_interrupt takes: invoke, then get_state reads the checkpoint."""
    g = StateGraph(_S)
    g.add_node("echo", lambda s: {"q": s["q"]})
    g.set_entry_point("echo")
    g.add_edge("echo", END)
    graph = g.compile(checkpointer=saver)
    cfg = {"configurable": {"thread_id": "sec3"}}
    graph.invoke({"q": JSON_MODE_TEXT, "meta": [CRAFTED]}, config=cfg)
    meta = graph.get_state(cfg).values["meta"]
    assert meta == [CRAFTED]


# agy #243 P2: lc=1 dicts go to langchain_core's Reviver, which resolves "secret" ids from the
# process environment and raises on "not_implemented". Neither may come back from a checkpoint.
@pytest.mark.parametrize("payload", [
    {"lc": 1, "type": "secret", "id": ["SEC3_TEST_SECRET"]},
    {"lc": 1, "type": "secret", "id": []},
    {"lc": 1, "type": "not_implemented", "id": ["x"]},
])
def test_lc1_secret_and_not_implemented_stay_plain_data(saver, monkeypatch, payload):
    monkeypatch.setenv("SEC3_TEST_SECRET", "must-not-leak")
    back = saver.serde.loads_typed(json_row({"x": payload}))
    assert back["x"] == payload
    assert "must-not-leak" not in repr(back)


def test_lc1_langchain_document_written_by_2x_still_revives(saver):
    from langchain_core.documents import Document
    assert saver.serde.loads_typed(legacy_row("document"))["docs"][0] == Document(
        page_content=DOC_TEXT, metadata=DOC_META)


# agy #243 P3: a paused query's Interrupt must keep its review payload in json mode.
def test_interrupt_written_by_2x_in_json_mode_revives(saver):
    from langgraph.types import Interrupt
    back = saver.serde.loads_typed(legacy_row("interrupt"))["i"][0]
    assert isinstance(back, Interrupt) and back.value == INTERRUPT_VALUE


# Codex #243 P2: msgpack checkpoints carry extension types the stock loader turns into
# import-and-call. Only a raw checkpoint write can plant one (post-compromise), but the saver
# boundary refuses untrusted targets in msgpack mode too.
def _ext(code, *tup):
    import msgpack
    return msgpack.ExtType(code, msgpack.packb(tup))


CALLS = []


def _record(*args, **kwargs):
    CALLS.append((args, kwargs))
    return "called"


class _Recorder:
    def __init__(self, *args, **kwargs):
        CALLS.append((args, kwargs))

    @classmethod
    def now(cls, *args):
        CALLS.append(args)
        return "called"


@pytest.mark.parametrize("ext", [
    (0, __name__, "_record", "a"),             # a plain function, untrusted module
    (1, __name__, "_record", ["a"]),
    (2, __name__, "_record", {"k": "v"}),
    (1, __name__, "_Recorder", ["a"]),         # a class, but not in a trusted module
    (3, __name__, "_Recorder", "a", "now"),    # method call on an untrusted class
    (3, "datetime", "datetime", "2026-01-01", "now"),  # trusted class, method not allowed
    (0, "builtins", "eval", "1+1"),            # builtins beyond set/frozenset
    # Codex re-review: a class in the app's own package is not enough either.
    (2, "app.graphs.sqlite_checkpointer", "HardenedJsonPlusSerializer", {}),
    (5, "app.graphs.sqlite_checkpointer", "HardenedJsonPlusSerializer", {}, "model_validate_json"),
])
def test_msgpack_untrusted_extension_is_not_called(saver, ext):
    import msgpack
    CALLS.clear()
    code, *tup = ext
    back = saver.serde.loads_typed(("msgpack", msgpack.packb({"x": _ext(code, *tup)})))
    assert back["x"] is None and CALLS == []


def test_msgpack_untrusted_extension_nested_in_trusted_type_stays_inert(saver):
    import msgpack
    CALLS.clear()
    inner = _ext(0, __name__, "_record", "a")
    blob = msgpack.packb({"s": msgpack.ExtType(0, msgpack.packb(("builtins", "frozenset", [inner]), default=lambda o: o))})
    back = saver.serde.loads_typed(("msgpack", blob))
    assert back["s"] == frozenset({None}) and CALLS == []


def test_msgpack_round_trip_of_app_state_types(saver):
    import uuid
    from decimal import Decimal
    from collections import deque
    from langchain_core.documents import Document
    from langgraph.types import Interrupt, Send
    state = {"d": datetime.datetime(2026, 12, 3, 9, 30, tzinfo=datetime.timezone.utc), "day": datetime.date(2026, 12, 3),
             "td": datetime.timedelta(seconds=5), "u": uuid.uuid4(), "dec": Decimal("1.5"), "s": {1, 2}, "dq": deque([1]),
             "doc": Document(page_content="đoạn", metadata={"p": 1}), "send": Send("node", {"a": 1}),
             "intr": Interrupt(value={"type": "review", "job_id": "j1"})}
    mode, blob = saver.serde.dumps_typed(state)
    assert mode == "msgpack"
    back = saver.serde.loads_typed((mode, blob))
    for k in state:
        assert back[k] == state[k], k


if __name__ == "__main__":  # json-row fixture generator: OLD pins (checkpoint 2.0.21) only
    from langchain_core.documents import Document
    from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
    from langgraph.types import Interrupt

    serde = JsonPlusSerializer()  # the stock encoder the deployed stack used
    rows = {
        "encoder_types": {"q": JSON_MODE_TEXT, **ENCODER_TYPES},
        "interrupt": {"q": JSON_MODE_TEXT, "i": [Interrupt(value=INTERRUPT_VALUE)]},
        "document": {"q": JSON_MODE_TEXT, "docs": [Document(page_content=DOC_TEXT, metadata=DOC_META)]},
    }
    out = {}
    for name, obj in rows.items():
        mode, blob = serde.dumps_typed(obj)
        assert mode == "json", (name, mode)
        out[name] = base64.b64encode(blob).decode()
    Path(sys.argv[1]).write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {sys.argv[1]}")
