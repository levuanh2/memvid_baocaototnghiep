"""M1 authenticated-only release candidate: acceptance checks.

These checks describe the release posture AUTH_PROTECT_APP_APIS=true. They do not
replace the feature isolation suites (test_stem_tenant_isolation,
test_mr_r3_authorized_scope, test_mindmap_export_scope*, test_ownership): those prove
that an authenticated user only sees their own documents. This file proves the outer
ring that a release depends on:

1. Every route in the live url_map refuses a caller with no identity, a forged,
   expired or tampered token, a token for an unknown user and a token revoked by
   logout-all. The public allowlist is explicit and reviewed; a new route that is not
   gated fails here, not in production.
2. The public allowlist returns no user data.
3. A job owned by user A cannot be read by user B through polling, SSE, resume or the
   timeline. The answer and its job id never appear in B's response.
4. Cache keys are scoped per user under enforcement and never fall back to "public".
5. No adaptive router is wired into the release, and the optional keyword Supervisor
   is off by default.
6. RG-01 (open): the production configuration does not pin the posture. Strict xfail,
   so the fix flips it to a pass.

Synthetic users only: the user store is replaced by an in-memory fake, tokens are real.
"""

from __future__ import annotations

import pathlib
import re
import time
import uuid

import pytest

from app.domains.auth import tokens

REPO = pathlib.Path(__file__).resolve().parents[2]
MARKER = "m1-auth-only-marker-7d1c"

UID_A = "m1-user-A"
UID_B = "m1-user-B"

# Reviewed public surface for the authenticated-only release. Key: (rule, method).
PUBLIC = {
    ("/", "GET"): "liveness text, no data",
    ("/health", "GET"): "deploy health gate; build/revision only",
    ("/ready", "GET"): "readiness; counters only",
    ("/api/config/status", "GET"): "names and booleans only (pinned below)",
    ("/api/vision/status", "GET"): "vision availability (pinned below)",
    ("/auth/login", "POST"): "sign-in",
    ("/auth/register", "POST"): "sign-up",
    ("/auth/password-reset", "POST"): "reset by token",
    ("/auth/logout", "POST"): "stateless no-op",
    ("/static/<path:filename>", "GET"): "Flask static files",
}

# Routes that answer 404 for an unknown id BEFORE checking identity. Still a refusal,
# recorded so the list cannot grow silently.
PREAUTH_404 = {
    ("/mindmaps/exports/<job_id>/download", "GET"):
        "unknown export job is 404; a known job without identity is 401 (signed link or bearer)",
}

CONFIG_STATUS_KEYS = {
    "ingest_origin", "llm_providers", "embedding", "rerank", "vision",
    "index_persistence_enabled", "supabase_storage_configured", "skip_model_load",
    "fpt_api_key_present",
}
VISION_STATUS_KEYS = {"available", "model", "max_image_mb"}


class FakeUsers:
    """Two synthetic users; token_version can be bumped to revoke sessions."""

    def __init__(self):
        self.rows = {
            uid: {"user_id": uid, "email": f"{uid}@example.invalid", "display_name": uid,
                  "role": "learner", "avatar_url": None, "token_version": 1}
            for uid in (UID_A, UID_B)
        }

    def get_by_id(self, user_id):
        row = self.rows.get(str(user_id))
        return dict(row) if row else None

    def bump_token_version(self, user_id):
        self.rows[str(user_id)]["token_version"] += 1


@pytest.fixture
def protected(client, monkeypatch):
    """The release posture: enforcement on, synthetic user store, conversations on."""
    from app.domains.auth import service, users_store
    import app.main as be

    fake = FakeUsers()
    monkeypatch.setenv("AUTH_PROTECT_APP_APIS", "true")
    monkeypatch.setattr(service, "users_store", fake)
    monkeypatch.setattr(users_store, "get_by_id", fake.get_by_id)
    monkeypatch.setattr(users_store, "bump_token_version", fake.bump_token_version)
    # Conversation routes answer 404 before the gate when the feature is off; turn it on
    # so the sweep reaches the gate itself.
    monkeypatch.setattr(be, "_conversation_enabled", lambda: True)
    return fake


def _bearer(tok: str) -> dict:
    return {"Authorization": f"Bearer {tok}"}


def _concrete(rule: str) -> str:
    """Fill a url rule with synthetic values that match no real row."""
    def fill(m):
        conv, name = m.group(1), m.group(2)
        if conv == "int":
            return "987654321"
        if conv == "path":
            return "m1-probe/none.txt"
        return f"m1-probe-{name}"
    return re.sub(r"<(?:(\w+):)?(\w+)>", lambda m: fill(m), rule)


