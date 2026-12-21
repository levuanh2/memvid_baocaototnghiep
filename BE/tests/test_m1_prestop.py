"""L-M1-5a: opt-in pre-stop readiness marker (Personal Dot design review 6444876191).

The marker only adds a readiness reason. It is not admission control, it never hides
another reason, /health ignores it, and an enabled probe that cannot observe its marker
reports not ready.
"""
import os

import pytest

from app import lifecycle
from app import main
from app.main import app


@pytest.fixture
def ready_app(monkeypatch):
    monkeypatch.setattr(main, "QUERY_GRAPH", object())
    monkeypatch.setenv("RATE_LIMIT_REQUIRE_REDIS", "false")
    monkeypatch.delenv("READINESS_PRESTOP_DIR", raising=False)
    yield app.test_client()


def test_unset_keeps_readiness_unchanged(ready_app):
    assert lifecycle.prestop_reason() is None
    r = ready_app.get("/ready")
    assert r.status_code == 200 and r.get_json()["status"] == "ready"


def test_clean_startup_with_empty_dir_is_ready(ready_app, monkeypatch, tmp_path):
    monkeypatch.setenv("READINESS_PRESTOP_DIR", str(tmp_path))
    assert lifecycle.prestop_reason() is None
    assert ready_app.get("/ready").status_code == 200


def test_marker_present_is_not_ready_but_health_and_requests_are_unchanged(ready_app, monkeypatch, tmp_path):
    monkeypatch.setenv("READINESS_PRESTOP_DIR", str(tmp_path))
    (tmp_path / lifecycle.PRESTOP_MARKER).touch()
    r = ready_app.get("/ready")
    assert r.status_code == 503 and "pre_stop" in r.get_json()["reason"]
    h = ready_app.get("/health")
    assert h.status_code == 200 and h.get_json()["status"] == "ok"
    assert lifecycle.phase() == lifecycle.OPEN     # still serving: not admission control


def test_marker_does_not_hide_other_reasons(ready_app, monkeypatch, tmp_path):
    monkeypatch.setattr(main, "QUERY_GRAPH", None)
    monkeypatch.setenv("READINESS_PRESTOP_DIR", str(tmp_path))
    (tmp_path / lifecycle.PRESTOP_MARKER).touch()
    reasons = ready_app.get("/ready").get_json()["reason"].split(",")
    assert "graph_not_ready" in reasons and "pre_stop" in reasons


@pytest.mark.parametrize("case", ["missing_dir", "not_a_dir", "unreadable_dir"])
def test_enabled_marker_that_cannot_be_observed_is_not_ready(ready_app, monkeypatch, tmp_path, case):
    if case == "missing_dir":
        d = tmp_path / "absent"
    elif case == "not_a_dir":
        d = tmp_path / "file"
        d.write_text("x")
    else:
        if os.geteuid() == 0:
            pytest.skip("root bypasses directory permissions")
        d = tmp_path / "locked"
        d.mkdir()
        d.chmod(0)
    monkeypatch.setenv("READINESS_PRESTOP_DIR", str(d))
    try:
        assert lifecycle.prestop_reason() == "pre_stop_unobservable"
        r = ready_app.get("/ready")
        assert r.status_code == 503 and "pre_stop_unobservable" in r.get_json()["reason"]
    finally:
        if case == "unreadable_dir":
            d.chmod(0o700)


def test_marker_check_error_is_not_ready(ready_app, monkeypatch, tmp_path):
    monkeypatch.setenv("READINESS_PRESTOP_DIR", str(tmp_path))
    real = os.lstat

    def flaky(path, *a, **k):
        if str(path).endswith(lifecycle.PRESTOP_MARKER):
            raise PermissionError("denied")
        return real(path, *a, **k)
    monkeypatch.setattr(lifecycle.os, "lstat", flaky)
    assert lifecycle.prestop_reason() == "pre_stop_unobservable"


def test_stale_marker_keeps_a_new_instance_not_ready_until_removed(ready_app, monkeypatch, tmp_path):
    """Restart on the same directory: startup never clears the marker, so a restart
    cannot reopen by accident; only the controller's removal makes it ready again."""
    monkeypatch.setenv("READINESS_PRESTOP_DIR", str(tmp_path))
    marker = tmp_path / lifecycle.PRESTOP_MARKER
    marker.touch()
    lifecycle._reset_for_tests()                    # stands in for a fresh process
    assert ready_app.get("/ready").status_code == 503
    assert marker.exists()
    marker.unlink()
    assert ready_app.get("/ready").status_code == 200


def test_marker_and_draining_are_both_reported(ready_app, monkeypatch, tmp_path):
    monkeypatch.setenv("READINESS_PRESTOP_DIR", str(tmp_path))
    (tmp_path / lifecycle.PRESTOP_MARKER).touch()
    lifecycle.begin_drain()
    try:
        reasons = ready_app.get("/ready").get_json()["reason"].split(",")
        assert {"pre_stop", "draining"} <= set(reasons)
    finally:
        lifecycle._reset_for_tests()


@pytest.mark.parametrize("kind", ["symlink_to_file", "dangling_symlink", "directory"])
def test_marker_entry_that_is_not_a_regular_file_fails_closed(ready_app, monkeypatch, tmp_path, kind):
    """Personal Dot 6446728059: probe without following indirections and fail closed on an
    invalid entry, rather than reading it as a missing marker."""
    monkeypatch.setenv("READINESS_PRESTOP_DIR", str(tmp_path))
    m = tmp_path / lifecycle.PRESTOP_MARKER
    if kind == "symlink_to_file":
        target = tmp_path / "elsewhere"; target.touch(); m.symlink_to(target)
    elif kind == "dangling_symlink":
        m.symlink_to(tmp_path / "nothing-here")
    else:
        m.mkdir()
    assert lifecycle.prestop_reason() == "pre_stop_unobservable"
    assert ready_app.get("/ready").status_code == 503


def test_symlinked_directory_is_not_followed(ready_app, monkeypatch, tmp_path):
    real = tmp_path / "real"; real.mkdir()
    link = tmp_path / "link"; link.symlink_to(real)
    monkeypatch.setenv("READINESS_PRESTOP_DIR", str(link))
    assert lifecycle.prestop_reason() == "pre_stop_unobservable"
