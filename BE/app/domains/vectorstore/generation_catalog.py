"""Passive, unwired local publication for complete, fresh LangChain rebuild artifacts.

One private SQLite catalog on a local filesystem with reliable locking. Writers
must capture the expected head BEFORE obtaining the authoritative input rows.
A transaction replaces all three artifacts and their descriptor together.
Only the current generation is retained. No imports, serving, remote sync,
database embedding-ID updates, or implied authorization/freshness proof.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4


_SCHEMA = 1
_NAMES = ("index.faiss", "index.pkl", "index.json")


class PublicationError(RuntimeError):
    """Missing, incomplete or unsupported publication."""


class Conflict(PublicationError):
    """The supplied parent is no longer current. Reacquire source rows."""


@dataclass(frozen=True)
class Bundle:
    generation: str
    revision: int
    vectors: bytes = field(repr=False)
    docstore: bytes = field(repr=False)
    metadata: bytes = field(repr=False)

    def files(self) -> dict[str, bytes]:
        return dict(zip(_NAMES, (self.vectors, self.docstore, self.metadata)))

    def descriptor(self) -> str:
        return json.dumps({
            "schema": _SCHEMA, "generation": self.generation, "revision": self.revision,
            "files": {name: [len(data), hashlib.sha256(data).hexdigest()]
                      for name, data in self.files().items()},
        }, sort_keys=True)


def _connect(root: Path, *, create: bool = False) -> sqlite3.Connection:
    path = root.resolve() / "generations.sqlite"
    if path.is_symlink():
        raise PublicationError("catalog must be a private local file")
    mode = "rwc" if create else "rw"
    db = sqlite3.connect(f"{path.as_uri()}?mode={mode}", uri=True, isolation_level=None)
    try:
        db.execute("PRAGMA synchronous=FULL")
        if db.execute("PRAGMA journal_mode").fetchone()[0] != "delete":
            raise PublicationError("rollback journal required")
        if not create and db.execute("PRAGMA user_version").fetchone()[0] != _SCHEMA:
            raise PublicationError("unknown catalog schema")
        return db
    except BaseException:
        db.close()
        raise


def initialize(root: Path) -> str:
    """Explicit bootstrap in a NEW directory. An empty head cannot be read as data."""
    from .store import refuse_writes
    refuse_writes("initialize generation catalog")
    root.mkdir(mode=0o700)
    initial = uuid4().hex
    with closing(_connect(root, create=True)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE head(
            slot INTEGER PRIMARY KEY CHECK(slot=1), generation TEXT NOT NULL,
            revision INTEGER NOT NULL CHECK(revision >= 0), descriptor TEXT,
            vectors BLOB, docstore BLOB, metadata BLOB)""")
        db.execute("INSERT INTO head(slot,generation,revision) VALUES(1,?,0)", (initial,))
        db.execute(f"PRAGMA user_version={_SCHEMA}")
    return initial


def _head(db: sqlite3.Connection) -> tuple[str, int, Bundle | None]:
    row = db.execute("SELECT generation,revision,descriptor,vectors,docstore,metadata "
                     "FROM head WHERE slot=1").fetchone()
    if row is None:
        raise PublicationError("missing head")
    generation, revision, descriptor, *parts = row
    if (not isinstance(generation, str) or len(generation) != 32
            or not set(generation) <= set("0123456789abcdef") or type(revision) is not int):
        raise PublicationError("invalid head")
    if revision == 0 and descriptor is None and all(p is None for p in parts):
        return generation, revision, None
    if revision <= 0 or not all(isinstance(p, bytes) and p for p in parts):
        raise PublicationError("incomplete bundle")
    bundle = Bundle(generation, revision, *parts)
    if descriptor != bundle.descriptor():
        raise PublicationError("bundle checksum mismatch")
    return generation, revision, bundle


def head(root: Path) -> str:
    """Recover the current parent after restart, including an empty bootstrap."""
    with closing(_connect(root)) as db:
        return _head(db)[0]


def read(root: Path) -> Bundle:
    """Return one verified byte snapshot. Never consult the active index directory."""
    with closing(_connect(root)) as db:
        bundle = _head(db)[2]
    if bundle is None:
        raise PublicationError("no published generation")
    return bundle


@dataclass(frozen=True)
class Staged:
    """Internal handoff from trusted maintenance code only, never a wire format.

    The descriptor detects accidental substitution. It is not an attestation of
    authority. The caller owns source revision, completeness and validation of
    the opaque FAISS and docstore bytes. This module never deserializes them.
    """
    parent: str
    bundle: Bundle
    count: int
    descriptor: str = field(repr=False)

    def binding(self) -> str:
        return json.dumps([self.parent, self.count, self.bundle.descriptor()])


def check_parent(root: Path, expected: str, revision: int) -> None:
    """Cheap relative to embedding. The transaction repeats this check."""
    if type(revision) is not int or not 0 < revision < 2**63:
        raise PublicationError("invalid source revision")
    with closing(_connect(root)) as db:
        parent, previous = _head(db)[:2]
    if parent != expected or revision <= previous:
        raise Conflict("stale parent or source revision")


def publish(root: Path, staged: Staged) -> str:
    """Commit one validated internal handoff. Never build or load an index."""
    from .store import refuse_writes
    refuse_writes("publish generation")
    if not isinstance(staged, Staged) or not isinstance(staged.bundle, Bundle):
        raise PublicationError("trusted maintenance handoff required")
    candidate = staged.bundle
    if (type(staged.count) is not int or staged.count < 1
            or candidate.generation == staged.parent
            or not all(type(data) is bytes and data for data in candidate.files().values())
            or staged.binding() != staged.descriptor):
        raise PublicationError("invalid staged bundle")
    check_parent(root, staged.parent, candidate.revision)
    try:
        meta = json.loads(candidate.metadata)
        info = meta["__meta__"]
        if (info["version"] != "1.2" or info["vector_backend"] != "langchain_faiss"
                or info["rebuilt_from"] != "postgres.document_chunks"
                or info["embedding_provider"] != "local"
                or info["num_chunks"] != staged.count or len(meta) != staged.count + 1
                or any(not isinstance(meta[str(i)][k], str) or not meta[str(i)][k].strip()
                       for i in range(staged.count) for k in ("text", "source_stem"))):
            raise PublicationError("incomplete canonical snapshot")
    except (KeyError, TypeError, ValueError) as exc:
        raise PublicationError("invalid canonical metadata") from exc
    descriptor = candidate.descriptor()
    with closing(_connect(root)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        parent, previous = _head(db)[:2]
        if parent != staged.parent or candidate.revision <= previous:
            raise Conflict("head changed during build")
        db.execute("UPDATE head SET generation=?,revision=?,descriptor=?,"
                   "vectors=?,docstore=?,metadata=? WHERE slot=1",
                   (candidate.generation, candidate.revision, descriptor, candidate.vectors,
                    candidate.docstore, candidate.metadata))
        if _head(db)[2] != candidate:
            raise PublicationError("read-back failed")
    return candidate.generation
