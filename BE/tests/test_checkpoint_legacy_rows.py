"""SEC-3 upgrade gate: checkpoints written by the deployed stack must still load and resume.

`tests/fixtures/checkpoints_lg0257_cp2021.sqlite` was written by langgraph 0.2.x +
langgraph-checkpoint 2.0.21 (the production pins before the upgrade) through
`sqlite_saver_from_path`, running `build_graph` below until it paused at `interrupt()`.
Its state holds a langchain `Document` and the pending interrupt carries a dict: the two
extension types found in 15,250 real local checkpoint rows (V9.3 scan). On any later
langgraph / checkpoint version the same rows must load, show the same state and resume.

Regenerate only on the OLD pins: python -m tests.test_checkpoint_legacy_rows <out.sqlite>
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import TypedDict

FIXTURE = Path(__file__).parent / "fixtures" / "checkpoints_lg0257_cp2021.sqlite"
CONFIG = {"configurable": {"thread_id": "legacy-thread-1"}}
QUESTION = "Khái niệm chính của chương 1 là gì?"
PAGE = "Chương 1 giới thiệu cấu trúc dữ liệu đồ thị và các phép duyệt."


class State(TypedDict, total=False):
    question: str
    docs: list
    answer: str


def build_graph(saver):
    from langchain_core.documents import Document
    from langgraph.graph import END, StateGraph
    from langgraph.types import interrupt

    def retrieve(state):
        return {"docs": [Document(page_content=PAGE, metadata={"source": "chuong1.pdf", "page": 3})]}

    def review(state):
        decision = interrupt({"question": state["question"], "n_docs": len(state["docs"])})
        return {"answer": f"{decision}:{state['docs'][0].metadata['page']}"}

    g = StateGraph(State)
    g.add_node("retrieve", retrieve)
    g.add_node("review", review)
    g.set_entry_point("retrieve")
    g.add_edge("retrieve", "review")
    g.add_edge("review", END)
    return g.compile(checkpointer=saver)


def _legacy_graph(tmp_path):
    from app.graphs.sqlite_checkpointer import sqlite_saver_from_path

    db = tmp_path / "checkpoints.sqlite"
    shutil.copyfile(FIXTURE, db)
    return build_graph(sqlite_saver_from_path(db))


# Three tests, not one, so CI reports each property on its own (SEC-3 compatibility report).
def test_legacy_checkpoint_state_loads(tmp_path):
    state = _legacy_graph(tmp_path).get_state(CONFIG)
    assert state.next == ("review",)
    assert state.values["question"] == QUESTION
    doc = state.values["docs"][0]
    assert type(doc).__name__ == "Document"
    assert doc.page_content == PAGE and doc.metadata == {"source": "chuong1.pdf", "page": 3}


def test_legacy_pending_interrupt_is_visible(tmp_path):
    """What the HITL gate reads (main._detect_query_interrupt -> hitl.pending_review). On 0.2 it
    comes from get_state().tasks; on 1.x the task id changed (trigger channel `retrieve` became
    `branch:to:review`), so it comes from the checkpoint's pending writes. Same payload on both."""
    from app.graphs.hitl import pending_review
    assert pending_review(_legacy_graph(tmp_path), "legacy-thread-1") == {"question": QUESTION, "n_docs": 1}


def test_legacy_interrupt_write_keeps_the_0_2_task_id(tmp_path):
    """Root cause, pinned: the stored write's task id is the 0.2 uuid5 over trigger `retrieve`."""
    import sqlite3
    from hashlib import sha1
    from uuid import UUID
    cp_id, task_id = sqlite3.connect(FIXTURE).execute(
        "select checkpoint_id, task_id from writes where channel = '__interrupt__'").fetchone()
    h = sha1(UUID(cp_id).bytes, usedforsecurity=False)
    h.update(b"".join(p.encode() for p in ("review", "2", "review", "__pregel_pull", "retrieve")))
    x = h.hexdigest()
    assert task_id == f"{x[:8]}-{x[8:12]}-{x[12:16]}-{x[16:20]}-{x[20:32]}"


def test_finished_thread_has_no_pending_review(tmp_path):
    from langgraph.types import Command
    from app.graphs.hitl import pending_review
    graph = _legacy_graph(tmp_path)
    graph.invoke(Command(resume="approved"), CONFIG)
    assert pending_review(graph, "legacy-thread-1") is None


def test_legacy_paused_thread_resumes_to_the_end(tmp_path):
    from langgraph.types import Command

    graph = _legacy_graph(tmp_path)
    out = graph.invoke(Command(resume="approved"), CONFIG)
    assert out["answer"] == "approved:3"
    assert graph.get_state(CONFIG).next == ()


if __name__ == "__main__":  # fixture generator, old pins only
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from app.graphs.sqlite_checkpointer import sqlite_saver_from_path

    out = Path(sys.argv[1])
    graph = build_graph(sqlite_saver_from_path(out))
    graph.invoke({"question": QUESTION}, CONFIG)
    assert graph.get_state(CONFIG).next == ("review",)
    print(f"wrote {out}")
