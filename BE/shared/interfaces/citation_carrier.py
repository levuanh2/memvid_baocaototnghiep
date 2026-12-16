"""Offline projection over a server-checked publication and independent generation inputs."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class SourceLocator:
    document_id: str
    chunk_id: str
    document_version: str
    source_unit_id: str


@dataclass(frozen=True, slots=True)
class GenerationBinding:
    stem: str
    chunk_id: str
    document_id: str
    document_version: str
    locator: SourceLocator


@dataclass(frozen=True, slots=True)
class CitationCarrier:
    locators: tuple[SourceLocator, ...]
    semantic_support: Literal["unknown"] = "unknown"


def _identifier(value: object) -> bool:
    return isinstance(value, str) and bool(value) and value.strip() == value


def project_citation_carrier(
    checked: Mapping[str, object],
    snapshot: tuple[GenerationBinding, ...] | None,
    *,
    document_versions: Mapping[str, str] | None,
) -> CitationCarrier | None:
    """Use only server-owned inputs. None means omit the whole additive carrier."""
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
        if not all(_identifier(value) for value in (
            row.stem, row.chunk_id, row.document_id, row.document_version, locator.source_unit_id,
        )):
            return None
        if ((row.document_id, row.chunk_id, row.document_version)
                != (locator.document_id, locator.chunk_id, locator.document_version)
                or document_versions.get(row.document_id) != row.document_version):
            return None
        legacy = (row.stem, row.chunk_id)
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
        if not _identifier(stem) or not _identifier(chunk_id):
            return None
        locator = by_checked_key.pop((stem, chunk_id), None)
        if locator is None:
            return None
        ordered.append(locator)
    return CitationCarrier(tuple(ordered))
