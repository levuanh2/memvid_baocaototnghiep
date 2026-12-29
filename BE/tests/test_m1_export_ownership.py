"""M1 authenticated-only release: mind-map export ownership (M1-PD-001 / RG-10).

Personal Dot's review of PR #330 (M1-PD-001): a signed-in user is not the
owner of an export. Under AUTH_PROTECT_APP_APIS the export status, cancel and
download routes must deny an export whose ownership is absent (a legacy row
written while auth was off, user_id empty) or belongs to someone else, and
must serve only the authenticated owner.

Today the candidate treats an ownerless export as open to any signed-in user
on all four channels (status, cancel, bearer download, signed-token download).
Those four checks are strict xfails pinned to M1-PD-001: they turn into
failures, so the xfail has to be removed, the moment the proposed patch in
docs/release/m1/patches/M1-PD-001-export-ownership.patch (or an equivalent)
lands. The owner and foreign-owner checks are plain tests that pass today and
must keep passing after the patch.

Isolated: jobs_store.get_job is replaced by an in-memory dict and the export
directory is a pytest tmp dir. No real job store, file store or user data.
"""
from __future__ import annotations

import pytest

PAYLOAD = b"%PDF-1.4 m1-export-ownership-probe"
OWNER = "m1-export-owner"
OTHER = "m1-export-other"
PD001 = (
    "M1-PD-001 (open, release blocker for the authenticated-only scope): an export "
    "with no recorded owner is served to any signed-in user; signing in is not ownership"
)


@pytest.fixture()
def env(client, monkeypatch, tmp_path):
    import app.main as main
    from app.domains.jobs import export_jobs
    from app.domains.jobs import jobs_store as js

    jobs: dict[str, dict] = {}
    cancelled: list[str] = []
    monkeypatch.setattr(js, "get_job", lambda jid: jobs.get(jid))
    monkeypatch.setattr(js, "request_cancel", lambda jid: cancelled.append(jid))
    monkeypatch.setattr(export_jobs, "export_output_dir", lambda: tmp_path)
    monkeypatch.setattr(main, "_run_jobs_maintenance", lambda: None, raising=False)
    monkeypatch.setattr(main, "_auth_protect_enabled", lambda: True)

    def add_job(job_id: str, owner):
        jobs[job_id] = {
            "job_id": job_id, "job_type": export_jobs.EXPORT_JOB_TYPE, "status": "done",
            "progress": 100, "stage": "done", "error": None, "error_code": None,
            "result": {"format": "pdf"}, "user_id": owner, "map_id": None,
        }
        (tmp_path / f"{job_id}.pdf").write_bytes(PAYLOAD)

    def as_user(uid):
        monkeypatch.setattr(main, "_current_user_id", lambda: uid)

    return main, export_jobs, add_job, as_user, cancelled


def _refused(resp) -> bool:
    return resp.status_code in (401, 403, 404) and PAYLOAD not in resp.get_data()


# ---- ownerless (legacy) export under auth: must be denied -------------------

@pytest.mark.xfail(strict=True, reason=PD001)
def test_ownerless_export_status_is_hidden_from_a_signed_in_non_owner(client, env):
    _main, _ej, add_job, as_user, _c = env
    add_job("legacy-1", None)
    as_user(OTHER)
    resp = client.get("/mindmaps/exports/legacy-1")
    assert resp.status_code == 404
    assert "download_token" not in (resp.get_json() or {})


@pytest.mark.xfail(strict=True, reason=PD001)
def test_ownerless_export_cannot_be_cancelled_by_a_signed_in_non_owner(client, env):
    _main, _ej, add_job, as_user, cancelled = env
    add_job("legacy-2", "")
    as_user(OTHER)
    assert client.post("/mindmaps/exports/legacy-2/cancel").status_code == 404
    assert cancelled == []


@pytest.mark.xfail(strict=True, reason=PD001)
def test_ownerless_export_bearer_download_is_refused(client, env):
    _main, _ej, add_job, as_user, _c = env
    add_job("legacy-3", None)
    as_user(OTHER)
    assert _refused(client.get("/mindmaps/exports/legacy-3/download"))


@pytest.mark.xfail(strict=True, reason=PD001)
def test_ownerless_export_token_download_is_refused(client, env):
    _main, export_jobs, add_job, as_user, _c = env
    add_job("legacy-4", None)
    as_user(None)  # direct browser navigation: no bearer, token only
    for token_uid in (OTHER, None):  # a token the status route would mint, and a pre-auth one
        token = export_jobs.make_download_token("legacy-4", token_uid)
        assert _refused(client.get(f"/mindmaps/exports/legacy-4/download?token={token}")), token_uid


def test_ownerless_export_is_refused_without_any_identity(client, env):
    _main, _ej, add_job, as_user, _c = env
    add_job("legacy-5", None)
    as_user(None)
    assert client.get("/mindmaps/exports/legacy-5").status_code == 401
    assert _refused(client.get("/mindmaps/exports/legacy-5/download"))


# ---- owned export: only the owner, on every channel ------------------------

def test_owner_reads_and_downloads_on_every_channel(client, env):
    _main, export_jobs, add_job, as_user, _c = env
    add_job("owned-1", OWNER)
    as_user(OWNER)
    status = client.get("/mindmaps/exports/owned-1")
    assert status.status_code == 200
    token = status.get_json()["download_token"]
    bearer = client.get("/mindmaps/exports/owned-1/download")
    assert bearer.status_code == 200 and bearer.get_data() == PAYLOAD
    as_user(None)
    signed = client.get(f"/mindmaps/exports/owned-1/download?token={token}")
    assert signed.status_code == 200 and signed.get_data() == PAYLOAD


def test_foreign_owned_export_is_refused_on_every_channel(client, env):
    _main, export_jobs, add_job, as_user, cancelled = env
    add_job("owned-2", OWNER)
    as_user(OTHER)
    assert client.get("/mindmaps/exports/owned-2").status_code == 404
    assert client.post("/mindmaps/exports/owned-2/cancel").status_code == 404 and cancelled == []
    assert _refused(client.get("/mindmaps/exports/owned-2/download"))
    as_user(None)
    for token_uid in (OTHER, None, ""):
        token = export_jobs.make_download_token("owned-2", token_uid)
        assert _refused(client.get(f"/mindmaps/exports/owned-2/download?token={token}")), token_uid
    # A valid token for one job never opens another job.
    token = export_jobs.make_download_token("owned-1", OWNER)
    assert _refused(client.get(f"/mindmaps/exports/owned-2/download?token={token}"))
