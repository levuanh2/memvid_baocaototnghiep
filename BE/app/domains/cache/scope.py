"""SEC-03 key partitions. Only server-side AuthorizedScope grants select a partition."""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Literal

from shared.interfaces.rag import AuthorizedScope


def enabled() -> bool:
    return os.getenv("SEC03_TYPED_CACHE", "").strip().lower() in {"1", "true", "yes", "on"}


def _legacy_profile() -> bool:
    return (os.getenv("SEC03_CACHE_PROFILE") == "single_tenant_legacy"
            and os.getenv("SEC04_ANONYMOUS_PUBLIC_SCOPE", "").strip().lower()
            not in {"1", "true", "yes", "on"})


@dataclass(frozen=True, slots=True)
class CacheScope:
    grant: AuthorizedScope

    @property
    def kind(self) -> Literal["account", "public", "legacy_open"]:
        if self.grant.public_registry is not None:
            return "public"
        if self.grant.auth_protected:
            return "account"
        return "legacy_open"

    @property
    def tag(self) -> str:
        registry = self.grant.public_registry
        value = str(registry.generation) if registry else (self.grant.user_id or "")
        return f"v2\x1f{self.kind}\x1f{len(value.encode('utf-8'))}:{value}"


ScopeInput = str | CacheScope | None


def select(grant: AuthorizedScope | None) -> CacheScope | None:
    if type(grant) is not AuthorizedScope:
        return None
    if grant.public_registry is not None:
        if not grant.public_registry.generation or not grant.public_registry.documents:
            return None
    elif grant.auth_protected:
        if type(grant.user_id) is not str or grant.user_id == "\x00__no_user__":
            return None
        try:
            grant.user_id.encode("utf-8")
        except UnicodeEncodeError:
            return None
    elif grant.user_id is not None or not _legacy_profile():
        return None
    return CacheScope(grant)


def usable(scope: object) -> bool:
    # These caches have neither an immutable generation evidence snapshot nor a
    # live authoritative comparison. Even a valid public grant cannot use them.
    return (type(scope) is CacheScope and select(scope.grant) is not None
            and scope.kind != "public")


def component(scope: object) -> str | None:
    if enabled():
        return scope.tag if usable(scope) else None
    return str(scope or "public")


class AnswerKey(str):
    """Keep proof in process only. A serialized checkpoint loses eligibility."""
    __slots__ = ("scope", "authorize", "records", "proof")
    scope: CacheScope

    def __new__(cls, value: str, scope: CacheScope, authorize=None, records=(), proof=None):
        key = super().__new__(cls, value)
        key.scope = scope
        key.authorize = authorize
        key.records = records
        key.proof = proof
        return key


def accepts_key(key: object) -> bool:
    if enabled():
        return type(key) is AnswerKey and usable(key.scope)
    return not isinstance(key, AnswerKey)


def answer_scope(key: object, data: dict):
    if not enabled():
        return None if "sc2" in data else (data.get("cache_scope") or "public")
    if (type(key) is AnswerKey and usable(key.scope) and data.get("sc2") == key.scope.tag
            and "cache_scope" not in data and {"gen", "epoch", "index_version"} <= data.keys()):
        return key.scope
    return None
