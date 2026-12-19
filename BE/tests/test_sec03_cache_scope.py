"""SEC-03 typed cache scope: isolated contract fixture (synthetic, no app wiring).

Two parts:
1. Characterization of the string scope at `3d8e1b7e` (`app/domains/cache/llm_cache.py`):
   what the code does today, with no claim that any deployment served data across
   scopes. A missing scope and the literal "public" hash to the same tag, and the
   flag-off shared scope and any future anonymous public scope would be the same string.
   These run where the app's cache module imports (CI); locally they skip if numpy and
   the app's other imports are missing.
2. Contracts of the typed design in `_sec03_scope.py`: injective tags, no default, a
   versioned transition from the string scheme, single-flight separation, evidence
   identity on public hits, and typed job owners.
"""
from __future__ import annotations

import importlib.util
import itertools
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from _sec03_scope import (  # noqa: E402
    KINDS, PROFILES, CacheScope, EvidenceSnapshot, Jobs, Principal, Registry, RegistryUnavailable, ScopeError, SingleFlight, TypedCache, bucket_id, select_scope,
    legacy_bucket_id, legacy_scope_string, scope_tag, single_flight_key)

# Values chosen to collide under string schemes: the literal, case and space variants,
# the route's no-user sentinel, empty, separators, a value spelling another kind's tag,
# and a digit string that looks like a registry revision.
ADVERSARIAL_IDS = ["public", "Public", " public", "public ", "\x00__no_user__", "u1", "u-1",
                   "legacy_open", "v2\x1fpublic\x1f1:7", "1:7", "7", "a\x1fb", "a|b", "account",
                   "ü", "ü"]


def _all_scopes():
    out = [CacheScope.legacy_open()]
    out += [CacheScope.public(r) for r in (1, 2, 7, 10)]
    out += [CacheScope.account(u) for u in ADVERSARIAL_IDS if u.strip()]
    return out


# ---------------------------------------------------------------- 1. characterization

def _llm_cache():
    if importlib.util.find_spec("numpy") is None:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            pytest.fail("SEC-03 characterization cannot run in CI: numpy missing", pytrace=False)
        pytest.skip("app cache module dependencies not installed here")
    from app.domains.cache import llm_cache
    return llm_cache


def test_characterize_missing_scope_hashes_as_public():
    lc = _llm_cache()
    assert lc._scope_tag(None) == lc._scope_tag("") == lc._scope_tag("public")


def test_characterize_flag_off_and_anonymous_public_share_one_string():
    """Flag off uses "public" (`app/main.py` `_cache_scope_for`); an anonymous public
    path that reused that literal would land in the same bucket and epoch."""
    lc = _llm_cache()
    flag_off = lc._bucket_id([], None, None, False, "public", index_ver="i", epoch="e")
    anonymous_public = lc._bucket_id([], None, None, False, "public", index_ver="i", epoch="e")
    assert flag_off == anonymous_public
    assert legacy_scope_string(None) == legacy_scope_string("") == "public"


def test_characterize_raw_user_id_public_reaches_the_shared_tag():
    """`AuthorizedScope` rejects the user id "public" on the current ingress; the cache
    layer itself does not, so it relies on every caller building that scope first."""
    lc = _llm_cache()
    assert lc._scope_tag("public") == lc._scope_tag(legacy_scope_string(None))
    from shared.interfaces.rag import AuthorizedScope
    with pytest.raises(ValueError):
        AuthorizedScope.from_authorized("public", [], all_sources=True, auth_protected=True)


# ---------------------------------------------------------------- 2. typed contracts

def test_scope_tags_are_injective_over_adversarial_values():
    scopes = _all_scopes()
    tags = [scope_tag(s) for s in scopes]
    assert len(set(tags)) == len(set(scopes)) == len(scopes)
    for a, b in itertools.combinations(scopes, 2):
        assert scope_tag(a) != scope_tag(b), (a, b)


