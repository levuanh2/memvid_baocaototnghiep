"""Offline feasibility model only. No application publication or permission decision.

One trusted local writer, one synthetic source, legacy dense + BM25 only.
A/B labels occur only in the fixture builder and assertions. Full byte copies
and a process-local trusted registry are deliberate test costs.
"""
from dataclasses import dataclass, replace
import hashlib
import json
import sqlite3
from uuid import uuid4

import faiss
import numpy as np
import pytest
from rank_bm25 import BM25Okapi

from app.domains.retrieval.hybrid import _rrf_merge, _tokenize
from tests.test_chunk_reader_generations import _bundle

FILES = ("index.json", "chunks.sqlite", "index.faiss")


class Unproven(Exception):
    pass


def require(ok):
    if not ok:
        raise Unproven


@dataclass(frozen=True)
class Snapshot:
    generation: str
    blobs: tuple

    def fingerprints(self):
        return tuple(hashlib.sha256(b).hexdigest() for b in self.blobs)


@dataclass(frozen=True)
class Receipt:
    attempt: str
    generation: str
    owner: str
    epoch: str
    question: str
    channels: tuple
    evidence_digest: str
    origin: str


class FixtureStore:
    def __init__(self, root):
        self.root = root
        self.current = root / "CURRENT"
        self.manifests = {}
        self.completed = {}
        self.epoch = "e1"
        self.owned = {"owner": {"doc_a"}}

    def publish(self, label):
        # Never reuse a directory, even on rollback. Only closed, complete
        # SQLite databases from _bundle are supported (no WAL or sidecars).
        generation = uuid4().hex
        path = self.root / generation
        path.mkdir()
        _bundle(path, label, label, label)
        require({f.name for f in path.iterdir()} == set(FILES))
        self.manifests[generation] = self.load(generation).fingerprints()
        staged = path / "pointer.tmp"
        staged.write_text(generation)
        staged.replace(self.current)
        return generation

    def load(self, generation):
        return Snapshot(generation, tuple(
            (self.root / generation / name).read_bytes() for name in FILES))

    def live(self):
        try:
            key = self.current.read_text()
            require(key in self.manifests)
            return key
        except (OSError, UnicodeError) as exc:
            raise Unproven from exc

    def pin(self):
        key = self.live()
        try:
            snapshot = self.load(key)
        except OSError as exc:
            raise Unproven from exc
        self.validate(snapshot)
        return snapshot

    def validate(self, snapshot):
        require(snapshot.generation == self.live())
        require(snapshot.fingerprints() == self.manifests[snapshot.generation])

    def authorized(self, owner, epoch):
        require(owner == "owner" and self.owned.get(owner) == {"doc_a"})
        require(epoch and epoch == self.epoch)

    def check(self, receipt, attempt, owner, question):
        # An exact trusted completed record is mandatory. No legacy upgrades.
        require(isinstance(receipt, Receipt) and receipt.attempt == attempt)
        require(self.completed.get(attempt) == receipt)
        require(receipt.owner == owner and receipt.question == question)
        self.authorized(owner, receipt.epoch)
        require(self.live() == receipt.generation)

    def check_stored(self, raw, attempt, owner, question):
        # Model a server-side lookup after polling or resume. Compare the
        # canonical stored projection to the trusted record, never mint from it.
        record = self.completed.get(attempt)
        self.check(record, attempt, owner, question)
        require(raw == json.dumps(vars(record), sort_keys=True))

    def observe(self, snapshot, question="needle", owner="owner", between=lambda: None):
        epoch = self.epoch
        self.authorized(owner, epoch)
        self.validate(snapshot)
        meta_bytes, sql_bytes, vectors = snapshot.blobs
        meta = json.loads(meta_bytes)
        require(all(m["source_stem"] == "doc_a" for m in meta.values()))
        db = sqlite3.connect(":memory:")
        try:
            db.deserialize(sql_bytes)
            rows = db.execute("SELECT chunk_id, text FROM chunks ORDER BY chunk_id").fetchall()
        finally:
            db.close()
        ids = [i for i, _ in rows]
        require(ids and set(map(str, ids)) == set(meta))
        lexical_scores = BM25Okapi([_tokenize(t) for _, t in rows]).get_scores(_tokenize(question))
        lexical = [ids[i] for i in np.argsort(-lexical_scores)]
        between()  # deterministic writer boundary, no sleeps
        index = faiss.deserialize_index(np.frombuffer(vectors, dtype=np.uint8).copy())
        _, hits = index.search(np.array([[1., 0.]], dtype="float32"), len(ids))
        dense = hits[0].tolist()
        require(index.ntotal == len(ids) and set(dense) == set(ids))
        ranked = [(i, dict(rows)[i]) for i, _ in _rrf_merge(dense, lexical, top_k=len(ids))]
        digest = hashlib.sha256(json.dumps(ranked).encode()).hexdigest()
        self.validate(snapshot)
        self.authorized(owner, epoch)
        attempt = uuid4().hex
        record = Receipt(attempt, snapshot.generation, owner, epoch, question,
                         (lexical[0], dense[0]), digest, attempt)
        self.completed[attempt] = record
        return record, tuple(ranked)

    def cached(self, record, rows, owner="owner", question="needle"):
        # Cache payloads are untrusted. Only replay a known completed origin.
        require(isinstance(record, Receipt) and record.origin == record.attempt)
        self.check(record, record.origin, owner, question)
        require(hashlib.sha256(json.dumps(rows).encode()).hexdigest() == record.evidence_digest)
        replay = replace(record, attempt=uuid4().hex)
        self.completed[replay.attempt] = replay
        return replay


