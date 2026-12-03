"""V93-SEC-3: checkpoint (de)serialization must not construct arbitrary objects.

langgraph-checkpoint 2.0.21's JsonPlusSerializer writes a checkpoint in "json" mode whenever
msgpack cannot encode it, e.g. user text that contains a lone UTF-16 surrogate ("\ud800",
which a JSON request body can carry). On load, any dict shaped
{"lc": 2, "type": "constructor", "id": [module..., name], ...} is revived by importing that
module and CALLING that attribute with the stored args (GHSA-wwqv-p2pp-99h5 / CVE-2025-64439:
RCE if such a dict reaches graph state). The fix (major upgrade) is not taken in V9.3; the
app's checkpointer uses a serializer that revives only the stdlib/langgraph types the encoder
itself emits.
"""
import datetime
import warnings
from typing import TypedDict

import pytest

warnings.filterwarnings("ignore", message=".*allowed_objects.*")

from langgraph.graph import END, StateGraph  # noqa: E402

from app.graphs.sqlite_checkpointer import sqlite_saver_from_path  # noqa: E402

LONE_SURROGATE = "uploaded text \ud800 with a broken surrogate"
# Benign stand-in for a malicious callable: before the fix, loading this CALLED os.getcwd().
CRAFTED = {"lc": 2, "type": "constructor", "id": ["os", "getcwd"]}


@pytest.fixture
def saver(tmp_path):
    return sqlite_saver_from_path(tmp_path / "checkpoints.sqlite")


def test_user_text_forces_json_mode(saver):
    mode, _ = saver.serde.dumps_typed({"q": LONE_SURROGATE})
    assert mode == "json"  # precondition of the attack: if this changes, re-check the advisory


def test_crafted_constructor_is_not_called_on_load(saver):
    mode, blob = saver.serde.dumps_typed({"q": LONE_SURROGATE, "meta": [CRAFTED]})
    back = saver.serde.loads_typed((mode, blob))
    assert back["meta"][0] == CRAFTED  # stays plain data
    assert not isinstance(back["meta"][0], str)


@pytest.mark.parametrize("payload", [
    {"lc": 2, "type": "constructor", "id": ["subprocess", "list2cmdline"], "args": [["a"]]},
    {"lc": 2, "type": "constructor", "id": ["datetime", "datetime"], "method": "now"},
    {"lc": 2, "type": "constructor", "id": ["builtins", "set"], "method": "clear", "args": [[1]]},
])
def test_other_callables_and_methods_are_refused(saver, payload):
    mode, blob = saver.serde.dumps_typed({"q": LONE_SURROGATE, "x": payload})
    assert saver.serde.loads_typed((mode, blob))["x"] == payload


def test_types_the_encoder_emits_still_round_trip_in_json_mode(saver):
    import uuid
    from decimal import Decimal
    state = {
        "q": LONE_SURROGATE,
        "when": datetime.datetime(2026, 12, 3, 8, 0, tzinfo=datetime.timezone.utc),
        "day": datetime.date(2026, 12, 3),
        "span": datetime.timedelta(seconds=5),
        "id": uuid.UUID(int=7),
        "amount": Decimal("1.5"),
        "tags": {"a", "b"},
    }
    mode, blob = saver.serde.dumps_typed(state)
    assert mode == "json"
    back = saver.serde.loads_typed((mode, blob))
    # json mode itself cannot keep a lone surrogate (pre-existing, unrelated to SEC-3)
    assert {k: v for k, v in back.items() if k != "q"} == {k: v for k, v in state.items() if k != "q"}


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
    graph.invoke({"q": LONE_SURROGATE, "meta": [CRAFTED]}, config=cfg)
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
    mode, blob = saver.serde.dumps_typed({"q": LONE_SURROGATE, "x": payload})
    back = saver.serde.loads_typed((mode, blob))
    assert back["x"] == payload
    assert "must-not-leak" not in repr(back)


def test_lc1_langchain_document_still_revives(saver):
    from langchain_core.documents import Document
    doc = Document(page_content="đoạn văn", metadata={"page": 1})
    mode, blob = saver.serde.dumps_typed({"q": LONE_SURROGATE, "docs": [doc]})
    assert saver.serde.loads_typed((mode, blob))["docs"][0] == doc


# agy #243 P3: a paused query's Interrupt must keep its review payload in json mode.
def test_interrupt_round_trips_in_json_mode(saver):
    from langgraph.types import Interrupt
    intr = Interrupt(value={"type": "review", "answer": LONE_SURROGATE, "job_id": "j1"})
    mode, blob = saver.serde.dumps_typed({"q": LONE_SURROGATE, "i": [intr]})
    assert mode == "json"
    back = saver.serde.loads_typed((mode, blob))["i"][0]
    assert isinstance(back, Interrupt) and back.value["job_id"] == "j1"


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
