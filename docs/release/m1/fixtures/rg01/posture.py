"""M1 prototype. Not wired to any application or deployment command."""
from collections.abc import Callable, Mapping

YES = frozenset({"1", "true", "yes", "on"})
NO = frozenset({"0", "false", "no", "off"})
ROLES = frozenset({"web", "mindmap-worker"})

def assess(env: Mapping[str, str], *, expected_role: str) -> tuple[str, ...]:
    def value(key: str) -> str:
        return (env.get(key) or "").strip().lower()
    issues = []
    if expected_role not in ROLES or value("PROCESS_ROLE") != expected_role:
        issues.append("ROLE_UNVERIFIED")
    if value("AUTH_PROTECT_APP_APIS") not in YES:
        issues.append("AUTH_NOT_EXPLICITLY_ON")
    if value("HITL_ENABLED") not in NO:
        issues.append("HITL_NOT_EXPLICITLY_OFF")
    return tuple(issues)

def before_start(env: Mapping[str, str], *, expected_role: str,
                 start: Callable[[], None]) -> tuple[str, ...]:
    issues = assess(env, expected_role=expected_role)
    if not issues:
        start()
    return issues

def before_success(env: Mapping[str, str], *, expected_role: str,
                   liveness: bool, record: Callable[[], None]) -> tuple[str, ...]:
    issues = assess(env, expected_role=expected_role)
    if liveness is not True:
        issues += ("NOT_LIVE",)
    if not issues:
        record()
    return issues
