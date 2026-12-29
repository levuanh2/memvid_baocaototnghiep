"""M1 RG-11 acceptance: protected stored results stay protected, whatever the new-answer gate.

Asked by Dot Business on PR #330 (comment 7715269676) for the composed candidate of #337
(stored-publication read guard) and #334 (export ownership). Isolated: the real SQLite job
store in a pytest tmp dir, the app's Flask test client, synthetic users, no model, no network.

A stored query result that carries publication metadata (``_publication``) was written as a
protected answer. Its read must still go through the checked-publication path when
``RAG_EVIDENCE_GATE`` is off, after the job store's supported normal writes, and after the
supported data-directory capture and restore (``scripts/backup.sh`` / ``restore.sh``).

On ``integ/modular-rag`` today (gate off) such a record is served raw: the checks marked RG11
are strict xfails and turn into failures once #337 (or an equivalent) lands, so the marks
have to be removed then. The legitimate-read and denial controls are plain tests that must
pass before and after.

Timeline (``/jobs/<id>/timeline``) is a separate log-event projection and is checked here
only for owner scoping and for carrying observability metadata alone.
"""
from __future__ import annotations

import importlib
import json
from pathlib import Path

import pytest

from tests import _m1_release as m1

OWNER = "m1-rg11-owner"
OTHER = "m1-rg11-other"
MARK_W = "m1-rg11-marker-W-must-stay-withheld"
MARK_L = "m1-rg11-marker-L-legitimate"
RG11 = ("RG-11 (open on integ/modular-rag): a stored result carrying publication metadata is "
        "served raw while RAG_EVIDENCE_GATE is off; closed by #337 or an equivalent")


def _jobs_store(path: Path, monkeypatch):
    monkeypatch.setenv("JOBS_DB_PATH", str(path))
    from app.domains.jobs import jobs_store
    return importlib.reload(jobs_store)


@pytest.fixture()
def app_env(client, monkeypatch, tmp_path):
    import app.main as main
    monkeypatch.setenv("USE_SQLITE_JOBS", "1")        # production default path
    monkeypatch.setenv("RAG_EVIDENCE_GATE", "0")      # the new-answer gate, off
    monkeypatch.setenv("LOG_DB_PATH", str(tmp_path / "logs.sqlite"))
    monkeypatch.setattr(main, "_auth_protect_enabled", lambda: True)
    who = {"uid": OWNER}
    monkeypatch.setattr(main, "_current_user_id", lambda: who["uid"])
    js = _jobs_store(tmp_path / "jobs.sqlite", monkeypatch)
    return main, js, who


def protected_result(main) -> dict:
    """A record in the candidate's publication format whose proof no longer holds."""
    return {
        "payload": {"answer": MARK_W, "evidence_status": "VERIFIED_PROVENANCE",
                    "answer_render_mode": "checked_plaintext_v2"},
        "status": 200,
        "_publication": {"contract": main._PUBLICATION_CONTRACT,
                         "proof": {"cache_scope": "m1-unknown-scope", "version": "m1-stale"}},
    }


def seed(js, main, job_id: str) -> None:
    js.create_job(job_id, "query", status="done", user_id=OWNER)
    js.update_job(job_id, result=protected_result(main))


def read(client, who, uid, path):
    who["uid"] = uid
    r = client.get(path)
    return r.status_code, r.get_data(as_text=True), r.get_json(silent=True)


SCOPE_ERROR = "Không thể xác minh phạm vi tài liệu cho câu hỏi này."
# The documented withheld outcome for a stored proof whose scope no longer verifies: the
# fixed INVALID_SCOPE block of `_query_delivery_result`, compared by value. HTTP 200 alone,
# or a missing or empty result, does not pass.
WITHHELD = {"payload": {"error": SCOPE_ERROR, "evidence_status": "INVALID_SCOPE"}, "status": 403}


def assert_withheld(status, body, data):
    assert status == 200
    assert data == {"status": "done", "result": WITHHELD, "error": None, "usage": None}
    assert MARK_W not in body and "_publication" not in body


# --- RG-11: protected records stay protected -------------------------------------------------

@pytest.mark.xfail(strict=True, reason=RG11)
def test_protected_record_is_withheld_with_the_gate_off(client, app_env):
    main, js, who = app_env
    seed(js, main, "m1-rg11-plain")
    assert_withheld(*read(client, who, OWNER, "/query-status/m1-rg11-plain"))


@pytest.mark.xfail(strict=True, reason=RG11)
def test_protected_record_survives_normal_job_store_writes(client, app_env):
    main, js, who = app_env
    seed(js, main, "m1-rg11-writes")
    # Supported writes that touch a finished query job without replacing its result.
    js.update_job("m1-rg11-writes", progress=100)
    js.update_job("m1-rg11-writes", current_node="m1-node")
    js.update_job("m1-rg11-writes", status="done")
    js.cleanup_terminal_jobs(retention_days=3650)
    main._run_jobs_maintenance(force=True)
    stored = js.get_job("m1-rg11-writes")
    assert stored["result"]["_publication"] == protected_result(main)["_publication"]
    assert_withheld(*read(client, who, OWNER, "/query-status/m1-rg11-writes"))


