"""SEC-04 S2–S5 offline contract; not wired to any HTTP, job or graph path.

An enumerated authorization grant deliberately does not confer transport rights.
Only a future reviewed registry adapter may produce trusted rows. The lease,
visibility revision, segregated store and egress gates remain independently
required. This module does not alter legacy query_scope or AuthorizedScope.
"""
from __future__ import annotations

from dataclasses import InitVar, dataclass, field
from typing import Iterable, Protocol

from shared.source_id import canonical_source_stem


@dataclass(frozen=True, slots=True)
class RegistryRow:
    """A trusted registry projection; visibility must be an explicit public value."""

    source_stem: str
    visibility: str


class PublicRegistry(Protocol):
    def read(self) -> Iterable[RegistryRow]: ...


_TRUSTED_BUILD = object()


def _is_canonical(stem: object) -> bool:
    # Authorization operates on canonical registry identities, not filenames or aliases.
    return type(stem) is str and bool(stem) and stem == canonical_source_stem(stem)


class ScopeDenied(ValueError):
    """No grant can be made for the requested selection."""


@dataclass(frozen=True, slots=True)
class PublicScope:
    """Enumerated anonymous membership only; empty always means no access."""

    source_stems: frozenset[str]
    _token: InitVar[object] = field(default=None, repr=False, kw_only=True)

    def __post_init__(self, _token: object) -> None:
        if _token is not _TRUSTED_BUILD:
            raise ScopeDenied("unverified_scope")

    def allows(self, stem: object) -> bool:
        return _is_canonical(stem) and stem in self.source_stems


def resolve_public_scope(
    registry: PublicRegistry, *, picked: Iterable[str] = (),
) -> PublicScope:
    """Resolve only server-provided public stems, failing closed on unknown.

    Ambiguous duplicate identifiers with different visibility are denied.
    No client-supplied visibility, optional magic source, or corpus fallback.
    """
    if isinstance(picked, (str, bytes)):
        raise ScopeDenied("invalid_selection")
    try:
        requested = tuple(picked)
        if any(not _is_canonical(s) for s in requested):
            raise ScopeDenied("invalid_selection")
    except TypeError as exc:
        raise ScopeDenied("invalid_selection") from exc

    visibility: dict[str, bool] = {}
    try:
        for row in registry.read():
            if type(row) is not RegistryRow or not _is_canonical(row.source_stem):
                raise ValueError("invalid registry row")
            stem = row.source_stem
            public = type(row.visibility) is str and row.visibility == "public"
            visibility[stem] = visibility.get(stem, True) and public
    except Exception:
        # Includes a registry that fails midway; discard the entire partial read.
        visibility.clear()
    eligible = frozenset(stem for stem, public in visibility.items() if public)
    selected = frozenset(requested)
    if not selected <= eligible:
        raise ScopeDenied("forbidden_source")
    return PublicScope(selected if selected else eligible, _token=_TRUSTED_BUILD)


def check_public_selection(scope: PublicScope | None, selected: Iterable[str]) -> None:
    """Before retrieval, an empty grant or selection cannot mean whole corpus."""
    if not isinstance(scope, PublicScope):
        raise ScopeDenied("scope_missing")
    if isinstance(selected, (str, bytes)):
        raise ScopeDenied("scope_invalid")
    try:
        values = tuple(selected)
    except TypeError as exc:
        raise ScopeDenied("scope_invalid") from exc
    if not values:
        # The legacy retriever interprets any empty filter as whole corpus.
        # Empty grant is an abstention, never permission to invoke retrieval.
        raise ScopeDenied("scope_expanded_to_corpus" if scope.source_stems else "scope_empty")
    if any(not scope.allows(stem) for stem in values):
        raise ScopeDenied("scope_source_outside")


def public_evidence_violations(
    scope: PublicScope | None, stems: Iterable[object],
) -> int:
    """No timestamp alias or corpus bypass; absent grant permits no evidence."""
    return sum(
        not isinstance(scope, PublicScope) or not scope.allows(stem)
        for stem in stems
    )
