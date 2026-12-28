"""S6a producer inventory: actual Flask URL map and affirmative isolation guard.

Use only supplied synthetic view callbacks. No data-store reads are needed to
show that a disabled producer cannot execute in the new principal mode.
"""
from __future__ import annotations

import re
from unittest.mock import Mock

import pytest

from app.domains.auth.public_producer_inventory import (
    ALLOWED_GROUPS, GROUPS, ROUTE_GROUP, public_route_allowed,
)


def test_actual_flask_routes_have_exactly_one_inventory_disposition(client):
    from app.main import app

    actual = set()
    for rule in app.url_map.iter_rules():
        methods = set(rule.methods or ())
        if "GET" in methods:
            methods.discard("HEAD")
        if rule.provide_automatic_options:
            methods.discard("OPTIONS")
        actual.update((rule.endpoint, rule.rule, method) for method in methods)
    assert sum(len(rules) for rules in GROUPS.values()) == len(ROUTE_GROUP)
    assert actual == set(ROUTE_GROUP), {
        "unmapped": actual - set(ROUTE_GROUP), "obsolete": set(ROUTE_GROUP) - actual,
    }


def _path(pattern):
    return re.sub(r"<(?:[^:>]+:)?[^>]+>", "1", pattern)


BLOCKED = sorted(rule for rule, group in ROUTE_GROUP.items() if group not in ALLOWED_GROUPS)


@pytest.mark.parametrize("endpoint,pattern,method", BLOCKED)
def test_blocked_producer_returns_fixed_denial_before_view(client, monkeypatch, endpoint, pattern, method):
    import app.main as be

    monkeypatch.setenv("SEC04_ANONYMOUS_PUBLIC_SCOPE", "1")
    monkeypatch.setenv("AUTH_PROTECT_APP_APIS", "false")
    producer = Mock(return_value=("synthetic producer sentinel", 200))
    monkeypatch.setitem(be.app.view_functions, endpoint, producer)
    r = client.open(_path(pattern), method=method)
    assert r.status_code == 403
    assert r.get_json() == {"error": "forbidden_source"}
    producer.assert_not_called()


@pytest.mark.parametrize("auth,flag", [("true", "1"), ("false", "0")])
def test_legacy_or_authenticated_dispatch_is_unchanged(client, monkeypatch, auth, flag):
    import app.main as be

    monkeypatch.setenv("AUTH_PROTECT_APP_APIS", auth)
    monkeypatch.setenv("SEC04_ANONYMOUS_PUBLIC_SCOPE", flag)
    producer = Mock(return_value=("synthetic view control", 200))
    monkeypatch.setitem(be.app.view_functions, "memory_tree_status", producer)
    assert client.get("/memory-tree-status").get_data(as_text=True) == "synthetic view control"
    producer.assert_called_once()


def test_unknown_route_or_method_not_implicitly_granted():
    assert public_route_allowed("query", "/query", "POST")
    assert public_route_allowed("query", "/query", "OPTIONS", automatic_options=True)
    assert not public_route_allowed("query", "/query", "OPTIONS")
    assert not public_route_allowed("query", "/query", "GET")
    assert not public_route_allowed("query", "/new-alias", "POST")
    assert not public_route_allowed("new_producer", "/query", "POST")
    assert not public_route_allowed("memory_tree_status", "/memory-tree-status", "OPTIONS", automatic_options=True)


def test_inventory_denies_synthetic_new_view_before_invocation(monkeypatch, client):
    # Exercise actual guard on a separately registered synthetic app; never modify
    # the production app's route registry or use real document records.
    from flask import Flask
    import app.main as be

    monkeypatch.setenv("AUTH_PROTECT_APP_APIS", "false")
    monkeypatch.setenv("SEC04_ANONYMOUS_PUBLIC_SCOPE", "1")
    fixture = Flask(__name__)
    fixture.before_request(be._sec04_public_producer_guard)
    producer = Mock(return_value=("synthetic new producer", 200))
    fixture.add_url_rule("/new-producer", endpoint="new_producer", view_func=lambda: producer())
    with fixture.test_client() as c:
        r = c.get("/new-producer")
    assert r.status_code == 403
    producer.assert_not_called()


