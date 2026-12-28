"""M1: authorized owners retain access to an already-created export."""
from __future__ import annotations


def test_m1_owner_can_read_and_download_retained_export(client, monkeypatch, tmp_path):
    import app.main as api
    from app.domains.jobs import export_jobs, jobs_store

    owner, job_id = "fixture-owner", "fixture-export"
    monkeypatch.setattr(api, "_auth_protect_enabled", lambda: True)
    monkeypatch.setattr(api, "_current_user_id", lambda: owner)
    monkeypatch.setattr(export_jobs, "export_output_dir", lambda: tmp_path)

    jobs_store.create_job(job_id, job_type=export_jobs.EXPORT_JOB_TYPE, status="pending", user_id=owner)
    payload = b"Invented export fixture"
    path = export_jobs.output_path_for(job_id, "pdf")
    assert path is not None
    path.write_bytes(payload)
    jobs_store.update_job(job_id, status="done", result={"format": "pdf", "size_bytes": len(payload)})

    status = client.get(f"/mindmaps/exports/{job_id}")
    assert status.status_code == 200
    download_url = status.get_json()["download_url"]
    assert download_url
    bearer = client.get(f"/mindmaps/exports/{job_id}/download")
    assert bearer.status_code == 200
    assert bearer.data == payload

    monkeypatch.setattr(api, "_current_user_id", lambda: None)
    signed = client.get(download_url)
    assert signed.status_code == 200
    assert signed.data == payload
