"""Private typed-answer evidence. No request fields, citations or public proofs.

The legacy retriever's document identity is its canonical stem. Keep every
retrieved (stem, chunk id, content digest), even when reranking trims context.
A process-local seal binds this immutable record to the generated payload and
versioned partition. Other workers/restarts safely miss without a shared secret.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from copy import deepcopy

from app.domains.cache import scope
from shared.source_id import canonical_source_stem

_SECRET = secrets.token_bytes(32)


def _records(stems, ids, chunks):
    if not stems or not ids or not chunks or not len(stems) == len(ids) == len(chunks):
        return ()
    rows = []
    for stem, cid, text in zip(stems, ids, chunks):
        if (not isinstance(stem, str) or not stem or canonical_source_stem(stem) != stem or type(cid) is not int
                or cid < 0 or not isinstance(text, str) or not text.strip()):
            return ()
        rows.append((stem, cid, hashlib.sha256(text.encode()).hexdigest()))
    return tuple(rows)


def retrieved(key, stems, ids, chunks):
    """Only called at the verified FAISS consumer, before filtering."""
    if type(key) is not scope.AnswerKey:
        return None
    return scope.AnswerKey(str(key), key.scope, key.authorize, _records(stems, ids, chunks))


def _seal(key, record, payload, status):
    partition = json.loads(key)
    partition.pop("q")  # semantic candidates can have a different question
    data = json.dumps([partition, record, payload, status], sort_keys=True, allow_nan=False)
    return hmac.digest(_SECRET, data.encode(), "sha256").hex()


def generated(key, state, payload):
    """Bind only the answer generated from a checked subset of this retrieval."""
    if type(key) is not scope.AnswerKey or not key.records:
        return None
    used = _records(state.get("retrieved_stems"), state.get("retrieved_chunk_ids"),
                    state.get("retrieved_chunks"))
    if not used or not set(used).issubset(key.records):
        return None
    record = json.dumps(key.records)
    proof = (record, _seal(key, record, payload, 200))
    return scope.AnswerKey(str(key), key.scope, key.authorize, key.records, proof)


def authorized(key, entry):
    """Require both an intact entry and this lookup's affirmative document decision."""
    try:
        if type(key) is not scope.AnswerKey or not scope.usable(key.scope):
            return False
        record, signature = entry["answer_evidence"]
        if not hmac.compare_digest(signature, _seal(key, record, entry["payload"], entry["status"])):
            return False
        stems = frozenset(stem for stem, cid, digest in json.loads(record))
        sources = json.loads(key)["sources"]
        grant = key.scope.grant
        if not stems or (sources and not stems.issubset(sources)):
            return False
        if not all(grant.allows(stem) is True for stem in stems):
            return False
        return key.authorize(grant, stems) is True
    except Exception:
        # Missing/corrupt records and unavailable policy are all misses.
        return False


class CheckedHit(dict):
    """An in-process receipt for one lookup, never serialized into an entry."""
    def __init__(self, key, value):
        super().__init__(deepcopy(value))
        self.caller_key = key


def checked_for(key, value):
    return not scope.enabled() or (type(value) is CheckedHit and value.caller_key is key)