def test_public_control_healthy_response_has_only_bounded_fields(client, monkeypatch):
    import app.main as be

    revision = "2479a32a1c020c31be83fd2eacbaee7836b19fde"
    monkeypatch.setenv("AUTH_PROTECT_APP_APIS", "false")
    monkeypatch.setenv("SEC04_ANONYMOUS_PUBLIC_SCOPE", "1")
    monkeypatch.setenv("APP_BUILD_SHA", revision.upper())
    monkeypatch.setenv("SKIP_MODEL_LOAD", "1")
    monkeypatch.delenv("PROCESS_ROLE", raising=False)
    monkeypatch.setattr(be, "QUERY_GRAPH", object())
    monkeypatch.setattr(be, "INGEST_GRAPH", object())
    monkeypatch.setattr(be, "QUERY_GRAPH_BUILD_ERROR", None)
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.get_json() == {
        "status": "ok", "mode": "ci", "query_graph_ready": True,
        "ingest_graph_ready": True, "revision": revision,
    }


def test_public_control_build_failure_emits_only_fixed_category(client, monkeypatch):
    import app.main as be

    monkeypatch.setenv("AUTH_PROTECT_APP_APIS", "false")
    monkeypatch.setenv("SEC04_ANONYMOUS_PUBLIC_SCOPE", "1")
    monkeypatch.setenv("SKIP_MODEL_LOAD", "1")
    monkeypatch.delenv("PROCESS_ROLE", raising=False)
    monkeypatch.setenv("APP_BUILD_SHA", "not-a-revision")
    monkeypatch.delenv("RENDER_GIT_COMMIT", raising=False)
    monkeypatch.setattr(be, "QUERY_GRAPH", None)
    monkeypatch.setattr(be, "INGEST_GRAPH", object())
    monkeypatch.setattr(be, "QUERY_GRAPH_BUILD_ERROR", "synthetic build diagnostic marker")
    resp = client.get("/health")
    assert resp.status_code == 200  # liveness is not readiness
    assert resp.get_json() == {
        "status": "ok", "mode": "ci", "query_graph_ready": False,
        "ingest_graph_ready": True, "revision": "unknown",
        "query_graph_error": "query_graph_build_failed",
    }


@pytest.mark.parametrize("auth,flag", [("true", "1"), ("false", "0")])
def test_control_existing_diagnostic_contract_outside_new_principal(client, monkeypatch, auth, flag):
    import app.main as be

    marker = "synthetic diagnostic marker"
    monkeypatch.setenv("AUTH_PROTECT_APP_APIS", auth)
    monkeypatch.setenv("SEC04_ANONYMOUS_PUBLIC_SCOPE", flag)
    monkeypatch.setattr(be, "QUERY_GRAPH_BUILD_ERROR", marker)
    r = client.get("/health")
    assert r.status_code == 200
    assert r.get_json()["query_graph_error"] == marker


@pytest.mark.parametrize("graph_ready", [True, False])
def test_public_ready_has_bounded_reason_and_no_raw_queue_diagnostic(client, monkeypatch, graph_ready):
    import app.main as be

    monkeypatch.setenv("AUTH_PROTECT_APP_APIS", "false")
    monkeypatch.setenv("SEC04_ANONYMOUS_PUBLIC_SCOPE", "1")
    monkeypatch.setenv("REDIS_URL", "")
    monkeypatch.setenv("SKIP_MODEL_LOAD", "1")
    monkeypatch.delenv("PROCESS_ROLE", raising=False)
    monkeypatch.setattr(be, "QUERY_GRAPH", object() if graph_ready else None)
    monkeypatch.setattr(be._redis_client, "get_redis", lambda: None)
    monkeypatch.setattr(be, "_admission_available", lambda: 1)
    monkeypatch.setattr(be, "_queue_stats_safe", lambda: {
        "enabled": False, "queued_count": 0, "error": "synthetic diagnostic marker",
    })
    r = client.get("/ready")
    expected = {
        "status": "ready" if graph_ready else "not_ready", "redis": "disabled",
        "llm_gateway": "unknown", "query_graph_ready": graph_ready,
        "admission_available": 1, "queue_enabled": False, "queue_depth": 0,
    }
    if not graph_ready:
        expected["reason"] = "graph_not_ready"
    assert r.status_code == (200 if graph_ready else 503)
    assert r.get_json() == expected
