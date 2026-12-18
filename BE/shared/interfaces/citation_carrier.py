"""Offline projection over a server-checked publication and independent generation inputs."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal, TypeGuard


@dataclass(frozen=True, slots=True)
class SourceLocator:
    document_id: str
    chunk_id: str
    document_version: str
    source_unit_id: str


@dataclass(frozen=True, slots=True)
class GenerationBinding:
    """Captured physical identity; the original fixture used it as the display ID too."""

    stem: str
    chunk_id: str
    document_id: str
    document_version: str
    locator: SourceLocator


@dataclass(frozen=True, slots=True)
class DisplayGenerationBinding(GenerationBinding):
    """Generation captured a separate checked display ID and physical chunk ID."""

    display_chunk_id: str


@dataclass(frozen=True, slots=True)
class CitationCarrier:
    locators: tuple[SourceLocator, ...]
    semantic_support: Literal["unknown"] = "unknown"


def _identifier(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and bool(value) and value.strip() == value


def project_citation_carrier(
    checked: Mapping[str, object],
    snapshot: tuple[GenerationBinding, ...] | None,
    *,
    document_versions: Mapping[str, str] | None,
) -> CitationCarrier | None:
    """Use only server-owned inputs. None means omit the whole additive carrier."""
    return _project(checked, snapshot, document_versions, _identifier, _identifier)


def _project(
    checked: Mapping[str, object],
    snapshot: tuple[GenerationBinding, ...] | None,
    document_versions: Mapping[str, str] | None,
    identifier: Callable[[object], bool],
    display_identifier: Callable[[object], bool],
) -> CitationCarrier | None:
    if not isinstance(snapshot, tuple) or not isinstance(document_versions, Mapping):
        return None
    citations = checked.get("answer_citations")
    answer = checked.get("answer")
    if (checked.get("evidence_status") != "VERIFIED_PROVENANCE"
            or checked.get("answer_render_mode") != "checked_plaintext_v2"
            or not isinstance(answer, str) or not answer.strip()
            or not isinstance(citations, list) or not citations):
        return None

    by_checked_key: dict[tuple[str, str], SourceLocator] = {}
    physical_chunks: set[tuple[str, str]] = set()
    for row in snapshot:
        if not isinstance(row, GenerationBinding) or not isinstance(row.locator, SourceLocator):
            return None
        locator = row.locator
        if not all(identifier(value) for value in (
            row.stem, row.chunk_id, row.document_id, row.document_version, locator.source_unit_id,
        )):
            return None
        if ((row.document_id, row.chunk_id, row.document_version)
                != (locator.document_id, locator.chunk_id, locator.document_version)
                or document_versions.get(row.document_id) != row.document_version):
            return None
        display_id = row.display_chunk_id if isinstance(row, DisplayGenerationBinding) else row.chunk_id
        if not display_identifier(display_id):
            return None
        legacy = (row.stem, display_id)
        physical = (row.document_id, row.chunk_id)
        if legacy in by_checked_key or physical in physical_chunks:
            return None
        by_checked_key[legacy] = locator
        physical_chunks.add(physical)

    ordered = []
    for citation in citations:
        if not isinstance(citation, dict) or citation.keys() != {"stem", "chunk_id"}:
            return None
        stem, chunk_id = citation["stem"], citation["chunk_id"]
        if not identifier(stem) or not display_identifier(chunk_id):
            return None
        locator = by_checked_key.pop((stem, chunk_id), None)
        if locator is None:
            return None
        ordered.append(locator)
    return CitationCarrier(tuple(ordered))


# Explicit v2 identifier boundary shared with the Node fixture. Interior code
# points remain literal, including whitespace and decomposed Unicode sequences.
_V2_FORBIDDEN_EDGES = frozenset(
    "\u0009\u000a\u000b\u000c\u000d"
    "\u001c\u001d\u001e\u001f\u0020\u0085\u00a0\u1680"
    "\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a"
    "\u2028\u2029\u202f\u205f\u3000\ufeff"
)


def _fixture_id(value: object) -> TypeGuard[str]:
    return (isinstance(value, str) and 1 <= len(value) <= 256
            and value[0] not in _V2_FORBIDDEN_EDGES and value[-1] not in _V2_FORBIDDEN_EDGES)


def _display_id(value: object) -> bool:
    return isinstance(value, str) and 1 <= len(value) <= 12 and value.isascii() and value.isdecimal()


def fixture_locator_extension(
    checked: Mapping[str, object],
    snapshot: tuple[GenerationBinding, ...] | None,
    *,
    document_versions: Mapping[str, str] | None,
) -> dict[str, object]:
    """Serialize only the optional v2 fixture field. An empty dict leaves legacy output intact."""
    citations = checked.get("answer_citations")
    if (not isinstance(citations, list) or not 1 <= len(citations) <= 32
            or not isinstance(snapshot, tuple) or not 1 <= len(snapshot) <= 256):
        return {}
    answer = checked.get("answer")
    if not isinstance(answer, str) or all(char in _V2_FORBIDDEN_EDGES for char in answer):
        return {}
    carrier = _project(checked, snapshot, document_versions, _fixture_id, _display_id)
    if carrier is None:
        return {}
    return {"answer_citation_locators": {
        "version": "study-citation-locators-fixture-v2",
        "locators": [{"documentId": loc.document_id, "chunkId": loc.chunk_id,
                      "documentVersion": loc.document_version} for loc in carrier.locators],
    }}
