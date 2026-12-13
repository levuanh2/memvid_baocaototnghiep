"""SI-PD-001: a scope rejection made by the graph stays INVALID_SCOPE / 403 under the gate.

CheckSources (and the retrieval-evidence scope check from #319) end the graph with the
fixed INVALID_SCOPE payload, status 403 and an emptied state. Before the fix, Finalize and
the route re-derived a verdict from that emptied state, read "no evidence" and published
INSUFFICIENT_EVIDENCE / 200. An ordinary empty retrieval must stay a separate 200 outcome.
"""
from __future__ import annotations

import copy
import json

import pytest

from app.graphs import evidence_gate as eg
from tests import _qg_build as qb

Q = "nội dung chính là gì?"
SECRET_TEXT = "nội dung mật của tài liệu 42"


@pytest.fixture(autouse=True)
def _known_data_version(monkeypatch):
    from app.domains.cache import llm_cache
    monkeypatch.setattr(llm_cache, "data_version", lambda scope="public": "idx#e1")


@pytest.fixture
def history(monkeypatch):
    import app.main as be
    from app.domains.jobs import sessions_store
    rec = []
    monkeypatch.setattr(sessions_store, "append_messages",
                        lambda sid, msgs, **k: rec.append(copy.deepcopy(msgs)))
    monkeypatch.setattr(be, "_save_conversation_turns", lambda *a, **k: rec.append(a))
    return rec


def _rejected_state(**over):
    # A non-public cache scope without an AuthorizedScope: CheckSources fails closed.
    st = qb.user_state(Q, "A", "doc_a")
    st.pop("authorized_scope", None)
    st.update(over)
    return st


def _run(monkeypatch, state, flag, chunks=None, answer="Kết luận chính (Nguồn: doc_a, đoạn 5)."):
    qb.base_env(monkeypatch, RAG_EVIDENCE_GATE=flag)
    calls = []

    def summarize(*a, **k):
        calls.append(1)
        return answer

    g, cache = qb.build(retriever_chunks=chunks if chunks is not None
                        else [qb.StubChunk(SECRET_TEXT, "doc_a", 5)], summarize=summarize)
    out = qb.run(g, state, thread_id=f"tsr-{flag}-{id(state)}")
    return out, cache, calls


