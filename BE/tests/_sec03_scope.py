"""SEC-03 typed cache scope: a test-only prototype of the design (not wired into the app).

At `3d8e1b7e` the cache, the retrieval cache, single-flight and the per-scope epoch all
take a plain string scope: the user id under enforcement, the literal "public" when
the flag is off, and `cache_scope or "public"` wherever a value may be missing
(`app/domains/cache/llm_cache.py` `_scope_tag`, `_bucket_id`, `read_epoch`; `app/main.py`
`_make_query_cache_key`, `_cache_key_is_current`). Separation is by value, not by type.
This module models the typed replacement so its contracts can be tested in isolation:

- `CacheScope` has exactly three kinds: `legacy_open` (an isolated single-tenant
  compatibility profile, chosen only by an explicit deployment profile, never by auth
  being off, and never for a public request),
  `public` (the SEC-04 trusted public registry, carrying its authoritative revision) and
  `account` (one verified user id). There is no default and no fallback: a missing or
  unknown scope builds no key, so nothing is read, written or coalesced.
- `scope_tag` is injective: schema version, kind and a length-prefixed value, so no
  account id, however chosen, can encode to another kind's tag.
- A schema version in the tag makes the move from the string scheme a versioned
  transition: every key of the old scheme is unreachable from the new one, with no
  migration of any stored entry.
- An answer carries an immutable, server-owned `EvidenceSnapshot` captured at retrieval:
  `(doc_id, visibility_revision, content_hash)` per document and the registry revision.
  The cache compares it with the registry and never replaces it with current revisions,
  so an answer generated before a registry change cannot be stored as if it came from
  the new revision. A missing, empty or incomplete snapshot is unverified.
- Every public read and write also needs the scope's revision to be the registry's
  authoritative revision at that moment, read by the server. An outdated, future or
  unreadable revision admits and reuses nothing, even with unchanged evidence.
- A bucket partitions reuse and never authorizes: every hit still runs the caller's
  own authorization over the snapshot. Eligibility is not delivery: under SEC-04 a hit
  or a follower's result still needs a lease per unit.
- Job owners are typed principals. A public (anonymous) principal has no identity, so
  two of them are never the same owner; a public job is reachable only through a
  capability bound when it is created.

The in-memory cache and single-flight here are fixtures for those contracts, not a
proposal for the storage layer.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass

SCHEMA = "v2"
KINDS = ("legacy_open", "public", "account")
_SEP = "\x1f"


class ScopeError(ValueError):
    """No usable scope: build no key, read nothing, write nothing."""


@dataclass(frozen=True)
class CacheScope:
    kind: str
    value: str = ""

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ScopeError(f"unknown scope kind {self.kind!r}")
        if not isinstance(self.value, str):
            raise ScopeError("scope value must be a string")
        if self.kind == "legacy_open" and self.value:
            raise ScopeError("legacy_open carries no value")
        if self.kind == "public" and not (self.value.isdigit() and int(self.value) > 0):
            raise ScopeError("public scope needs the registry's authoritative revision")
        if self.kind == "account" and not self.value.strip():
            raise ScopeError("account scope needs a verified user id")

    @classmethod
    def legacy_open(cls):
        return cls("legacy_open")

    @classmethod
    def public(cls, registry_revision: int):
        if type(registry_revision) is not int:
            raise ScopeError("registry revision must be an int")
        return cls("public", str(registry_revision))

    @classmethod
    def account(cls, user_id: str):
        return cls("account", user_id)


PROFILES = ("enforced", "single_tenant_legacy")


def select_scope(*, profile, user_id=None, public_request=False, registry_revision=None):
    """Choose the request's scope from an EXPLICIT deployment profile, never from the auth
    flag. `single_tenant_legacy` is an isolated compatibility profile that has to be
    selected on purpose; auth being off selects nothing (OD-R4-03). A public (anonymous)
    request never gets `legacy_open`: it gets the trusted public scope at the registry's
    revision, under the enforced profile only, or no scope at all."""
    if profile not in PROFILES:
        raise ScopeError("no explicit deployment profile")
    if public_request:
        if profile != "enforced":
            raise ScopeError("a public request is never served from the legacy profile")
        if type(registry_revision) is not int:
            raise ScopeError("no authoritative registry revision")
        return CacheScope.public(registry_revision)
    if profile == "single_tenant_legacy":
        return CacheScope.legacy_open()
    if not isinstance(user_id, str) or not user_id.strip():
        raise ScopeError("enforced profile needs a verified user id")
    return CacheScope.account(user_id)


def scope_tag(scope) -> str:
    """Injective encoding: `v2 \\x1f kind \\x1f <len>:<value>`. Raises on anything that is
    not a `CacheScope`, so a missing scope can never become a shared one."""
    if not isinstance(scope, CacheScope):
        raise ScopeError("no typed scope")
    v = scope.value.encode("utf-8")
    return _SEP.join((SCHEMA, scope.kind, f"{len(v)}:")) + scope.value


def legacy_scope_string(cache_scope) -> str:
    """What the code at `3d8e1b7e` feeds its hashes (`str(cache_scope or "public")`)."""
    return str(cache_scope or "public")


def _rest(sources, language, category, use_memory_tree, index_version, epoch):
    return ["|".join(sorted(sources)), str(language or ""), str(category or ""),
            "1" if use_memory_tree else "0", index_version, f"epoch={epoch}"]


def bucket_id(scope, sources, language=None, category=None, use_memory_tree=False,
              index_version="i1", epoch="e1") -> str:
    """Typed bucket. The schema version is also a storage namespace OUTSIDE the hash: a
    string-scheme scope is any string, so it can spell a typed tag byte for byte
    (`"v2\x1fpublic\x1f1:7"` is a legal user-id string), and only a separate
    namespace keeps the two schemes' keys apart."""
    parts = [scope_tag(scope)] + _rest(sources, language, category, use_memory_tree,
                                       index_version, epoch)
    return SCHEMA + ":" + hashlib.sha256(_SEP.join(parts).encode("utf-8")).hexdigest()[:16]