def test_kinds_never_share_a_tag_even_when_values_match():
    assert scope_tag(CacheScope.account("7")) != scope_tag(CacheScope.public(7))
    assert scope_tag(CacheScope.account("public")) != scope_tag(CacheScope.public(1))
    assert scope_tag(CacheScope.account("legacy_open")) != scope_tag(CacheScope.legacy_open())
    for s in _all_scopes():
        assert scope_tag(s).split("\x1f")[1] == s.kind


@pytest.mark.parametrize("bad", [None, "", "public", "u1", 0, {"kind": "public"}])
def test_missing_or_untyped_scope_builds_no_key(bad):
    with pytest.raises(ScopeError):
        scope_tag(bad)
    with pytest.raises(ScopeError):
        bucket_id(bad, ["s1"])


@pytest.mark.parametrize("kind,value", [("public", ""), ("public", "0"), ("public", "x"),
                                        ("account", ""), ("account", "  "), ("legacy_open", "u1"),
                                        ("anonymous", ""), ("", "")])
def test_malformed_scope_is_rejected(kind, value):
    with pytest.raises(ScopeError):
        CacheScope(kind, value)


def test_a_string_scope_can_spell_a_typed_tag():
    """Why the transition needs a namespace: tag content alone is not enough, because the
    string scheme accepts any string as a scope."""
    forged = "v2\x1fpublic\x1f1:7"
    assert legacy_scope_string(forged) == scope_tag(CacheScope.public(7))


def test_versioned_transition_old_keys_are_unreachable():
    """No typed bucket equals any string-scheme bucket, for any value it could hold,
    including one that spells a typed tag."""
    values = ADVERSARIAL_IDS + [None, ""] + [scope_tag(s) for s in _all_scopes()]
    for src in (["d1"], [], ["d1", "d2"]):
        typed = {bucket_id(s, src) for s in _all_scopes()}
        old = {legacy_bucket_id(v, src) for v in values}
        assert typed.isdisjoint(old)
        assert all(b.startswith("v2:") for b in typed)


def test_public_scope_moves_with_registry_revision():
    assert bucket_id(CacheScope.public(1), ["s"]) != bucket_id(CacheScope.public(2), ["s"])
    assert bucket_id(CacheScope.public(1), ["s"]) != bucket_id(CacheScope.legacy_open(), ["s"])


def test_single_flight_never_coalesces_across_scopes():
    sf = SingleFlight()
    q, src = "nội dung là gì", ["doc"]
    a, b = CacheScope.account("u1"), CacheScope.account("u2")
    pub, legacy = CacheScope.public(3), CacheScope.legacy_open()
    sf.lead(single_flight_key(legacy, q, src), "legacy answer")
    sf.lead(single_flight_key(a, q, src), "answer for u1")
    assert sf.follow(single_flight_key(pub, q, src)) is None
    assert sf.follow(single_flight_key(b, q, src)) is None
    assert sf.follow(single_flight_key(CacheScope.account("public"), q, src)) is None
    assert sf.follow(single_flight_key(a, q, src)) == "answer for u1"
    keys = {single_flight_key(s, q, src) for s in _all_scopes()}
    assert len(keys) == len(_all_scopes())


def _public_only(reg):
    """Caller-side authorization for a public request: every document public now."""
    return lambda ids: all(reg.docs.get(d, ("",))[0] == "public" for d in ids)


def _owner(owned):
    """Caller-side authorization for an account request: the caller can read these documents."""
    return lambda ids: set(ids) <= set(owned)


def test_public_hit_requires_same_evidence_identity():
    reg = Registry()
    reg.publish("d1")
    reg.publish("d2")
    cache = TypedCache(reg)
    parts = dict(sources=["d1", "d2"])
    pinned = CacheScope.public(reg.revision)
    snap = reg.snapshot(["d1", "d2"])
    assert cache.put(pinned, parts, "answer", snap) is not None
    assert cache.get(pinned, parts, _public_only(reg)) == "answer"
    # Withdrawal moves the registry revision: the live public scope no longer finds it.
    reg.withdraw("d2")
    assert cache.get(CacheScope.public(reg.revision), parts, _public_only(reg)) is None
    # Even a caller still holding the old revision gets a miss: evidence identity changed.
    assert cache.get(pinned, parts, lambda ids: True) is None
    # Re-publishing gives d2 a new visibility revision; the old entry stays dead.
    reg.publish("d2")
    assert cache.get(pinned, parts, lambda ids: True) is None


