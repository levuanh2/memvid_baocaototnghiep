"""Offline, authenticated retrieval experiment only. Never a publication decision.

The caller owns the query state, current scope and version. The draft supplies
only untrusted references. Matching proves membership, never semantic support
or completeness of the draft's annotations. No answer or snippet is emitted.
"""
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from app.graphs import evidence_gate as gate
from shared.interfaces.rag import AuthorizedScope


@dataclass(frozen=True)
class CitationCheck:
    status: str
    references: tuple[tuple[str, str], ...] = ()


def check_draft(
    state: Mapping[str, Any],
    payload: Mapping[str, Any],
    *,
    current_scope: AuthorizedScope,
    live_index_version: str | None,
    references: object = None,
    structured: bool = False,
) -> CitationCheck:
    """Keep legacy checks as a veto. Only explicit True enables the sidecar.

    References use exact server (stem, chunk_id) keys, including legacy:N.
    No normalization, positional fallback, or model-provided verdicts.
    """
    result = gate.evaluate_query_state(
        state, payload, auth_enabled=True, live_index_version=live_index_version,
    )
    if result.status != gate.VERIFIED_PROVENANCE or structured is False:
        return CitationCheck(result.status)

    rejected = CitationCheck(gate.UNVERIFIED)
    answer = payload.get("answer")
    if (structured is not True or not isinstance(current_scope, AuthorizedScope)
            or type(answer) is not str or not answer.strip()
            or state.get("authorized_scope") != current_scope.to_dict()
            or state.get("cache_scope") != current_scope.cache_scope
            or not isinstance(live_index_version, str) or not live_index_version.strip()
            or state.get("index_version_at_retrieval") != live_index_version
            or type(references) is not list or not 1 <= len(references) <= 32):
        return rejected

    counts = Counter(result.allowed_citations)
    server_keys = {key: key for key in counts}
    checked = []
    for row in references:
        if type(row) is not dict or row.keys() != {"stem", "chunk_id"}:
            return rejected
        key = (row["stem"], row["chunk_id"])
        if any(type(v) is not str or not 1 <= len(v) <= 256 or v != v.strip() or "\ufeff" in (v[0], v[-1]) for v in key):
            return rejected
        if counts.pop(key, 0) != 1:
            return rejected
        checked.append(server_keys[key])
    return CitationCheck(result.status, tuple(checked))
