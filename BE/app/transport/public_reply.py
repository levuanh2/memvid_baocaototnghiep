"""Public result and its full, generation-bound source evidence."""
from dataclasses import dataclass

from shared.interfaces.rag import PublicRegistryScope
from shared.interfaces.retriever import PublicRetrievedChunk


@dataclass(frozen=True, slots=True)
class PublicReply:
    scope: PublicRegistryScope
    manifest_sha256: str
    all_sources: tuple[PublicRetrievedChunk, ...]
    units: tuple[bytes, ...]