def test_unchanged_snapshot_is_admitted():
    reg = Registry()
    reg.publish("d1")
    reg.publish("d2")
    snap = reg.snapshot(["d1", "d2"])            # captured at retrieval
    cache = TypedCache(reg)
    scope = CacheScope.public(reg.revision)
    assert cache.put(scope, dict(sources=["d1", "d2"]), "a", snap) is not None
    stored = cache.store[bucket_id(scope, sources=["d1", "d2"])].snapshot
    assert stored is snap                        # kept as captured, not re-sampled
    assert stored.items == (("d1", 1, reg.docs["d1"][2]), ("d2", 1, reg.docs["d2"][2]))


@pytest.mark.parametrize("change", ["withdraw_and_republish", "content_changed", "unrelated_publish"])
def test_output_generated_before_a_registry_change_is_not_republished_as_new(change):
    reg = Registry()
    reg.publish("d1")
    reg.publish("d2")
    snap = reg.snapshot(["d1", "d2"])            # generation starts at this revision
    if change == "withdraw_and_republish":
        reg.withdraw("d2")
        reg.publish("d2")                        # public again, but a new visibility revision
    elif change == "content_changed":
        reg.publish("d1", content="v2")          # same doc, new content and revision
    else:
        reg.publish("d9")                        # registry revision moves, evidence unchanged
    cache = TypedCache(reg)
    parts = dict(sources=["d1", "d2"])
    # The finished answer may not be stored under the current public scope...
    assert cache.put(CacheScope.public(reg.revision), parts, "old answer", snap) is None
    # ...nor under the old scope: its revision is no longer the authoritative one, even in
    # the unrelated case where every document identity is unchanged.
    assert cache.put(CacheScope.public(snap.registry_revision), parts, "old answer", snap) is None
    assert cache.store == {}


@pytest.mark.parametrize("evidence", ["missing", "incomplete", "empty", "forged"])
def test_missing_or_incomplete_evidence_is_unverified(evidence):
    reg = Registry()
    reg.publish("d1")
    cache = TypedCache(reg)
    parts = dict(sources=["d1"])
    scope = CacheScope.public(reg.revision)
    if evidence == "missing":
        snap = None
    elif evidence == "incomplete":
        snap = reg.snapshot(["d1", "d-unknown"])   # retrieval read a document the registry lacks
        assert snap.complete is False
    elif evidence == "empty":
        snap = reg.snapshot([])                    # an "evidence-free" answer
    else:
        with pytest.raises(ScopeError):
            EvidenceSnapshot((("d1", 1, reg.docs["d1"][2]),), True, reg.revision)
        return
    assert cache.put(scope, parts, "a", snap) is None
    assert cache.store == {}


def test_current_public_read_and_write_are_admitted():
    reg = Registry()
    reg.publish("d1")
    cache = TypedCache(reg)
    scope = CacheScope.public(reg.authoritative_revision())
    parts = dict(sources=["d1"])
    assert cache.put(scope, parts, "a", reg.snapshot(["d1"])) is not None
    assert cache.get(scope, parts, _public_only(reg)) == "a"


def test_outdated_revision_does_not_reuse_an_entry_with_unchanged_evidence():
    reg = Registry()
    reg.publish("d1")
    cache = TypedCache(reg)
    old = CacheScope.public(reg.revision)
    parts = dict(sources=["d1"])
    assert cache.put(old, parts, "a", reg.snapshot(["d1"])) is not None
    reg.publish("d9")                            # registry moves; d1's identity is unchanged
    assert reg.matches(cache.store[bucket_id(old, **parts)].snapshot)
    assert cache.get(old, parts, _public_only(reg)) is None
    assert cache.get(CacheScope.public(reg.revision), parts, _public_only(reg)) is None
    # A fresh answer under the current revision is admitted again.
    cur = CacheScope.public(reg.revision)
    assert cache.put(cur, parts, "b", reg.snapshot(["d1"])) is not None
    assert cache.get(cur, parts, _public_only(reg)) == "b"


