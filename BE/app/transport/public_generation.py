"""Default-off, in-process generated-result qualification contract.

No product route, graph/checkpoint wiring, provider, cache or legacy publication
is installed. A trusted, explicitly injected generator is a text-only consumer
of the selected context, not an authority for its sources. Semantic support is
a separate concern from this source/manifest and transport-grant contract.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from uuid import UUID

from app.domains.retrieval.public_manifest import PublicManifest
from app.transport.public_reply import PublicReply
from shared.interfaces.rag import PublicRegistryScope
from shared.interfaces.retriever import PublicRetrievedChunk


@dataclass(frozen=True, slots=True)
class PublicGenerationRequest:
    """Explicit selection, never implicit all-document or stem-based scope."""

    question: str
    document_ids: tuple[str, ...]
    top_k: int = 6

    def __post_init__(self):
        if (type(self.question) is not str or not 0 < len(self.question) <= 512
                or self.question.strip() != self.question
                or any(ord(c) < 32 or ord(c) == 127 for c in self.question)
                or type(self.document_ids) is not tuple
                or not 0 < len(self.document_ids) <= 128
                or any(type(d) is not str or str(UUID(d)) != d for d in self.document_ids)
                or tuple(sorted(set(self.document_ids))) != self.document_ids
                or type(self.top_k) is not int or not 1 <= self.top_k <= 50):
            raise ValueError("PUBLIC_GENERATION_REQUEST_INVALID")


@dataclass(frozen=True, slots=True)
class _SourceCarrier:
    """One request's immutable authoritative dependency set and exact context."""

    scope: PublicRegistryScope
    manifest: PublicManifest
    all_sources: tuple[PublicRetrievedChunk, ...]
    context: tuple[PublicRetrievedChunk, ...]

    def __post_init__(self):
        if (type(self.scope) is not PublicRegistryScope or self.scope.denied
                or not self.scope.documents or type(self.manifest) is not PublicManifest
                or self.manifest.generation != self.scope.generation
                or type(self.all_sources) is not tuple or not self.all_sources
                or type(self.context) is not tuple or not self.context):
            raise ValueError("PUBLIC_GENERATION_SOURCE_MISMATCH")
        selected = set(self.scope.documents)
        docs = {(d, rev) for d, rev, _ in selected}
        if not docs.issubset(self.manifest.documents):
            raise ValueError("PUBLIC_GENERATION_SOURCE_MISMATCH")
        # Every selected chunk in the verified manifest, not just the retrieved
        # hits or cited rows. The ranking and no-hit decision use the full scope.
        expected = {c.chunk_id for c in self.manifest.chunks
                    if (c.document_id, c.visibility_revision) in docs}
        if any(type(r) is not PublicRetrievedChunk for r in self.all_sources + self.context):
            raise ValueError("PUBLIC_GENERATION_SOURCE_MISMATCH")
        by_id = {r.chunk_id: r for r in self.all_sources}
        if (len(by_id) != len(self.all_sources) or set(by_id) != expected
                or {(r.document_id, r.visibility_revision, r.video_stem)
                    for r in self.all_sources} != selected
                or not all(self.manifest.supports(r) for r in self.all_sources)
                or len({r.chunk_id for r in self.context}) != len(self.context)
                or any(by_id.get(r.chunk_id) != r for r in self.context)):
            raise ValueError("PUBLIC_GENERATION_SOURCE_MISMATCH")


@dataclass(frozen=True, slots=True)
class _Generated:
    carrier: _SourceCarrier
    text: str


class PublicGenerationQualifier:
    """Trusted one-shot retrieval -> generation -> serialization, no fallback.

    The callable is explicitly injected trusted code; only the validated
    question and immutable selected context reach it. It returns plain text,
    not a proof, arbitrary response bytes, or a replacement source carrier.
    This is not an isolation sandbox for arbitrary Python or an answer verifier.
    """

    def __init__(self, service, generate, *, enabled: bool = False):
        self._service = service
        self._generate = generate
        self._enabled = enabled is True

    def __call__(self, request: PublicGenerationRequest) -> PublicReply | None:
        if not self._enabled or type(request) is not PublicGenerationRequest:
            return None
        try:
            carrier = self._retrieve(request)
            if carrier is None:
                return None
            text = self._generate(request.question, carrier.context)
            if type(text) is not str or not text.strip() or len(text) > 65536:
                return None
            # Keep the original carrier with the generated text. The generator
            # is never allowed to return its own evidence or manifest.
            return self._serialize(_Generated(carrier, text))
        except Exception:
            return None

    def _retrieve(self, request: PublicGenerationRequest) -> _SourceCarrier | None:
        snapshot, store, manifest = self._service.current_projection()
        if type(manifest) is not PublicManifest or not manifest.matches_projection(snapshot, store):
            return None
        selected = tuple((d.document_id, d.visibility_revision, d.legacy_stem)
                         for d in snapshot.documents if d.document_id in request.document_ids)
        if tuple(d for d, _, _ in selected) != request.document_ids:
            return None
        scope = PublicRegistryScope.checked(snapshot.generation, selected)
        all_sources = tuple(row for doc, _, _ in selected for row in store.chunks(scope, doc))
        context = store.keyword_search(scope, request.question, top_k=request.top_k)
        if not context:
            return None  # no unleased "answer" or legacy no-hit fallback
        return _SourceCarrier(scope, manifest, all_sources, context)

    @staticmethod
    def _serialize(generated: _Generated) -> PublicReply | None:
        # No legacy publication contract or claim that the answer is correct.
        # Context IDs are input provenance, not a claim-support citation list.
        carrier = generated.carrier
        body = json.dumps({
            "answer": generated.text,
            "answer_render_mode": "plain_text",
            "context_chunk_ids": [str(UUID(int=r.chunk_id)) for r in carrier.context],
        }, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode("ascii")
        if not 0 < len(body) <= 128 * 65536:
            return None
        units = tuple(body[i:i + 65536] for i in range(0, len(body), 65536))
        # The boundary still obtains a real committed grant for EACH unit,
        # rechecking this exact generation/manifest and every dependency.
        return PublicReply(carrier.scope, carrier.manifest.manifest_sha256, carrier.all_sources, units)