def _identities(users: FakeUsers) -> dict:
    """Every identity that must be refused, by name."""
    good_a = tokens.make_token(users.rows[UID_A])
    stale = tokens.make_token(users.rows[UID_B])
    users.bump_token_version(UID_B)  # logout-all: the old token no longer matches
    return {
        "missing": {},
        "garbage": _bearer("not-a-token"),
        "basic": {"Authorization": "Basic bTE6bTE="},
        "tampered": _bearer(good_a[:-2] + ("AA" if not good_a.endswith("AA") else "BB")),
        "unknown_user": _bearer(tokens.make_token({"user_id": "m1-ghost", "token_version": 1})),
        "revoked": _bearer(stale),
    }


def _routes():
    import app.main as be
    out = []
    for r in be.app.url_map.iter_rules():
        for m in sorted((r.methods or set()) - {"HEAD", "OPTIONS"}):
            out.append((str(r.rule), m))
    return sorted(out)


# ── 1. Gate completeness ────────────────────────────────────────────────────

def test_every_non_public_route_refuses_every_bad_identity(client, protected):
    routes = _routes()
    assert len(routes) > 100, "url_map looks empty; the sweep would prove nothing"
    idents = _identities(protected)
    failures = []
    for rule, method in routes:
        if (rule, method) in PUBLIC:
            continue
        allowed = {401}
        if (rule, method) in PREAUTH_404:
            allowed = {401, 404}
        path = _concrete(rule)
        for name, headers in idents.items():
            r = client.open(path, method=method, headers=headers, json={})
            body = r.get_data(as_text=True)
            if r.status_code not in allowed or MARKER in body:
                failures.append(f"{method} {rule} [{name}] -> {r.status_code}")
    assert not failures, "routes that did not refuse a bad identity:\n" + "\n".join(failures)


def test_expired_token_is_refused(client, protected, monkeypatch):
    tok = tokens.make_token(protected.rows[UID_A])
    assert client.get("/auth/me", headers=_bearer(tok)).status_code == 200
    monkeypatch.setenv("AUTH_TOKEN_TTL_SEC", "-1")
    for path in ("/auth/me", "/api/documents", "/stats", "/summaries", "/mindmaps"):
        assert client.get(path, headers=_bearer(tok)).status_code == 401, path


def test_valid_identity_passes_the_gate(client, protected):
    """Positive control: the sweep above is not green because everything is 401."""
    tok = tokens.make_token(protected.rows[UID_A])
    r = client.get("/auth/me", headers=_bearer(tok))
    assert r.status_code == 200
    assert r.get_json()["user"]["id"] == UID_A


def test_public_allowlist_matches_live_routes(client):
    """An allowlisted route that disappears or is renamed must be reviewed again."""
    live = set(_routes())
    missing = [k for k in list(PUBLIC) + list(PREAUTH_404) if k not in live]
    assert not missing, f"allowlist entries without a live route: {missing}"


# ── 2. Public surface returns no user data ──────────────────────────────────

def _seed_query_job(owner: str) -> str:
    import app.main as be
    jid = f"m1-job-{uuid.uuid4().hex}"
    with be.query_jobs_lock:
        be.query_jobs[jid] = {
            "status": "done", "error": None, "created_at": time.time(),
            "user_id": owner, "thread_id": jid,
            "result": {"payload": {"answer": MARKER}, "status": 200},
        }
    return jid


def _drop_query_job(jid: str) -> None:
    import app.main as be
    with be.query_jobs_lock:
        be.query_jobs.pop(jid, None)


def test_public_routes_leak_no_user_data(client, protected):
    jid = _seed_query_job(UID_A)
    try:
        for (rule, method) in PUBLIC:
            if method != "GET" or "<" in rule:
                continue
            body = client.get(rule).get_data(as_text=True)
            assert MARKER not in body and jid not in body and UID_A not in body, rule
        cfg = client.get("/api/config/status").get_json()
        assert set(cfg) == CONFIG_STATUS_KEYS, "public config surface changed: review it"
        vis = client.get("/api/vision/status").get_json()
        assert set(vis) == VISION_STATUS_KEYS, "public vision surface changed: review it"
    finally:
        _drop_query_job(jid)


# ── 3. Cross-user delivery: poll, SSE, resume, timeline ─────────────────────