class _SplitRegistry(Registry):
    """Trusted test double: the revision the server reads as authoritative (`current`) is set
    apart from the revision stamped on snapshots, so a test can hold the documents and the
    snapshot fixed and move only the authoritative revision."""

    def __init__(self):
        super().__init__()
        self.current = None

    def authoritative_revision(self):
        super().authoritative_revision()          # still raises when unavailable
        return self.revision if self.current is None else self.current


@pytest.mark.parametrize("offset, expected", [(0, True), (-1, False), (1, False)])
def test_current_public_predicate_with_registry_fixed(offset, expected):
    reg = Registry()
    reg.publish("d1")
    reg.publish("d2")
    fixed = reg.revision
    cache = TypedCache(reg)
    assert cache._is_current_public(CacheScope.public(fixed + offset)) is expected
    assert reg.revision == fixed


@pytest.mark.parametrize("offset", [1, -1])
def test_noncurrent_revision_alone_refuses_put_and_hit(offset):
    reg = _SplitRegistry()
    reg.publish("d1")
    reg.publish("d2")
    scope = CacheScope.public(reg.revision)
    parts = dict(sources=["d1"])
    snap = reg.snapshot(["d1"])                  # stamped with scope's revision; evidence fixed
    cache = TypedCache(reg)
    # Positive control: while that revision is authoritative, put and hit both succeed.
    assert cache.put(scope, parts, "a", snap) is not None
    assert cache.get(scope, parts, _public_only(reg)) == "a"
    # Move only the authoritative revision: the scope is now ahead of (offset 1) or behind
    # (offset -1) the registry. Snapshot and evidence still match, the bucket is not empty.
    reg.current = reg.revision - offset
    assert str(snap.registry_revision) == scope.value and reg.matches(snap)
    assert bucket_id(scope, **parts) in cache.store
    assert cache.get(scope, parts, _public_only(reg)) is None
    assert cache.put(scope, dict(sources=["d1", "d2"]), "b", snap) is None


def test_evidence_change_alone_refuses_a_hit_at_the_current_revision():
    reg = _SplitRegistry()
    reg.publish("d1")
    scope = CacheScope.public(reg.revision)
    reg.current = reg.revision                   # hold the authoritative revision fixed
    parts = dict(sources=["d1"])
    cache = TypedCache(reg)
    assert cache.put(scope, parts, "a", reg.snapshot(["d1"])) is not None
    assert cache.get(scope, parts, _public_only(reg)) == "a"
    reg.withdraw("d1")
    reg.publish("d1")                            # public again at a new visibility revision
    assert cache._is_current_public(scope)       # the revision check alone would admit it
    assert cache.get(scope, parts, _public_only(reg)) is None


def test_unavailable_registry_admits_and_reuses_nothing():
    reg = Registry()
    reg.publish("d1")
    cache = TypedCache(reg)
    scope = CacheScope.public(reg.revision)
    parts = dict(sources=["d1"])
    assert cache.put(scope, parts, "a", reg.snapshot(["d1"])) is not None
    reg.available = False                        # no last-known revision is used instead
    with pytest.raises(RegistryUnavailable):
        reg.authoritative_revision()
    assert cache.get(scope, parts, _public_only(reg)) is None
    assert cache.put(scope, dict(sources=["d1", "x"]), "b", reg.snapshot(["d1"])) is None
    # Account entries do not depend on the public registry revision.
    acct = CacheScope.account("u1")
    assert cache.put(acct, parts, "mine", reg.snapshot(["d1"])) is not None
    assert cache.get(acct, parts, _owner(["d1"])) == "mine"
    reg.available = True
    assert cache.get(scope, parts, _public_only(reg)) == "a"


def test_non_public_evidence_is_never_stored_publicly():
    reg = Registry()
    reg.publish("d1")
    reg.publish("d2")
    reg.withdraw("d2")
    cache = TypedCache(reg)
    assert cache.put(CacheScope.public(reg.revision), dict(sources=["d1", "d2"]), "x",
                     reg.snapshot(["d1", "d2"])) is None
    assert cache.store == {}


