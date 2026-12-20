"""M1 L-M1-1: an old ownerless export must not become available when auth is enabled."""
from __future__ import annotations


def test_ownerless_retained_export_is_denied_after_auth_is_enabled(client, monkeypatch, tmp_path):
    import app.main as api
    from app.domains.jobs import export_jobs, jobs_store

    job_id = "fixture-m1-ownerless-retained"
    route = f"/mindmaps/exports/{job_id}"
    state = {"auth_required": False, "user": None}
    monkeypatch.setattr(api, "_auth_protect_enabled", lambda: state["auth_required"])
    monkeypatch.setattr(api, "_current_user_id", lambda: state["user"])
    monkeypatch.setattr(export_jobs, "export_output_dir", lambda: tmp_path)

    jobs_store.create_job(job_id, job_type=export_jobs.EXPORT_JOB_TYPE,
                          status="pending", user_id=None)
    artifact = b"Synthetic retained export"
    path = export_jobs.output_path_for(job_id, "pdf")
    assert path is not None
    path.write_bytes(artifact)
    jobs_store.update_job(job_id, status="done",
                          result={"format": "pdf", "size_bytes": len(artifact)})

    # Obtain the application's own link under the supported legacy policy.
    status = client.get(route)
    assert status.status_code == 200
    legacy_url = status.get_json()["download_url"]
    assert legacy_url
    for url in (f"{route}/download", legacy_url):
        download = client.get(url)
        assert download.status_code == 200
        assert download.data == artifact

    state.update(auth_required=True, user="fixture-signed-in")
    assert client.get(route).status_code == 404
    assert client.get(f"{route}/download").status_code == 401

    # The previously issued link cannot confer ownership under the new policy.
    state["user"] = None
    assert client.get(legacy_url).status_code == 401


def test_ownerless_pending_export_cannot_be_cancelled_under_auth(client, monkeypatch):
    import app.main as api
    from app.domains.jobs import export_jobs, jobs_store

    job_id = "fixture-m1-ownerless-pending"
    monkeypatch.setattr(api, "_auth_protect_enabled", lambda: True)
    monkeypatch.setattr(api, "_current_user_id", lambda: "fixture-signed-in")
    jobs_store.create_job(job_id, job_type=export_jobs.EXPORT_JOB_TYPE,
                          status="pending", user_id=None)

    assert client.post(f"/mindmaps/exports/{job_id}/cancel").status_code == 404
    job = jobs_store.get_job(job_id)
    assert job is not None
    assert job["status"] == "pending"