def legacy_bucket_id(cache_scope, sources, language=None, category=None, use_memory_tree=False,
                     index_version="i1", epoch="e1") -> str:
    """Shape of the string scheme at `3d8e1b7e`: the scope string first, then the rest,
    hashed with no namespace of its own."""
    parts = [legacy_scope_string(cache_scope)] + _rest(sources, language, category,
                                                       use_memory_tree, index_version, epoch)
    return hashlib.sha256(_SEP.join(parts).encode("utf-8")).hexdigest()[:16]


def single_flight_key(scope, question, sources, **kw) -> str:
    return f"sf:{bucket_id(scope, sources, **kw)}:{hashlib.sha256(question.encode()).hexdigest()[:16]}"


_SNAPSHOT_TOKEN = object()


class RegistryUnavailable(ScopeError):
    pass


@dataclass(frozen=True)
class EvidenceSnapshot:
    """Immutable, server-owned identity of the evidence one answer was generated from:
    `(doc_id, visibility_revision, content_hash)` per document, captured when retrieval
    read it. Built only by `Registry.snapshot`; never re-sampled when the answer is stored."""
    items: tuple
    complete: bool
    registry_revision: int
    _token: object = None

    def __post_init__(self):
        if self._token is not _SNAPSHOT_TOKEN:
            raise ScopeError("evidence snapshots are built by the server only")

    @property
    def doc_ids(self):
        return tuple(d for d, _, _ in self.items)


class Registry:
    """Fake SEC-04 public registry: per-document state, visibility revision and content
    hash, plus the registry's authoritative revision, which moves on every change."""

    def __init__(self):
        self.docs: dict[str, tuple[str, int, str]] = {}
        self.revision = 1
        self.available = True       # False models a registry the server cannot read now

    def authoritative_revision(self):
        """The registry's current revision, read by the server at the time of the cache
        operation. Raises when it cannot be read: there is no last-known fallback."""
        if not self.available:
            raise RegistryUnavailable("authoritative registry revision unavailable")
        return self.revision

    def publish(self, doc_id, content="v1"):
        _, rev, _ = self.docs.get(doc_id, ("private", 0, ""))
        self.docs[doc_id] = ("public", rev + 1, hashlib.sha256(content.encode()).hexdigest()[:12])
        self.revision += 1

    def withdraw(self, doc_id):
        _, rev, h = self.docs[doc_id]
        self.docs[doc_id] = ("private", rev + 1, h)
        self.revision += 1

    def snapshot(self, doc_ids, complete=True):
        """Taken at retrieval time, from what retrieval actually read."""
        items = tuple(sorted((d, self.docs[d][1], self.docs[d][2]) for d in doc_ids if d in self.docs))
        return EvidenceSnapshot(items, bool(complete) and len(items) == len(set(doc_ids)),
                                self.revision, _token=_SNAPSHOT_TOKEN)

    def matches(self, snap) -> bool:
        """The snapshot is verified only if it is a server snapshot, complete, non-empty, and
        every document is public now at exactly the captured revision and content."""
        if not isinstance(snap, EvidenceSnapshot) or not snap.complete or not snap.items:
            return False
        return all(self.docs.get(d) == ("public", rev, h) for d, rev, h in snap.items)