def test_job_of_user_a_is_invisible_to_user_b_on_every_channel(client, protected):
    tok_a = tokens.make_token(protected.rows[UID_A])
    tok_b = tokens.make_token(protected.rows[UID_B])
    jid = _seed_query_job(UID_A)
    try:
        own = client.get(f"/query-status/{jid}", headers=_bearer(tok_a))
        assert own.status_code == 200, "owner must reach their own job (positive control)"

        probes = [
            ("GET", f"/query-status/{jid}"),
            ("GET", f"/query-stream/{jid}"),
            ("POST", f"/query-resume/{jid}"),
            ("GET", f"/jobs/{jid}/timeline"),
        ]
        for method, path in probes:
            r = client.open(path, method=method, headers=_bearer(tok_b),
                            json={"action": "approve"})
            body = r.get_data(as_text=True)
            assert r.status_code in (403, 404), f"{method} {path} -> {r.status_code}"
            assert MARKER not in body, f"{method} {path} leaked the answer"
            assert r.mimetype != "text/event-stream", f"{method} {path} opened a stream"
    finally:
        _drop_query_job(jid)


def test_unknown_and_foreign_jobs_look_the_same(client, protected):
    """No existence oracle: a foreign job and a job that never existed answer alike."""
    tok_b = tokens.make_token(protected.rows[UID_B])
    jid = _seed_query_job(UID_A)
    try:
        foreign = client.get(f"/query-status/{jid}", headers=_bearer(tok_b))
        unknown = client.get(f"/query-status/m1-job-{uuid.uuid4().hex}", headers=_bearer(tok_b))
        assert (foreign.status_code, foreign.get_json()) == (unknown.status_code, unknown.get_json())
    finally:
        _drop_query_job(jid)


# ── 4. Cache scope under enforcement ────────────────────────────────────────

def test_cache_scope_is_per_user_and_never_public(protected):
    import app.main as be
    from app.domains.cache import llm_cache

    a, b, none = be._cache_scope_for(UID_A), be._cache_scope_for(UID_B), be._cache_scope_for(None)
    assert len({a, b, none}) == 3
    assert "public" not in {a, b, none}

    def bucket(scope):
        return llm_cache._bucket_id(["doc"], "vi", None, True, scope, index_ver="iv", epoch="e")

    def retrieval(scope):
        return llm_cache._retrieval_key("q", ["doc"], 5, None, "vi", scope, version="v")

    assert bucket(a) != bucket(b) and bucket(a) != bucket("public")
    assert retrieval(a) != retrieval(b) and retrieval(a) != retrieval("public")


# ── 5. Not in this release ──────────────────────────────────────────────────

def test_no_adaptive_router_is_wired_into_the_release(client):
    hits = []
    for p in (REPO / "BE" / "app").rglob("*.py"):
        text = p.read_text(encoding="utf-8", errors="replace")
        if re.search(r"ADAPTIVE_ROUT|adaptive_router|AdaptiveRouter", text):
            hits.append(str(p.relative_to(REPO)))
    assert not hits, f"adaptive router code in the serving app: {hits}"
    assert not [r for r, _ in _routes() if "router" in r.lower() or "adaptive" in r.lower()]


def test_keyword_supervisor_is_off_unless_configured(monkeypatch):
    import shared.config as cfg
    monkeypatch.delenv("SUPERVISOR_ENABLED", raising=False)
    try:
        assert cfg.reload().supervisor_enabled is False
    finally:
        cfg.reload()


# ── 6. RG-01: the posture is not pinned by the deploy configuration ─────────

@pytest.mark.xfail(strict=True, reason=(
    "RG-01 (open): docker-compose.prod.yml and validate_env do not pin "
    "AUTH_PROTECT_APP_APIS; the code default is false, so the posture rests on the host "
    ".env alone. See docs/release/m1/RELEASE-GATE-REVIEW.md. If the fix lands elsewhere "
    "(for example /ready), move this check with it."))
def test_production_compose_pins_authenticated_only_posture():
    text = (REPO / "docker-compose.prod.yml").read_text(encoding="utf-8")
    assert re.search(r'^\s+AUTH_PROTECT_APP_APIS:\s*"?(true|1)"?\s*$', text, re.M)


def test_enforcement_is_read_per_request(monkeypatch):
    """The sweep relies on the gate reading the flag per call, not at import."""
    import app.main as be
    monkeypatch.setenv("AUTH_PROTECT_APP_APIS", "true")
    assert be._auth_protect_enabled() is True
    monkeypatch.setenv("AUTH_PROTECT_APP_APIS", "false")
    assert be._auth_protect_enabled() is False