def _finalize(be, monkeypatch, out, jid="tsr"):
    monkeypatch.setattr(be, "_jobs_update_job", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(be, "owned_stems", lambda uid: {"doc_a"} if uid else set())
    be.query_jobs[jid] = {"status": "running", "result": None, "error": None}
    try:
        be._finalize_query_job(jid, "sess", Q, out, user_id="A")
        stored = copy.deepcopy(be.query_jobs[jid]["result"])
        return stored, be._query_delivery_result(be.query_jobs[jid]["result"], "A")
    finally:
        be.query_jobs.pop(jid, None)


def test_rejected_state_is_invalid_scope_for_the_gate():
    st = {"runtime_path": "invalid_scope", "retrieved_chunks": [], "retrieved_chunk_ids": [],
          "payload": {"error": "x", "answer": None, "scope_status": "INVALID_SCOPE"}}
    assert eg.evaluate_query_state(st, st["payload"], auth_enabled=True).status == eg.INVALID_SCOPE
    assert eg.terminal_scope_rejection(st)
    assert not eg.terminal_scope_rejection({"runtime_path": "full_retrieval", "payload": {}})


@pytest.mark.parametrize("flag", ["1", "0"])
def test_check_sources_rejection_stays_403_through_finalize_and_delivery(monkeypatch, history, flag):
    import app.main as be
    out, cache, calls = _run(monkeypatch, _rejected_state(), flag)
    assert int(out.get("status_code")) == 403
    assert out["payload"].get("scope_status") == "INVALID_SCOPE"
    if flag == "1":
        assert out["evidence_gate"]["status"] == eg.INVALID_SCOPE
    assert calls == [] and cache == {}
    stored, delivered = _finalize(be, monkeypatch, out)
    for result in (stored, delivered):
        public = {k: v for k, v in result.items() if k != "_publication"}
        dumped = json.dumps(public, ensure_ascii=False)
        assert public["status"] == 403, public
        assert public["payload"].get("answer") in (None, "")
        assert "chunks" not in public["payload"] and "answer_citations" not in public["payload"]
        assert SECRET_TEXT not in dumped and "doc_a" not in dumped
        if flag == "1":
            assert public["payload"]["evidence_status"] == eg.INVALID_SCOPE
    assert history == []


def test_evidence_scope_rejection_stays_403_under_the_gate(monkeypatch, history):
    """#319's retrieval-evidence check: a chunk outside the scope ends the graph with 403."""
    import app.main as be
    out, cache, calls = _run(monkeypatch, qb.user_state(Q, "A", "doc_a"), "1",
                             chunks=[qb.StubChunk(SECRET_TEXT, "doc_b", 5)])
    assert int(out.get("status_code")) == 403
    assert out["evidence_gate"]["status"] == eg.INVALID_SCOPE
    assert calls == [] and cache == {}
    _, delivered = _finalize(be, monkeypatch, out)
    assert delivered["status"] == 403
    assert delivered["payload"]["evidence_status"] == eg.INVALID_SCOPE
    assert SECRET_TEXT not in json.dumps(delivered, ensure_ascii=False)
    assert history == []


def test_ordinary_empty_retrieval_stays_a_separate_200(monkeypatch, history):
    import app.main as be
    out, cache, calls = _run(monkeypatch, qb.user_state(Q, "A", "doc_a"), "1", chunks=[])
    assert int(out.get("status_code") or 200) == 200
    assert out.get("runtime_path") != "invalid_scope"
    _, delivered = _finalize(be, monkeypatch, out)
    assert delivered["status"] == 200
    assert delivered["payload"].get("evidence_status") in (eg.INSUFFICIENT_EVIDENCE, eg.UNVERIFIED)
    assert "answer_citations" not in delivered["payload"] or not delivered["payload"]["answer_citations"]
    assert cache == {} and history == []


# ---- route contract: /query -> /query-status and /query-stream ------------------------------
# Auth on, so the route builds an AuthorizedScope for user A. (With auth off and a public
# scope nothing is enforced; that limit is recorded in the Round 3 ledger.)

REGISTRY = {"a": {"source_stem": "doc_a", "user_id": "A"},
            "b": {"source_stem": "doc_b", "user_id": "B"}}


def _wait(client, jid):
    import time
    for _ in range(300):
        data = client.get(f"/query-status/{jid}").get_json()
        if data.get("status") in ("done", "error"):
            return data
        time.sleep(0.03)
    raise AssertionError(f"query job did not finish: {data}")


@pytest.mark.parametrize("flag", ["1", "0"])
def test_route_keeps_the_scope_rejection_on_status_and_stream(client, monkeypatch, history, flag):
    import app.main as be
    from app.domains.jobs import jobs_store
    qb.base_env(monkeypatch, RAG_EVIDENCE_GATE=flag)
    monkeypatch.setattr(be, "_load_source_registry", lambda: REGISTRY)
    monkeypatch.setattr(be, "_auth_protect_enabled", lambda: True)
    monkeypatch.setattr(be, "_current_user_id", lambda: "A")
    monkeypatch.setattr(be, "owned_stems", lambda uid: {"doc_a"} if uid == "A" else set())
    calls = []
    # A retriever that ignores the scope returns user B's chunk.
    g, cache = qb.build(retriever_chunks=[qb.StubChunk(SECRET_TEXT, "doc_b", 5)],
                        summarize=lambda *a, **k: calls.append(1) or "x (Nguồn: doc_b, đoạn 5).")
    monkeypatch.setattr(be, "QUERY_GRAPH", g)
    monkeypatch.setattr(be, "_reserve_usage_context", lambda *a, **k: None)
    r = client.post("/query", json={"q": Q, "sources": ["doc_a"], "use_memory_tree": False})
    assert r.status_code == 202, r.get_json()
    jid = r.get_json()["job_id"]
    data = _wait(client, jid)
    results = [data["result"]]
    with be.query_jobs_lock:
        job = dict(be.query_jobs[jid])
    monkeypatch.setenv("USE_SQLITE_JOBS", "1")
    monkeypatch.setattr(be, "_run_jobs_maintenance", lambda: None)
    # The generator never ran, so the real token buffer is empty. Under the flag the
    # legacy buffer is never sent at all, so a planted one must not leak either.
    row = {"job_type": "query", "status": job["status"], "result": job["result"],
           "user_id": "A", "token_buffer": SECRET_TEXT if flag == "1" else "", "progress": 100}
    monkeypatch.setattr(jobs_store, "get_job", lambda _: copy.deepcopy(row))
    body = client.get(f"/query-stream/{jid}").get_data(as_text=True)
    events = [json.loads(line[len("data: "):]) for line in body.splitlines()
              if line.startswith("data: ")]
    assert not [e for e in events if e.get("type") == "token"]
    results += [e["result"] for e in events if e.get("type") == "status"]
    assert len(results) == 2, body
    # The shared job API reads the same stored row.
    rj = client.get(f"/api/jobs/{jid}")
    assert rj.status_code == 200, rj.get_json()
    results.append(rj.get_json()["result"])
    for result in results:
        dumped = json.dumps(result, ensure_ascii=False)
        assert result["status"] == 403, result
        assert eg.INVALID_SCOPE in (result["payload"].get("scope_status"),
                                    result["payload"].get("evidence_status"))
        assert result["payload"].get("answer") in (None, "")
        assert "answer_citations" not in result["payload"]
        assert SECRET_TEXT not in dumped and "doc_b" not in dumped
        if flag == "1":
            assert result["payload"]["evidence_status"] == eg.INVALID_SCOPE
    assert calls == [] and cache == {} and history == []
