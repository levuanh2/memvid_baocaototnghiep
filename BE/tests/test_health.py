def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    data = r.get_json()
    assert isinstance(data, dict)
    assert data.get("status") == "ok"


def test_health_reports_build_revision(client, monkeypatch):
    sha = "2479a32a1c020c31be83fd2eacbaee7836b19fde"
    monkeypatch.delenv("RENDER_GIT_COMMIT", raising=False)
    monkeypatch.setenv("APP_BUILD_SHA", sha.upper())
    assert client.get("/health").get_json()["revision"] == sha

    monkeypatch.delenv("APP_BUILD_SHA")
    monkeypatch.setenv("RENDER_GIT_COMMIT", sha)
    assert client.get("/health").get_json()["revision"] == sha


def test_health_revision_never_echoes_non_sha_values(client, monkeypatch):
    monkeypatch.delenv("RENDER_GIT_COMMIT", raising=False)
    for bad in ("", "unknown", "/opt/memvid/app", "abc", "postgresql://user:pw@host/db", "g" * 40):
        monkeypatch.setenv("APP_BUILD_SHA", bad)
        assert client.get("/health").get_json()["revision"] == "unknown"


def test_stats(client):
    r = client.get("/stats")
    assert r.status_code == 200
    data = r.get_json()
    assert isinstance(data, dict)



def test_responses_are_never_cacheable_by_default(client):
    # Private data must never be stored by Cloudflare, a proxy or the browser (cache audit 2026-12).
    for path in ("/health", "/stats", "/api/me/preferences"):
        r = client.get(path)
        assert r.headers.get("Cache-Control") == "no-store", (path, r.status_code, r.headers.get("Cache-Control"))


def test_handler_no_cache_is_replaced_by_no_store(client):
    # The SSE stream and send_file (export downloads) set "no-cache", which still allows storing
    # the body. The hook must overwrite it, not keep it (Codex review of #272).
    import io
    from flask import Response, send_file
    from app.main import _private_by_default, app

    with app.test_request_context("/"):
        sse = Response("data: x\n\n", mimetype="text/event-stream", headers={"Cache-Control": "no-cache"})
        assert _private_by_default(sse).headers["Cache-Control"] == "no-store"
        export = send_file(io.BytesIO(b"x"), mimetype="text/plain", as_attachment=True, download_name="x.txt")
        assert "no-store" not in export.headers.get("Cache-Control", "")
        assert _private_by_default(export).headers["Cache-Control"] == "no-store"
