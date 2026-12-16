"""M1-PD-015: the step 4a upload-executor verdict passes only complete, well-formed reads.

Invented client records, no Docker and no app: each must fail the pure checks in
`scripts/m1_upload_executor_rehearsal.py`.
"""
from __future__ import annotations

import copy
import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "m1_upload_executor_rehearsal",
    Path(__file__).resolve().parents[1] / "scripts" / "m1_upload_executor_rehearsal.py")
rehearsal = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rehearsal)

SID = "00000000-0000-0000-0000-000000000001"
LIST = "/api/documents (list)"


def good() -> dict:
    return {
        "register": [201, 201], "tokens_distinct": True, "anon_upload": 401, "owner_upload": 201,
        "source_id": SID, "owner_status_http": 200, "source_final": {"status": "ready"},
        "owner_job_http": 200, "job_final": {"status": "done"},
        "owner_document": {"status": 200},
        "owner_list": {"status": 200, "well_formed": True, "has_doc": True},
        "refusals": {
            "/sources/<sid>/status": {"other": 404, "anonymous": 401},
            "/api/jobs/<sid>": {"other": 404, "anonymous": 401},
            "/api/documents/<sid>": {"other": 404, "anonymous": 401},
            LIST: {"other_status": 200, "other_well_formed": True, "other_sees_doc": False,
                   "anonymous": 401},
        },
    }


def test_good_record_passes():
    assert all(rehearsal.upload_checks(good()).values())


def _mut(path, value):
    r = copy.deepcopy(good())
    node = r
    for k in path[:-1]:
        node = node[k]
    node[path[-1]] = value
    return r


@pytest.mark.parametrize("path,value", [
    # PD-015: an error or malformed other-user list must never count as isolation.
    (("refusals", LIST, "other_status"), 500),
    (("refusals", LIST, "other_status"), 401),
    (("refusals", LIST, "other_well_formed"), False),
    (("refusals", LIST, "other_sees_doc"), None),
    (("refusals", LIST, "other_sees_doc"), True),
    # Owner reads must be 200, not just carry a terminal body.
    (("owner_status_http",), 500),
    (("owner_job_http",), 404),
    (("owner_document", "status"), 404),
    (("owner_list", "status"), 500),
    (("owner_list", "well_formed"), False),
    (("owner_list", "has_doc"), False),
    # Two distinct registered auth contexts.
    (("tokens_distinct",), False),
    (("register",), [201, 409]),
    # Per-route refusals and terminal states.
    (("refusals", "/api/jobs/<sid>", "other"), 200),
    (("refusals", "/api/jobs/<sid>", "anonymous"), 200),
    (("anon_upload",), 201),
    (("source_final",), {"status": "processing"}),
    (("job_final",), {"status": "queued"}),
])
def test_any_bad_observation_fails(path, value):
    assert not all(rehearsal.upload_checks(_mut(path, value)).values())


def test_empty_refusals_fail():
    r = good()
    r["refusals"] = {}
    assert not all(rehearsal.upload_checks(r).values())


FAIL_CLOSED = "queue enqueue_failed_fail_closed queue=ingest job_id=x err=redis down"


def test_unreachable_control_needs_all_three_observations():
    ok = {"owner_upload": 503, "source_id": None}
    assert all(rehearsal.control_checks(ok, [FAIL_CLOSED]).values())
    assert not all(rehearsal.control_checks({**ok, "owner_upload": 500}, [FAIL_CLOSED]).values())
    assert not all(rehearsal.control_checks(ok, []).values())
    assert not all(rehearsal.control_checks(ok, [FAIL_CLOSED, FAIL_CLOSED]).values())
    assert not all(rehearsal.control_checks(
        ok, [FAIL_CLOSED, "queue enqueue_thread queue=ingest mode=disabled job_id=x"]).values())
    assert not all(rehearsal.control_checks(
        ok, ["queue enqueue_failed_fallback_thread queue=ingest job_id=x err=e"]).values())


def test_stalled_control_needs_waiting_job():
    res = {"owner_upload": 201, "source_final": {"status": "processing"}, "job_final": {"status": "queued"}}
    lines = [f"queue enqueue_rq queue=ingest job_id={SID}"]
    assert all(rehearsal.stalled_checks(res, lines, "1", SID).values())
    assert not all(rehearsal.stalled_checks(res, lines, "0", SID).values())
    assert not all(rehearsal.stalled_checks({**res, "job_final": {"status": "done"}}, lines, "1", SID).values())
    assert not all(rehearsal.stalled_checks(res, [], "1", SID).values())
    assert not all(rehearsal.stalled_checks(
        res, lines + ["queue enqueue_thread queue=ingest mode=disabled job_id=y"], "1", SID).values())
