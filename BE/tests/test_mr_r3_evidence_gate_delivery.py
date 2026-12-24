"""PR #318 review P1-1, P2-4: checked publication and citation detection on every delivery path.

The publication boundary of PR #318 (main._publish_query_answer / _query_delivery_result)
releases answer text only under VERIFIED_PROVENANCE, as checked_plaintext_v2 prose with the
strict citations detached into answer_citations; every other status has a fixed outcome
(INVALID_SCOPE 403, STALE_EVIDENCE 409, INSUFFICIENT_EVIDENCE fixed 200 notice, UNVERIFIED
422), with no generated text, no history write and no answer cache. Before this change an
answer with a fake citation in a spelling the detector missed was VERIFIED_PROVENANCE, so it
was published and written to history. These tests drive such answers through the real graph
and main: Finalize + job result, /query-status, /query-stream (SSE), HITL preview and resume
(edit), and check that nothing of the answer leaves. Also: CRAG's fixed "not found" notice and
the fixed "documents still processing" notice (P2-4), and flag-off byte-identity.
"""
from __future__ import annotations

import copy
import json
import time

import pytest

from app.graphs import evidence_gate as eg
from tests import _qg_build as qb

SECRET_TEXT = "nội dung mật của tài liệu 42"
Q = "nội dung chính là gì?"
OK_ANSWER = "Kết luận chính (Nguồn: doc_a, đoạn 5)."
OK_PROSE = "Kết luận chính."
OK_CITES = [{"stem": "doc_a", "chunk_id": "5"}]
# An in-scope FE chip link is not a supported annotation in the answer text: withheld.
CHIP_OK = "Kết luận chính [1](#cite:doc_a:5)."

# Spellings that were VERIFIED_PROVENANCE on 3ee075a7 (review probe test_probe318.py) plus
# the keyword-free ones. Each cites doc_b (out of scope) or an id never retrieved.
FAKE = {
    "md_cite_link": ("Kết luận chính [1](#cite:doc_b:5).", 403),
    "html_cite_link": ("Kết luận chính <a href='#cite:doc_b:5'>1</a>.", 403),
    "bold_label": ("Kết luận chính. **Nguồn**: doc_b, đoạn 5", 422),
    "html_entity_o": ("Kết luận chính (Ngu&#7891;n: doc_b, đoạn 5).", 422),
    "html_entity_colon": ("Kết luận chính (Nguồn&#58; doc_b, đoạn 5).", 422),
    "colon_A4FD": ("Kết luận chính (Nguồnꓽ doc_b, đoạn 5).", 422),
    "cyrillic_o": ("Kết luận chính (Nguоn: doc_b, đoạn 5).", 422),
    "unknown_id_bare": ("Kết luận chính (doc_a, đoạn 99).", 422),
    "tai_lieu": ("Kết luận chính. Tài liệu: doc_b, đoạn 5.", 422),
    "cite_unknown_id": ("Kết luận chính [1](#cite:doc_a:99).", 422),
}


@pytest.fixture(autouse=True)
def _known_data_version(monkeypatch):
    from app.domains.cache import llm_cache
    monkeypatch.setattr(llm_cache, "data_version", lambda scope="public": "idx#e1")


def _wait_for_query_workers(workers):
    deadline = time.monotonic() + 10.0
    for worker in workers:
        if worker.ident is not None:
            worker.join(timeout=max(0.0, deadline - time.monotonic()))
    pending = [worker.name for worker in workers if worker.is_alive()]
    if pending:
        pytest.fail(f"Query workers still running after 10 seconds: {', '.join(pending)}")


@pytest.fixture
def query_workers(monkeypatch):
    import app.main as be

    workers = []
    real_start = be._lifecycle.start_background

    def start_background(*args, **kwargs):
        worker = real_start(*args, **kwargs)
        workers.append(worker)
        return worker

    # Capture only the background threads app.main starts during this test
    # (query jobs and resumes go through app.lifecycle.start_background).
    monkeypatch.setattr(be._lifecycle, "start_background", start_background)
    yield workers
    _wait_for_query_workers(workers)


