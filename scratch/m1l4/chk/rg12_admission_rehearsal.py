"""RG-12: validate order of a synthetic activation/restore/rollback trace.

No side effects or environment access. The trace must come from a separately
qualified observer before this checker can be used as engineering evidence.
"""
from collections.abc import Iterable

_ROLES = frozenset({"web", "rq-consumer", "guided-worker"})
_THREAD_ROLES = frozenset({"web", "guided-worker"})
_OPERATIONS = frozenset({"activate", "restore", "rollback"})


def admission_verdict(
    operation: str,
    instances: dict[str, str],
    events: Iterable[tuple[str, str, str, bool]],
    *, topology: str = "rq",
) -> str:
    """Events are (kind, role, instance ID, passed); empty role/ID is global."""
    if topology not in ("thread", "rq"):
        return "invalid_topology"
    roles = _THREAD_ROLES if topology == "thread" else _ROLES
    if operation not in _OPERATIONS or set(instances) != roles:
        return "invalid_plan"
    if any(not isinstance(v, str) or not v for v in instances.values()):
        return "invalid_plan"
    if len(set(instances.values())) != len(instances):
        return "invalid_plan"

    started = set()
    ready = set()
    restored = False
    admitted = False
    for kind, role, identity, passed in events:
        if admitted:
            return "unexpected_event_after_admission"
        if type(passed) is not bool:
            return "invalid_receipt"
        if kind == "restore_complete":
            if role or identity or operation != "restore" or restored or started or not passed:
                return "invalid_restore_boundary"
            restored = True
            continue
        if kind == "traffic_open":
            if role or identity or not passed:
                return "invalid_receipt"
            if ready != roles:
                return "traffic_before_readiness"
            admitted = True
            continue
        if role not in instances or instances[role] != identity:
            return "wrong_instance"
        if kind == "start_isolated":
            if not passed or role in started or (operation == "restore" and not restored):
                return "invalid_start_boundary"
            started.add(role)
        elif kind == "ready":
            if role not in started:
                return "readiness_before_start"
            if passed:
                ready.add(role)
            else:
                ready.discard(role)
        elif kind != "liveness" or role not in started:
            return "invalid_receipt"
    return "ordered_simulated_admission" if admitted else "traffic_remained_closed"
