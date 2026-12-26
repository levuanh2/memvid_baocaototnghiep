"""M1 authenticated-only release: posture the candidate must enforce itself.

Acceptance checks for Dot Business's decisions on PR #330 (comment 7693830943):

- RG-01 is a hard gate. A process in a production role (PROCESS_ROLE web or
  mindmap-worker) must refuse readiness when auth enforcement is absent, off or
  unreadable. A test that sets the flag proves the gate works, not that it is on,
  so the posture has to be checked by the process itself.
- RG-02: HITL and the checkpoint-dependent paths are excluded from M1. The
  exclusion has to be enforced in a production role, not inferred from a
  default: with HITL unset or switched on, the process either resolves HITL off
  or refuses readiness.

The refusal checks are strict xfails tagged RG-01 / RG-02. They fail today and
turn into failures (so the xfail must be removed) once the candidate enforces
the posture. The checks marked "control" pass today and must keep passing: they
show that the only thing flipping readiness is the posture under test.

Contract assumed: the refusal shows on GET /ready (503), the readiness probe the
deploy already uses, and HITL is read through shared.config settings. If the
candidate enforces either somewhere else (for example a startup refusal), these
checks move with that implementation, in the same PR.

Isolated: Flask test client, env set per test, no Redis, no model, no data.
"""
from __future__ import annotations

import pytest

import app.main as main
from shared import config

RG01 = ("RG-01 (open, hard gate): a production-role process reports ready with auth "
        "enforcement absent or off")
RG02 = ("RG-02 (open): HITL is not excluded in a production role; it follows the code "
        "default or the env, and readiness does not refuse it")

ROLES = ("web", "mindmap-worker")
AUTH_NOT_ON = (None, "false", "0", "off", "", "ture")  # unset, off, empty, misspelled


@pytest.fixture()
def posture(monkeypatch):
    """Every readiness input except the posture under test is green."""
    monkeypatch.setattr(main, "QUERY_GRAPH", object())
    monkeypatch.setattr(main, "_admission_available", lambda: None)
    monkeypatch.setattr(main, "_queue_stats_safe", lambda: {})
    for name in ("SKIP_MODEL_LOAD", "RATE_LIMIT_REQUIRE_REDIS", "REDIS_URL"):
        monkeypatch.delenv(name, raising=False)

    def set_env(role, auth, hitl):
        for name, value in (("PROCESS_ROLE", role), ("AUTH_PROTECT_APP_APIS", auth),
                            ("HITL_ENABLED", hitl)):
            if value is None:
                monkeypatch.delenv(name, raising=False)
            else:
                monkeypatch.setenv(name, value)
        config.reload()

    yield set_env
    monkeypatch.undo()
    config.reload()


def _ready(client) -> int:
    return client.get("/ready").status_code


# ---- RG-01: auth enforcement is a readiness precondition --------------------

@pytest.mark.parametrize("role", ROLES)
def test_control_production_role_is_ready_with_auth_on_and_hitl_off(client, posture, role):
    posture(role, "true", "0")
    assert _ready(client) == 200


@pytest.mark.xfail(strict=True, reason=RG01)
@pytest.mark.parametrize("auth", AUTH_NOT_ON)
@pytest.mark.parametrize("role", ROLES)
def test_production_role_refuses_readiness_without_auth_enforcement(client, posture, role, auth):
    posture(role, auth, "0")
    assert _ready(client) == 503


def test_control_non_production_box_is_not_held_to_the_release_posture(client, posture):
    posture(None, "false", "0")
    assert _ready(client) == 200


# ---- RG-02: HITL / checkpoint paths excluded in a production role ----------

def _hitl_excluded(client) -> bool:
    return (not config.get_settings().hitl_enabled) or _ready(client) == 503


def test_control_explicit_hitl_off_is_ready(client, posture):
    posture("web", "true", "0")
    assert config.get_settings().hitl_enabled is False
    assert _ready(client) == 200


@pytest.mark.xfail(strict=True, reason=RG02)
@pytest.mark.parametrize("hitl", (None, "1"))
def test_production_role_excludes_hitl_whatever_the_env_says(client, posture, hitl):
    posture("web", "true", hitl)
    assert _hitl_excluded(client)