@dataclass
class Entry:
    answer: str
    scope_tag: str
    snapshot: EvidenceSnapshot


class TypedCache:
    """A bucket partitions reuse; it never authorizes. Every hit, in every kind, is checked
    by the caller's own authorization over the entry's evidence, and a public hit also
    needs a verified snapshot. A hit is still a delivery: under SEC-04 it needs a lease per
    unit, which this cache does not grant."""

    def __init__(self, registry: Registry):
        self.registry = registry
        self.store: dict[str, Entry] = {}

    def _is_current_public(self, scope) -> bool:
        """Read and write side invariant for the public kind: the scope's revision is the
        registry's authoritative revision right now. An outdated, future or unreadable
        revision admits and reuses nothing, even when every document identity matches."""
        try:
            current = self.registry.authoritative_revision()
        except RegistryUnavailable:
            return False
        return type(current) is int and scope.value == str(current)

    def put(self, scope, key_parts, answer, snapshot):
        if not isinstance(snapshot, EvidenceSnapshot):
            return None                           # no snapshot: unverified, not evidence-free
        if scope.kind == "public" and (not self._is_current_public(scope)
                                       or str(snapshot.registry_revision) != scope.value
                                       or not self.registry.matches(snapshot)):
            return None                           # compared, never relabelled with current revisions
        key = bucket_id(scope, **key_parts)
        self.store[key] = Entry(answer, scope_tag(scope), snapshot)
        return key

    def get(self, scope, key_parts, authorize):
        if not callable(authorize):
            return None                           # no authorization decision: no hit
        e = self.store.get(bucket_id(scope, **key_parts))
        if e is None or e.scope_tag != scope_tag(scope):
            return None
        if scope.kind == "public" and (not self._is_current_public(scope)
                                       or not self.registry.matches(e.snapshot)):
            return None                           # stale revision, or evidence changed or unverified
        if not e.snapshot.complete or not authorize(e.snapshot.doc_ids):
            return None
        return e.answer


class SingleFlight:
    """Leader/follower by key; a follower gets the leader's result only under the same key."""

    def __init__(self):
        self.results: dict[str, str] = {}

    def lead(self, key, result):
        self.results[key] = result

    def follow(self, key):
        return self.results.get(key)


@dataclass(frozen=True)
class Principal:
    kind: str                                # "account" or "public"
    user_id: str = ""

    def same_owner(self, other) -> bool:
        if not isinstance(other, Principal) or self.kind != other.kind:
            return False
        if self.kind == "account":
            return bool(self.user_id) and self.user_id == other.user_id
        return False                             # anonymous principals never share ownership


class Jobs:
    def __init__(self):
        self._key = secrets.token_bytes(32)
        self.jobs: dict[str, dict] = {}

    def create(self, owner: Principal):
        jid = secrets.token_hex(8)
        cap = secrets.token_urlsafe(24) if owner.kind == "public" else None
        self.jobs[jid] = {"owner": owner,
                          "cap": hmac.new(self._key, cap.encode(), "sha256").hexdigest() if cap else None}
        return jid, cap

    def can_read(self, jid, caller: Principal, capability: str | None = None) -> bool:
        j = self.jobs.get(jid)
        if j is None:
            return False
        if j["owner"].kind == "public":
            if not capability or j["cap"] is None:
                return False
            return hmac.compare_digest(j["cap"], hmac.new(self._key, capability.encode(), "sha256").hexdigest())
        return j["owner"].same_owner(caller)