@pytest.mark.xfail(strict=True, reason=RG11)
def test_protected_record_survives_capture_and_restore(client, app_env, tmp_path, monkeypatch):
    main, _js, who = app_env
    host = m1.make_data_host(tmp_path)
    jobs_db = host.data / "memory" / "jobs.sqlite"
    (host.data / "memory" / "checkpoints.sqlite").touch()  # required bind-mount file
    js = _jobs_store(jobs_db, monkeypatch)
    seed(js, main, "m1-rg11-restore")
    res = host.run("backup.sh")
    assert res.returncode == 0, res.stderr
    js.create_job("m1-rg11-after-capture", "query", status="done", user_id=OWNER)
    res = host.run("restore.sh", str(host.latest_archive()), "--yes")
    assert res.returncode == 0, res.stderr
    js = _jobs_store(jobs_db, monkeypatch)
    assert js.get_job("m1-rg11-after-capture") is None          # the cutoff is the capture
    stored = js.get_job("m1-rg11-restore")
    assert stored["result"]["_publication"] == protected_result(main)["_publication"]
    assert m1.sqlite_integrity(jobs_db) == "ok"
    assert_withheld(*read(client, who, OWNER, "/query-status/m1-rg11-restore"))


# --- Controls that must pass before and after -------------------------------------------------

def test_stored_metadata_is_kept_by_normal_writes(client, app_env):
    main, js, _who = app_env
    seed(js, main, "m1-rg11-store")
    js.update_job("m1-rg11-store", progress=100, current_node="m1-node")
    assert js.get_job("m1-rg11-store")["result"]["_publication"]["contract"] == main._PUBLICATION_CONTRACT


def test_legacy_record_without_metadata_is_served_with_the_gate_off(client, app_env):
    main, js, who = app_env
    js.create_job("m1-rg11-legacy", "query", status="done", user_id=OWNER)
    js.update_job("m1-rg11-legacy", result={"payload": {"answer": MARK_L}, "status": 200})
    status, _body, data = read(client, who, OWNER, "/query-status/m1-rg11-legacy")
    assert status == 200
    assert data["result"] == {"payload": {"answer": MARK_L}, "status": 200}


def test_protected_record_with_a_current_proof_is_served(client, app_env, monkeypatch):
    """Legitimate read: proof scope and data version stubbed as current (not a live proof)."""
    main, js, who = app_env
    monkeypatch.setattr(main, "_live_scope_ok", lambda proof, uid: uid == OWNER)
    monkeypatch.setattr(main, "_gate_live_data_version", lambda scope: "m1-current")
    row = {"payload": {"answer": MARK_L, "evidence_status": "VERIFIED_PROVENANCE",
                       "answer_render_mode": "checked_plaintext_v2"}, "status": 200,
           "_publication": {"contract": main._PUBLICATION_CONTRACT,
                            "proof": {"cache_scope": "m1-scope", "version": "m1-current"}}}
    js.create_job("m1-rg11-current", "query", status="done", user_id=OWNER)
    js.update_job("m1-rg11-current", result=row)
    status, body, data = read(client, who, OWNER, "/query-status/m1-rg11-current")
    assert status == 200 and "_publication" not in body
    assert data["result"] == {k: v for k, v in row.items() if k != "_publication"}


@pytest.mark.parametrize("uid, expected", [(OTHER, 404), (None, 401)])
def test_other_user_and_no_identity_are_refused(client, app_env, uid, expected):
    main, js, who = app_env
    seed(js, main, "m1-rg11-deny")
    for path in ("/query-status/m1-rg11-deny", "/jobs/m1-rg11-deny/timeline"):
        status, body, _ = read(client, who, uid, path)
        assert status == expected, path
        assert MARK_W not in body and "_publication" not in body


# --- Timeline: owner-scoped observability projection -----------------------------------------

def test_timeline_carries_observability_metadata_only(client, app_env):
    main, js, who = app_env
    from app import log_privacy
    from app.graphs.logger import log_node_event
    seed(js, main, "m1-rg11-timeline")
    log_node_event("m1-rg11-timeline", "retrieve", "ok", 12.5,
                   {"hit": True, "answer": MARK_W, "question": MARK_W, "_publication": {"x": 1},
                    "error_class": "ValueError"})
    log_node_event("m1-rg11-timeline", "generate", "ok", 3.0, {"payload": {"answer": MARK_W}})
    status, body, data = read(client, who, OWNER, "/jobs/m1-rg11-timeline/timeline")
    assert status == 200
    assert MARK_W not in body and "_publication" not in body
    assert set(data) == {"job_id", "job_type", "status", "progress", "events", "totals"}
    allowed = set(log_privacy._FLAGS) | set(log_privacy._NUMERIC) | set(log_privacy._CODES) | {"error_class"}
    assert len(data["events"]) == 2
    for ev in data["events"]:
        assert set(ev) == {"node", "status", "duration_ms", "ts", "metadata"}
        assert set(ev["metadata"]) <= allowed, ev["metadata"]
    raw = json.dumps(data)
    assert "question" not in raw and "payload" not in raw


def test_withheld_check_rejects_a_missing_or_different_result():
    """M1-PD-004: HTTP 200 with no marker is not enough; only the fixed block passes."""
    for data in (None, {}, {"status": "done", "result": None, "error": None, "usage": None},
                 {"status": "done", "result": {"payload": {}, "status": 200}, "error": None, "usage": None},
                 {"status": "done", "result": {**WITHHELD, "status": 200}, "error": None, "usage": None}):
        with pytest.raises(AssertionError):
            assert_withheld(200, json.dumps(data), data)
    assert_withheld(200, json.dumps(WITHHELD),
                    {"status": "done", "result": WITHHELD, "error": None, "usage": None})