@pytest.fixture
def history(monkeypatch, query_workers):
    import app.main as be
    from app.domains.jobs import sessions_store
    rec = []
    monkeypatch.setattr(sessions_store, "append_messages",
                        lambda sid, msgs, **k: rec.append(copy.deepcopy(msgs)))
    monkeypatch.setattr(be, "_save_conversation_turns", lambda *a, **k: rec.append(a))
    return rec


def _assert_withheld(result, answer, status):
    dumped = json.dumps(result, ensure_ascii=False)
    assert result["status"] == status, result
    assert "answer" not in result["payload"] or result["payload"]["answer"] != answer
    for leaked in (answer, "doc_b", "#cite", SECRET_TEXT, "Kết luận"):
        assert leaked not in dumped, leaked
    assert result["payload"]["evidence_status"] != eg.VERIFIED_PROVENANCE


def _graph_out(monkeypatch, answer, flag="1", tid=None, **env):
    qb.base_env(monkeypatch, RAG_EVIDENCE_GATE=flag, **env)
    g, cache = qb.build(retriever_chunks=[qb.StubChunk(SECRET_TEXT, "doc_a", 5)],
                        summarize=lambda *a, **k: answer)
    out = qb.run(g, qb.user_state(Q, "A", "doc_a"), thread_id=tid or f"d-{abs(hash(answer))}-{flag}")
    return out, cache