def test_account_and_legacy_entries_are_not_served_to_public():
    reg = Registry()
    reg.publish("d1")
    cache = TypedCache(reg)
    parts = dict(sources=["d1"])
    cache.put(CacheScope.account("u1"), parts, "private", reg.snapshot(["d1"]))
    cache.put(CacheScope.legacy_open(), parts, "legacy", reg.snapshot(["d1"]))
    assert cache.get(CacheScope.public(reg.revision), parts, _public_only(reg)) is None
    assert cache.get(CacheScope.account("u2"), parts, _owner(["d1"])) is None
    assert cache.get(CacheScope.account("u1"), parts, _owner(["d1"])) == "private"


def test_a_bucket_hit_does_not_authorize():
    reg = Registry()
    reg.publish("d1")
    cache = TypedCache(reg)
    parts = dict(sources=["d1", "d7"])
    acct = CacheScope.account("u1")
    cache.put(acct, parts, "answer from d1", reg.snapshot(["d1"]))
    # Same bucket, but the caller has since lost access to d1: no hit.
    assert cache.get(acct, parts, _owner(["d7"])) is None
    # No authorization decision at all: no hit, in any kind.
    assert cache.get(acct, parts, None) is None
    pub = CacheScope.public(reg.revision)
    cache.put(pub, dict(sources=["d1"]), "public answer", reg.snapshot(["d1"]))
    assert cache.get(pub, dict(sources=["d1"]), None) is None
    assert cache.get(pub, dict(sources=["d1"]), lambda ids: False) is None
    assert cache.get(pub, dict(sources=["d1"]), _public_only(reg)) == "public answer"


def test_auth_off_never_selects_legacy_open_for_a_public_request():
    for profile in PROFILES:
        with pytest.raises(ScopeError):
            select_scope(profile=profile, public_request=True)        # no registry revision
    with pytest.raises(ScopeError):
        select_scope(profile="single_tenant_legacy", public_request=True, registry_revision=4)
    with pytest.raises(ScopeError):
        select_scope(profile=None, public_request=True, registry_revision=4)   # "auth off"
    with pytest.raises(ScopeError):
        select_scope(profile=None)                                     # no profile, no scope
    got = select_scope(profile="enforced", public_request=True, registry_revision=4)
    assert got == CacheScope.public(4) and got.kind != "legacy_open"


def test_legacy_open_only_from_the_explicit_single_tenant_profile():
    assert select_scope(profile="single_tenant_legacy") == CacheScope.legacy_open()
    assert select_scope(profile="enforced", user_id="u1") == CacheScope.account("u1")
    with pytest.raises(ScopeError):
        select_scope(profile="enforced")                               # no verified user
    for bad in ("legacy", "auth_off", "", "LEGACY_OPEN"):
        with pytest.raises(ScopeError):
            select_scope(profile=bad, user_id="u1")
    # Isolated: the legacy bucket is reachable from no other kind.
    legacy = bucket_id(CacheScope.legacy_open(), ["s"])
    assert legacy not in {bucket_id(s, ["s"]) for s in _all_scopes() if s.kind != "legacy_open"}


def test_job_owners_are_typed_and_anonymous_needs_a_capability():
    jobs = Jobs()
    u1, u2 = Principal("account", "u1"), Principal("account", "u2")
    anon1, anon2 = Principal("public"), Principal("public")
    j_acc, cap_none = jobs.create(u1)
    assert cap_none is None
    assert jobs.can_read(j_acc, u1) and not jobs.can_read(j_acc, u2)
    assert not jobs.can_read(j_acc, anon1)
    j_pub, cap = jobs.create(anon1)
    assert not anon1.same_owner(anon2) and not anon1.same_owner(anon1)
    assert not jobs.can_read(j_pub, anon2) and not jobs.can_read(j_pub, anon1)   # identity is not enough
    assert not jobs.can_read(j_pub, anon2, "wrong")
    assert jobs.can_read(j_pub, anon2, cap)                                       # the capability is
    assert not jobs.can_read(j_pub, u1)
    assert not jobs.can_read("missing", u1)


def test_kinds_are_closed():
    assert KINDS == ("legacy_open", "public", "account")