@pytest.fixture
def corpus(tmp_path):
    return FixtureStore(tmp_path)


@pytest.mark.parametrize("label,winner", [("A", 5), ("B", 6)])
def test_stable_and_cache(corpus, label, winner):
    generation = corpus.publish(label)
    record, rows = corpus.observe(corpus.pin())
    assert record.channels == (winner, winner)
    assert record.generation == generation and rows[0] == (winner, f"sql {label} needle")
    replay = corpus.cached(record, rows)
    assert replay.attempt != record.attempt and replay.origin == record.attempt
    (corpus.root / "memory_trees.json").write_text("[]")
    for r in (record, replay):
        corpus.check(r, r.attempt, "owner", "needle")


@pytest.mark.parametrize("part", range(3), ids=FILES)
def test_mixed_handles(corpus, part):
    corpus.publish("A")
    a = corpus.pin()
    corpus.publish("B")
    b = corpus.pin()
    mixed = list(b.blobs)
    mixed[part] = a.blobs[part]
    with pytest.raises(Unproven):
        corpus.observe(replace(b, blobs=tuple(mixed)))
    assert not corpus.completed


def change(corpus, kind):
    if kind == "publish":
        corpus.publish("B")
    elif kind == "rollback":
        corpus.publish("B")
        corpus.publish("A")
    elif kind == "epoch":
        corpus.epoch = "e2"
    elif kind == "busy":
        corpus.epoch = None
    elif kind == "revoke":
        corpus.owned.clear()
    elif kind == "unknown":
        corpus.current.write_text("unknown")
    else:
        raise AssertionError(kind)


@pytest.mark.parametrize("kind", ["publish", "rollback", "epoch", "busy", "revoke", "unknown"])
def test_change_between_readers(corpus, kind):
    corpus.publish("A")
    with pytest.raises(Unproven):
        corpus.observe(corpus.pin(), between=lambda: change(corpus, kind))
    assert not corpus.completed


@pytest.mark.parametrize("kind", ["publish", "rollback", "epoch", "busy", "revoke", "unknown"])
def test_change_after_completion(corpus, kind):
    corpus.publish("A")
    record, rows = corpus.observe(corpus.pin())
    replay = corpus.cached(record, rows)
    stored = {r.attempt: json.dumps(vars(r), sort_keys=True) for r in (record, replay)}
    for attempt, raw in stored.items():
        corpus.check_stored(raw, attempt, "owner", "needle")
    change(corpus, kind)
    for attempt, raw in stored.items():
        with pytest.raises(Unproven):
            corpus.check_stored(raw, attempt, "owner", "needle")
    with pytest.raises(Unproven):
        corpus.cached(record, rows)


def test_no_rebinding_or_legacy_upgrade(corpus):
    corpus.publish("A")
    record, rows = corpus.observe(corpus.pin())
    other, _ = corpus.observe(corpus.pin())
    for bad in (None, "legacy", replace(record, channels=()), replace(record, origin="unknown")):
        with pytest.raises(Unproven):
            corpus.cached(bad, rows)
    with pytest.raises(Unproven):
        corpus.cached(record, rows[::-1])
    with pytest.raises(Unproven):
        corpus.cached(record, rows, owner="other")
    with pytest.raises(Unproven):
        corpus.cached(record, rows, question="different")
    with pytest.raises(Unproven):
        corpus.check(record, other.attempt, "owner", "needle")
    for raw in ("{}", json.dumps(vars(other), sort_keys=True), None):
        with pytest.raises(Unproven):
            corpus.check_stored(raw, record.attempt, "owner", "needle")
    corpus.completed.clear()
    with pytest.raises(Unproven):
        corpus.check(record, record.attempt, "owner", "needle")


@pytest.mark.parametrize("name", FILES)
def test_incomplete_bundle(corpus, name):
    key = corpus.publish("A")
    (corpus.root / key / name).rename(corpus.root / "withheld")
    with pytest.raises(Unproven):
        corpus.pin()