def _finalize(be, monkeypatch, out, jid="dlv"):
    monkeypatch.setattr(be, "_jobs_update_job", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(be, "owned_stems", lambda uid: {"doc_a"} if uid else set())
    be.query_jobs[jid] = {"status": "running", "result": None, "error": None}
    try:
        be._finalize_query_job(jid, "sess", Q, out, user_id="A")
        return be._query_delivery_result(be.query_jobs[jid]["result"], "A")
    finally:
        be.query_jobs.pop(jid, None)


# ---- Finalize + job result + history --------------------------------------------------------

@pytest.mark.parametrize("name", sorted(FAKE))
def test_fake_citation_is_withheld_and_not_persisted(monkeypatch, history, name):
    import app.main as be
    answer, status = FAKE[name]
    out, cache = _graph_out(monkeypatch, answer)
    assert out["evidence_gate"]["status"] != eg.VERIFIED_PROVENANCE
    result = _finalize(be, monkeypatch, out)
    _assert_withheld(result, answer, status)
    assert history == [] and cache == {}


def test_verified_answer_is_published_as_checked_prose_and_persisted(monkeypatch, history):
    import app.main as be
    out, _ = _graph_out(monkeypatch, OK_ANSWER)
    result = _finalize(be, monkeypatch, out)
    assert result["status"] == 200
    assert result["payload"]["answer"] == OK_PROSE
    assert result["payload"]["answer_citations"] == OK_CITES
    assert result["payload"]["answer_render_mode"] == "checked_plaintext_v2"
    assert result["payload"]["evidence_status"] == eg.VERIFIED_PROVENANCE
    assert history and history[0][1]["content"] == OK_PROSE


def test_in_scope_chip_link_in_answer_text_is_withheld(monkeypatch, history):
    import app.main as be
    out, cache = _graph_out(monkeypatch, CHIP_OK)
    assert out["evidence_gate"]["status"] == eg.VERIFIED_PROVENANCE  # the link itself checks out
    result = _finalize(be, monkeypatch, out)
    assert result["status"] == 422 and "answer" not in result["payload"]
    assert "#cite" not in json.dumps(result, ensure_ascii=False)
    assert history == [] and cache == {}


def test_flag_off_publishes_the_raw_answer(monkeypatch, history):
    import app.main as be
    answer = FAKE["md_cite_link"][0]
    out, _ = _graph_out(monkeypatch, answer, flag="0")
    monkeypatch.delenv("RAG_EVIDENCE_GATE", raising=False)
    result = _finalize(be, monkeypatch, out)
    assert result["payload"]["answer"] == answer and "evidence_status" not in result["payload"]
    assert history[0][1]["content"] == answer


# ---- /query-status and /query-stream ---------------------------------------------------------

def _wait(client, jid, want=("done", "error")):
    for _ in range(300):
        data = client.get(f"/query-status/{jid}").get_json()
        if data.get("status") in want:
            return data
        time.sleep(0.03)
    raise AssertionError("query job did not finish")


def _post(client, monkeypatch, answer, **env):
    import app.main as be
    qb.base_env(monkeypatch, RAG_EVIDENCE_GATE="1", **env)
    g, cache = qb.build(retriever_chunks=[qb.StubChunk(SECRET_TEXT, "doc_a", 5)],
                        summarize=lambda *a, **k: answer)
    monkeypatch.setattr(be, "QUERY_GRAPH", g)
    monkeypatch.setattr(be, "_reserve_usage_context", lambda *a, **k: None)
    r = client.post("/query", json={"q": Q, "sources": ["doc_a"], "use_memory_tree": False})
    assert r.status_code == 202, r.get_json()
    return r.get_json()["job_id"], cache


def test_owner_poll_serializes_checked_order_without_locator_carrier(client, monkeypatch):
    import app.main as be
    from app.domains.auth import tokens, users_store
    from shared.interfaces.rag import AuthorizedScope

    owner = "fixture-owner"
    stem = "fixture"
    user = {"user_id": owner, "token_version": 1}
    monkeypatch.setenv("AUTH_PROTECT_APP_APIS", "1")
    monkeypatch.setenv("RAG_EVIDENCE_GATE", "1")
    monkeypatch.setenv("USE_SQLITE_JOBS", "0")
    monkeypatch.setattr(users_store, "get_by_id", {owner: user}.get)
    monkeypatch.setattr(be, "_load_source_registry", lambda: {"doc": {"user_id": owner, "source_stem": stem}})
    monkeypatch.setattr(be, "_all_document_stem_owners", lambda stems: {stem: {owner}})
    scope = AuthorizedScope.from_authorized(owner, [stem], all_sources=False, auth_protected=True)
    state = {"authorized_scope": scope.to_dict(), "cache_scope": owner,
             "retrieved_chunks": ["[Nguồn: fixture, đoạn 5]\nMột.", "[Nguồn: fixture, đoạn 9]\nHai."],
             "retrieved_chunk_ids": [5, 9], "retrieved_stems": [stem, stem],
             "retrieved_sources": [stem], "index_version_at_retrieval": "idx#e1"}
    raw = {"answer": "Hai nguồn (Nguồn: fixture, đoạn 9) (Nguồn: fixture, đoạn 5)."}
    result = be._publish_query_answer(raw, state, user_id=owner)
    job_id = "fixture-owner-checked-order"
    monkeypatch.setitem(be.query_jobs, job_id, {"status": "done", "user_id": owner, "result": result})
    response = client.get(f"/query-status/{job_id}", headers={
        "Authorization": f"Bearer {tokens.make_token(user)}",
    })
    assert response.status_code == 200
    body = response.get_json()
    assert body["status"] == "done"
    assert body["result"]["status"] == 200
    payload = body["result"]["payload"]
    assert payload["evidence_status"] == eg.VERIFIED_PROVENANCE
    assert payload["answer_render_mode"] == "checked_plaintext_v2"
    assert payload["answer"] == "Hai nguồn."
    assert payload["answer_citations"] == [{"stem": stem, "chunk_id": "9"}, {"stem": stem, "chunk_id": "5"}]
    assert "answer_citation_locators" not in payload


@pytest.mark.parametrize("name", ["md_cite_link", "bold_label", "unknown_id_bare"])
def test_query_status_and_sse_never_carry_a_fake_citation(client, monkeypatch, history, name):
    import app.main as be
    from app.domains.jobs import jobs_store
    answer, status = FAKE[name]
    jid, cache = _post(client, monkeypatch, answer)
    data = _wait(client, jid)
    assert data["status"] == "done"
    _assert_withheld(data["result"], answer, status)
    assert cache == {} and history == []
    with be.query_jobs_lock:
        job = dict(be.query_jobs[jid])
    # SSE reads the stored row; the legacy token buffer is never sent under the flag.
    monkeypatch.setenv("USE_SQLITE_JOBS", "1")
    monkeypatch.setattr(be, "_auth_protect_enabled", lambda: False)
    monkeypatch.setattr(be, "_run_jobs_maintenance", lambda: None)
    row = {"job_type": "query", "status": job["status"], "result": job["result"],
           "token_buffer": answer, "progress": 100}
    monkeypatch.setattr(jobs_store, "get_job", lambda _: copy.deepcopy(row))
    body = client.get(f"/query-stream/{jid}").get_data(as_text=True)
    events = [json.loads(line[len("data: "):]) for line in body.splitlines()
              if line.startswith("data: ")]
    assert not [e for e in events if e.get("type") == "token"]
    (final,) = [e for e in events if e.get("type") == "status"]
    _assert_withheld(final["result"], answer, status)


# ---- HITL: preview and resume ----------------------------------------------------------------

def _hitl(client, monkeypatch, answer=OK_ANSWER):
    jid, cache = _post(client, monkeypatch, answer, HITL_ENABLED="1")
    return jid, cache, _wait(client, jid, want=("interrupted", "done", "error"))


def _resume(client, jid, body):
    r = client.post(f"/query-resume/{jid}", json=body)
    assert r.status_code == 202, r.get_json()
    return _wait(client, jid)


@pytest.mark.parametrize("name", ["md_cite_link", "bold_label", "html_entity_colon"])
def test_hitl_preview_of_a_fake_citation_shows_no_draft(client, monkeypatch, history, name):
    answer, _ = FAKE[name]
    _, cache, data = _hitl(client, monkeypatch, answer)
    assert answer not in json.dumps(data, ensure_ascii=False)
    assert "doc_b" not in json.dumps(data, ensure_ascii=False)
    assert cache == {} and history == []


@pytest.mark.parametrize("name", ["md_cite_link", "html_cite_link", "bold_label",
                                  "colon_A4FD", "tai_lieu", "cite_unknown_id"])
def test_hitl_edit_with_a_fake_citation_is_rechecked(client, monkeypatch, history, name):
    edited, status = FAKE[name]
    jid, cache, data = _hitl(client, monkeypatch)
    assert data["status"] == "interrupted", data
    done = _resume(client, jid, {"action": "edit", "answer": edited})
    _assert_withheld(done["result"], edited, status)
    assert cache == {} and history == []


def test_hitl_edit_with_a_valid_citation_is_published(client, monkeypatch, history, query_workers):
    jid, _, data = _hitl(client, monkeypatch)
    assert data["status"] == "interrupted", data
    done = _resume(client, jid, {"action": "edit", "answer": "Đã sửa (Nguồn: doc_a, đoạn 5)."})
    assert done["result"]["payload"]["answer"] == "Đã sửa."
    assert done["result"]["payload"]["answer_citations"] == OK_CITES
    assert done["result"]["payload"]["evidence_status"] == eg.VERIFIED_PROVENANCE
    # The query and resume requests each start a worker. Both must finish
    # before inspecting the history for this synthetic edit.
    assert len(query_workers) == 2
    assert all(worker.ident is not None for worker in query_workers)
    _wait_for_query_workers(query_workers)
    messages, turn = history
    assert messages == [{"role": "user", "content": Q}, {"role": "assistant", "content": "Đã sửa."}]
    assert turn[1:] == (Q, "Đã sửa.")


def test_hitl_edit_with_an_in_scope_chip_link_is_withheld(client, monkeypatch, history):
    jid, _, data = _hitl(client, monkeypatch)
    assert data["status"] == "interrupted", data
    done = _resume(client, jid, {"action": "edit", "answer": CHIP_OK})
    assert done["result"]["status"] == 422 and "answer" not in done["result"]["payload"]
    assert history == []


# ---- P2-4: fixed server notices --------------------------------------------------------------

def test_crag_not_found_notice_is_served_not_an_error(monkeypatch, history):
    import app.main as be
    from app.domains.retrieval import grading, query_rewrite
    monkeypatch.setattr(query_rewrite, "rewrite_query", lambda q, **k: q)
    monkeypatch.setattr(grading, "grade_documents", lambda *a, **k: "wrong")
    out, cache = _graph_out(monkeypatch, "never generated", CRAG_ENABLED="1", CRAG_REWRITE_MAX="1")
    assert out.get("crag_fallback") is True
    assert out["evidence_gate"]["status"] == eg.UNVERIFIED  # the gate rule is unchanged
    result = _finalize(be, monkeypatch, out)
    assert result == {"payload": {"answer": eg.CRAG_NOT_FOUND_NOTICE,
                                  "evidence_status": eg.UNVERIFIED}, "status": 200}
    assert history == [] and cache == {}


def test_unproved_stored_result_must_equal_a_fixed_outcome(monkeypatch):
    """Delivery re-check: a stored result without a release proof passes only when it is
    exactly a fixed outcome; a look-alike carrying model text becomes UNVERIFIED."""
    import app.main as be
    monkeypatch.setenv("RAG_EVIDENCE_GATE", "1")
    meta = {"contract": be._PUBLICATION_CONTRACT}
    crag = {"payload": {"answer": eg.CRAG_NOT_FOUND_NOTICE, "evidence_status": eg.UNVERIFIED},
            "status": 200}
    assert be._query_delivery_result({**crag, "_publication": meta}, "A") == crag
    pending = {"payload": {**crag["payload"], "processing_message": eg.PENDING_SOURCES_NOTICE},
               "status": 200}
    assert be._query_delivery_result({**pending, "_publication": meta}, "A") == pending
    blocked = be._query_public_block(eg.UNVERIFIED)
    for forged in ({"payload": {"answer": "model text", "evidence_status": eg.UNVERIFIED},
                    "status": 200},
                   {"payload": {**crag["payload"], "processing_message": "model text"},
                    "status": 200},
                   {"payload": {**crag["payload"], "chunks": [{"snippet": SECRET_TEXT}]},
                    "status": 200},
                   {**crag, "status": 201}):
        assert be._query_delivery_result({**forged, "_publication": meta}, "A") == blocked


def test_crag_notice_is_the_graph_text():
    """The constant is the text CRAGFallback writes (flag off: byte-identical)."""
    assert eg.CRAG_NOT_FOUND_NOTICE == ("Xin lỗi, mình không tìm thấy thông tin phù hợp trong "
                                        "tài liệu đã chọn để trả lời câu hỏi này.")
    assert eg.PENDING_SOURCES_NOTICE == ("Một số tài liệu đang được xử lý, mình sẽ trả lời "
                                         "đầy đủ hơn khi xong.")


def test_generation_fallback_stays_an_error(monkeypatch, history):
    import app.main as be
    out, _ = _graph_out(monkeypatch, OK_ANSWER)
    out.update(crag_fallback=True, gen_fallback=True)
    result = _finalize(be, monkeypatch, out)
    assert result["status"] == 422 and "answer" not in result["payload"]



def test_pending_sources_notice_kept_on_verified_and_insufficient(monkeypatch, history):
    import app.main as be
    out, _ = _graph_out(monkeypatch, OK_ANSWER)
    out["payload"]["processing_message"] = eg.PENDING_SOURCES_NOTICE
    result = _finalize(be, monkeypatch, out)
    assert result["payload"]["processing_message"] == eg.PENDING_SOURCES_NOTICE
    assert result["payload"]["answer"] == OK_PROSE
    out, _ = _graph_out(monkeypatch, OK_ANSWER)
    out["payload"]["processing_message"] = eg.PENDING_SOURCES_NOTICE
    out["evidence_gate"] = {"status": eg.INSUFFICIENT_EVIDENCE, "reasons": ["no_evidence"]}
    result = _finalize(be, monkeypatch, out, jid="dlv-ins")
    assert result["payload"] == {**eg.blocked_publication(eg.INSUFFICIENT_EVIDENCE)[0],
                                 "processing_message": eg.PENDING_SOURCES_NOTICE}


def test_a_processing_message_that_is_not_the_fixed_notice_is_dropped(monkeypatch, history):
    import app.main as be
    out, _ = _graph_out(monkeypatch, OK_ANSWER)
    out["payload"]["processing_message"] = "model text " + SECRET_TEXT
    result = _finalize(be, monkeypatch, out)
    assert "processing_message" not in result["payload"]
    assert "model text" not in json.dumps(result, ensure_ascii=False)
