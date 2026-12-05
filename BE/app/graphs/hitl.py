"""HITL: read the review payload of a query graph paused at interrupt()."""
from __future__ import annotations

from typing import Any, Optional

INTERRUPT = "__interrupt__"


def pending_review(graph: Any, thread_id: str) -> Optional[dict]:
    """Payload of the pending interrupt, or None when the thread is not paused.

    langgraph 0.2.x does not put '__interrupt__' in the invoke result, so read get_state().
    A thread paused under 0.2.x keeps its interrupt as a pending write under the task id 0.2
    derived from trigger channel `<node>`; langgraph 1.x migrates that channel to
    `branch:to:<node>`, derives another task id and no longer attaches the write to the task
    (proven on tests/fixtures/checkpoints_lg0257_cp2021.sqlite). Fall back to the pending
    writes of the current checkpoint so such a review is not lost by the upgrade.
    """
    config = {"configurable": {"thread_id": thread_id}}
    try:
        st = graph.get_state(config)
    except Exception:
        return None
    if not getattr(st, "next", None):
        return None
    for task in getattr(st, "tasks", []) or []:
        intrs = getattr(task, "interrupts", None) or ()
        if intrs:
            return getattr(intrs[0], "value", None) or {}
    try:
        tup = graph.checkpointer.get_tuple(config)
    except Exception:
        return None
    for _task_id, channel, value in getattr(tup, "pending_writes", None) or ():
        if channel == INTERRUPT:
            intrs = value if isinstance(value, (list, tuple)) else [value]
            if intrs:
                return getattr(intrs[0], "value", None) or {}
    return None
