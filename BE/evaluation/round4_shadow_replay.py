"""Synthetic-only evidence for deterministic replay of an offline shadow decision."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from hashlib import sha256
import json
from types import MappingProxyType
from typing import TypeVar

from evaluation import round4_shadow as router
from evaluation.round4_shadow_execution import ShadowReason, ShadowRoute, _recommend, run_legacy_with_shadow
from shared.interfaces.rag import AuthorizedScope


T = TypeVar("T")
REPLAY_VERSION = "r4-synthetic-replay-v1"
_CASES = MappingProxyType({
    "summary-v1": ("Tóm tắt tài liệu này.", None),
    "followup-unresolved-v1": ("Còn cái đó thì sao?", None),
    "followup-resolved-v1": ("Còn cái đó thì sao?", "Định nghĩa quang hợp là gì?"),
})


class ScopeState(StrEnum):
    UNKNOWN = "unknown"
    ENUMERATED = "enumerated"


@dataclass(frozen=True, slots=True)
class FixtureReplayRecord:
    replay_version: str
    router_version: str
    case_id: str
    scope_state: ScopeState
    source_count: int | None
    input_digest: str
    would_route: ShadowRoute
    actual_route: ShadowRoute
    route_reason: ShadowReason


def _case_inputs(case_id: str) -> tuple[str, str | None]:
    if type(case_id) is not str or case_id not in _CASES:
        raise ValueError("unknown synthetic replay case")
    return _CASES[case_id]


def _scope_count(scope: AuthorizedScope | None) -> int | None:
    if type(scope) is not AuthorizedScope or (scope.all_sources and not scope.auth_protected):
        return None  # no identity information is copied to the replay record
    return len(scope.source_stems)


def _digest(case_id: str, count: int | None) -> str:
    # This is only a consistency check for code-owned synthetic inputs, not
    # anonymization, authorization, a signature, or a way to recover text.
    encoded = json.dumps(
        [REPLAY_VERSION, router.ROUTER_VERSION, case_id, _case_inputs(case_id), count],
        ensure_ascii=False, separators=(",", ":"),
    ).encode("utf-8")
    return sha256(encoded).hexdigest()


def observe_fixture(
    legacy: Callable[[], T], *, case_id: str, scope: AuthorizedScope | None,
) -> tuple[T, FixtureReplayRecord]:
    """Adapted runner has no untrusted source-list/count or arbitrary-text input."""
    query, rewrite = _case_inputs(case_id)
    count = _scope_count(scope)
    result, observation = run_legacy_with_shadow(
        legacy, query=query, rewritten_query=rewrite, selected_source_count=count or 0,
    )
    return result, FixtureReplayRecord(
        REPLAY_VERSION, observation.router_version, case_id,
        ScopeState.UNKNOWN if count is None else ScopeState.ENUMERATED,
        count, _digest(case_id, count), observation.would_route, observation.actual_route,
        observation.route_reason,
    )


def replay_fixture(record: FixtureReplayRecord) -> tuple[ShadowRoute, ShadowReason]:
    """Recompute route/reason without running legacy, retrieval or generation."""
    if type(record) is not FixtureReplayRecord or (
        record.replay_version != REPLAY_VERSION or record.router_version != router.ROUTER_VERSION
    ):
        raise ValueError("unsupported synthetic replay version")
    query, rewrite = _case_inputs(record.case_id)
    count = record.source_count
    if not (
        (record.scope_state is ScopeState.UNKNOWN and count is None)
        or (record.scope_state is ScopeState.ENUMERATED and type(count) is int and count >= 0)
    ):
        raise ValueError("invalid synthetic replay scope metadata")
    if record.input_digest != _digest(record.case_id, count):
        raise ValueError("synthetic replay input digest mismatch")
    result = _recommend(query, count or 0, rewrite, router.EvidenceState.NOT_ASSESSED, None)
    expected = (record.would_route, record.route_reason)
    if (
        record.actual_route is not ShadowRoute.LEGACY
        or result.would_route is not expected[0] or result.route_reason is not expected[1]
    ):
        raise ValueError("synthetic replay decision mismatch")
    return result.would_route, result.route_reason
