"""M1 authenticated-only release: posture the candidate must enforce itself.

Acceptance checks for Dot Business's decisions on PR #330 (comment 7693830943):

- RG-01 is a hard gate. A process in a production role must refuse readiness
  when auth enforcement is absent, off or unreadable. A test that sets the flag
  proves the gate works, not that it is on, so the posture is checked by the
  process itself.
- RG-02: HITL and the checkpoint-dependent paths are excluded from M1. With HITL
  unset (code default on) or switched on, a production role refuses readiness.

Every refusal asserts the specific reason in the /ready body, so a refusal for
some other cause cannot pass for the posture under test. Each role has an
explicit good control (auth on, HITL off, ready 200) built from the same inputs.

Scope, stated plainly:
- Only the web role serves GET /ready. In docker-compose.prod.yml the backend
  service sets PROCESS_ROLE=web; the mindmap-worker service runs
  `python -m app.jobs.guided_worker`, which serves no HTTP and never calls
  `_readiness()`. The mindmap-worker cases below exercise the shared readiness
  function only; they are NOT evidence that the worker process refuses to run
  with the wrong posture. Credit RG-01/RG-02 for the web role only.
- Nothing here shows that deploy, rollback or restore probe /ready: the compose
  healthcheck and the scripts poll /health. Admission gated on /ready is a
  separate acceptance item (RG-12).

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


AUTH_REASON = "auth_enforcement_off_in_production"
HITL_REASON = "hitl_enabled_in_production"


def _ready(client) -> int:
    return client.get("/ready").status_code


def _refusal(client) -> set[str]:
    """Assert /ready refuses and return the reasons it gives."""
    resp = client.get("/ready")
    assert resp.status_code == 503
    return set((resp.get_json() or {}).get("reason", "").split(","))


# ---- RG-01: auth enforcement is a readiness precondition --------------------

@pytest.mark.parametrize("role", ROLES)
def test_control_production_role_is_ready_with_auth_on_and_hitl_off(client, posture, role):
    posture(role, "true", "0")
    resp = client.get("/ready")
    assert resp.status_code == 200
    assert "reason" not in (resp.get_json() or {})


@pytest.mark.parametrize("auth", AUTH_NOT_ON)
@pytest.mark.parametrize("role", ROLES)
def test_production_role_refuses_readiness_without_auth_enforcement(client, posture, role, auth):
    posture(role, auth, "0")
    assert _refusal(client) == {AUTH_REASON}


def test_control_non_production_box_is_not_held_to_the_release_posture(client, posture):
    posture(None, "false", "0")
    assert _ready(client) == 200


# ---- RG-02: HITL / checkpoint paths excluded in a production role ----------

@pytest.mark.parametrize("hitl", (None, "1", "true"))
@pytest.mark.parametrize("role", ROLES)
def test_production_role_refuses_readiness_with_hitl_on(client, posture, role, hitl):
    posture(role, "true", hitl)
    assert config.get_settings().hitl_enabled is True
    assert _refusal(client) == {HITL_REASON}


@pytest.mark.parametrize("role", ROLES)
def test_production_role_gives_both_reasons_when_both_are_wrong(client, posture, role):
    posture(role, "false", "1")
    assert _refusal(client) == {AUTH_REASON, HITL_REASON}


@pytest.mark.parametrize("role", ROLES)
def test_control_explicit_hitl_off_is_ready(client, posture, role):
    posture(role, "true", "0")
    assert config.get_settings().hitl_enabled is False
    assert _ready(client) == 200


# ---- Effective role env of the candidate's production compose --------------

def _compose_services():
    import pathlib
    yaml = pytest.importorskip("yaml")
    path = pathlib.Path(__file__).resolve().parents[2] / "docker-compose.prod.yml"
    return yaml.safe_load(path.read_text())["services"]


def test_candidate_compose_runs_the_web_role_on_the_backend():
    env = _compose_services()["backend"]["environment"]
    assert env["PROCESS_ROLE"] == "web"


def test_candidate_worker_role_serves_no_ready_probe():
    """Documents the scope limit above: the worker is not gated by /ready."""
    worker = _compose_services()["mindmap-worker"]
    assert worker["environment"]["PROCESS_ROLE"] == "mindmap-worker"
    assert worker["command"] == ["python", "-m", "app.jobs.guided_worker"]
    assert "healthcheck" not in worker
