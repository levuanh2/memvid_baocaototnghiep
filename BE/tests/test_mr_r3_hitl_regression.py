"""Round 3 PR-R3-07: HITL regression around the answer cache.

With HITL on, no cached answer, warm L1 hit or single-flight result may reach the user
without passing ReviewGate, and a pending or rejected answer is never written to the
cache. Tests marked "Guards" fail on the base commit (see
docs/research/modular-rag/round3/HITL-REGRESSION.md). HITL stays off in production
config; these tests turn it on in-process only.
"""
from __future__ import annotations

import json
import os
import time
import uuid

import numpy as np
import pytest
from langgraph.types import Command

from app.clients import redis_client
from app.domains.cache import llm_cache
from tests._qg_build import StubRetriever, base_env, build, init_state, user_state

def _chunk(text, stem="doc", cid=1):
    """A real RetrievedChunk: the Redis retrieval cache serialises dataclasses (a stub
    object makes retrieval_put raise and mark Redis unavailable, hiding the L2 path)."""
    from app.domains.retrieval.hybrid import RetrievedChunk
    return RetrievedChunk(chunk_id=cid, text=text, video_stem=stem)



def _interrupt(g, cfg):
    st = g.get_state(cfg)
    assert st.next == ("ReviewGate",), st.next
    for task in st.tasks:
        if getattr(task, "interrupts", None):
            return task.interrupts[0].value
    raise AssertionError("no interrupt")


def _cfg(tid):
    return {"configurable": {"thread_id": tid}}


@pytest.fixture
def hitl(monkeypatch):
    """HITL graph with a recording cache (no Redis)."""
    base_env(monkeypatch, HITL_ENABLED="1")
    writes, store = [], {}

    def set_cached(k, v):
        writes.append((k, v))
        store[k] = v

    cancelled = set()
    g, _ = build(get_cached=lambda k: store.get(k), set_cached=set_cached,
                 da_huy=lambda jid: jid in cancelled)
    return g, writes, store, cancelled


# ------------------------------------------------------------------ graph decisions
def test_pending_review_writes_nothing(hitl):
    g, writes, _store, _c = hitl
    g.invoke(user_state("q pending", "u1"), config=_cfg("pend"))
    assert _interrupt(g, _cfg("pend"))["answer"] == "generated answer"
    assert writes == []


def test_approve_caches_the_approved_payload_once(hitl):
    g, writes, _store, _c = hitl
    g.invoke(user_state("q approve", "u1"), config=_cfg("ok"))
    final = g.invoke(Command(resume={"action": "approve"}), config=_cfg("ok"))
    assert final["payload"]["answer"] == "generated answer"
    assert len(writes) == 1 and writes[0][1]["payload"]["answer"] == "generated answer"


def test_edit_caches_the_edited_answer_not_the_draft(hitl):
    g, writes, _store, _c = hitl
    g.invoke(user_state("q edit", "u1"), config=_cfg("ed"))
    g.invoke(Command(resume={"action": "edit", "answer": "reviewed text"}), config=_cfg("ed"))
    assert [w[1]["payload"]["answer"] for w in writes] == ["reviewed text"]


def test_reject_then_duplicate_resume_never_writes(hitl):
    g, writes, _store, _c = hitl
    g.invoke(user_state("q reject", "u1"), config=_cfg("rj"))
    out = g.invoke(Command(resume={"action": "reject"}), config=_cfg("rj"))
    assert out["cache_write_allowed"] is False
    again = g.invoke(Command(resume={"action": "approve"}), config=_cfg("rj"))  # duplicate
    assert "từ chối" in again["payload"]["answer"]
    assert writes == []


def test_rejected_cached_answer_is_not_written_back(hitl):
    g, writes, store, _c = hitl
    store["ck::u1::q cached"] = {"payload": {"answer": "cached answer"}, "status": 200}
    g.invoke(user_state("q cached", "u1"), config=_cfg("rc"))
    assert _interrupt(g, _cfg("rc"))["answer"] == "cached answer"     # reviewed, not served
    g.invoke(Command(resume={"action": "reject"}), config=_cfg("rc"))
    assert writes == []


def test_cancel_while_pending_writes_nothing(hitl):
    g, writes, _store, cancelled = hitl
    st = user_state("q cancel", "u1", job_id="job-cancel")
    g.invoke(st, config=_cfg("cx"))
    cancelled.add("job-cancel")
    out = g.invoke(Command(resume={"action": "approve"}), config=_cfg("cx"))
    assert out.get("cancelled") is True and out["payload"]["answer"] is None
    assert writes == []


# ------------------------------------------- old checkpoint against the real L1 cache
@pytest.fixture
def real_cache(monkeypatch, tmp_path):
    import app.main as main
    idx = tmp_path / "index"
    idx.mkdir()
    (idx / "index.json").write_text("{}", encoding="utf-8")
    monkeypatch.setenv("INDEX_DIR", str(idx))
    monkeypatch.setenv("MEMORY_DIR", str(tmp_path / "memory"))
    monkeypatch.setenv("REDIS_URL", "")
    redis_client.reset_for_tests(None)
    main._query_cache.clear()
    yield main
    main._query_cache.clear()


def test_pre_round3_checkpoint_resume_cannot_write_the_cache(real_cache, monkeypatch):
    """Guards: a paused checkpoint from before PR-R3-07 has a cache key without an epoch
    (and no authorized_scope). Its generation is meaningless after a restart, so approving
    it must not write an answer that may cite a document deleted while it waited."""
    main = real_cache
    base_env(monkeypatch, HITL_ENABLED="1")

    def legacy_key(q, sources, mem, filters=None, scope="public"):
        d = json.loads(main._make_query_cache_key(q, sources, mem, filters, scope))
        d.pop("epoch", None)      # the pre-Round-3 key format
        return json.dumps(d, ensure_ascii=False, sort_keys=True)

    g, _ = build(make_cache_key=legacy_key, get_cached=main._get_cached_query,
                 set_cached=main._set_cached_query)
    st = init_state("legacy question", selected_sources=["doc"])     # no authorized_scope
    g.invoke(st, config=_cfg("legacy"))
    _interrupt(g, _cfg("legacy"))
    g.invoke(Command(resume={"action": "approve"}), config=_cfg("legacy"))
    assert main._query_cache == {}


def test_epoch_checkpoint_resumed_after_a_delete_cannot_write(real_cache, monkeypatch):
    """A current-format checkpoint paused, then a soft delete ran: approve must not cache."""
    main = real_cache
    base_env(monkeypatch, HITL_ENABLED="1")
    g, _ = build(make_cache_key=main._make_query_cache_key, get_cached=main._get_cached_query,
                 set_cached=main._set_cached_query)
    g.invoke(user_state("paused question", "u1", "doc"), config=_cfg("paused"))
    main.invalidate_query_caches("document_soft_delete")
    g.invoke(Command(resume={"action": "approve"}), config=_cfg("paused"))
    assert main._query_cache == {}


# ----------------------------------------------------------------------- the route
def _local_redis():
    url = (os.getenv("REDIS_URL") or "").strip()
    if not (url.startswith("redis://localhost") or url.startswith("redis://127.0.0.1")):
        return None
    try:
        import redis
        c = redis.from_url(url, socket_connect_timeout=0.5, socket_timeout=0.5,
                           decode_responses=True)
        c.ping()
        return c
    except Exception:
        return None


def _poll(client, jid, want, tries=100):
    data = {}
    for _ in range(tries):
        data = client.get(f"/query-status/{jid}").get_json()
        if data.get("status") == want:
            return data
        if data.get("status") == "error":
            raise AssertionError(f"job error: {data.get('error')}")
        time.sleep(0.05)
    raise AssertionError(f"job {jid} did not reach {want}: {data.get('status')}")


def _wait_terminal(client, jid, tries=100):
    data = {}
    for _ in range(tries):
        data = client.get(f"/query-status/{jid}").get_json()
        if data.get("status") in ("done", "interrupted", "error"):
            return data
        time.sleep(0.05)
    raise AssertionError(f"job {jid} not terminal: {data.get('status')}")


@pytest.fixture
def hitl_route(client, monkeypatch, tmp_path):
    """/query with HITL on, the real query graph wired to main's real L1/L2 cache, and the
    local Redis (single-flight needs it; that is where the pre-graph serve lives)."""
    import app.main as main
    r = _local_redis()
    if r is None:
        pytest.skip("local Redis (REDIS_URL) not reachable")
    idx = tmp_path / "index"
    idx.mkdir()
    (idx / "index.json").write_text("{}", encoding="utf-8")
    monkeypatch.setenv("INDEX_DIR", str(idx))
    monkeypatch.setenv("MEMORY_DIR", str(tmp_path / "memory"))
    monkeypatch.setattr(llm_cache, "_NS", f"r3h{uuid.uuid4().hex[:10]}")
    monkeypatch.setattr(llm_cache, "encode_query_cached", lambda q: np.ones(8, dtype=np.float32))
    redis_client.reset_for_tests(r)
    monkeypatch.setenv("SINGLE_FLIGHT_ENABLED", "true")
    monkeypatch.setenv("SINGLE_FLIGHT_WAIT_SECONDS", "1.0")
    monkeypatch.setenv("SINGLE_FLIGHT_POLL_INTERVAL_SECONDS", "0.05")
    base_env(monkeypatch, HITL_ENABLED="1")
    drafts = {"n": 0}

    def summarize(*a, **k):
        drafts["n"] += 1
        return f"draft {drafts['n']}"

    g, _ = build(make_cache_key=main._make_query_cache_key, get_cached=main._get_cached_query,
                 set_cached=main._set_cached_query, summarize=summarize,
                 retriever=StubRetriever([_chunk("text of doc")]))
    monkeypatch.setattr(main, "QUERY_GRAPH", g)
    main._query_cache.clear()
    yield main, client, r, drafts
    main._query_cache.clear()
    for k in r.scan_iter(match=f"{llm_cache._NS}:*"):
        r.delete(k)
    redis_client.reset_for_tests(None)


def _ask(client, q="what does the doc say"):
    resp = client.post("/query", json={"q": q, "sources": ["doc"], "use_memory_tree": False})
    assert resp.status_code == 202, resp.get_data(as_text=True)
    return resp.get_json()["job_id"]


def _l2_entries(r):
    return list(r.scan_iter(match=f"{llm_cache._NS}:*:sc:*:e:*"))


def test_route_approved_answer_is_reviewed_again_not_served_warm(hitl_route):
    """Guards: the single-flight warm path served the cached (approved) answer before the
    graph ran, so the second identical question skipped ReviewGate."""
    main, client, r, drafts = hitl_route
    jid = _ask(client)
    assert _poll(client, jid, "interrupted")["result"]["payload"]["review"]["answer"] == "draft 1"
    assert main._query_cache == {} and _l2_entries(r) == []          # pending: nothing cached
    assert client.post(f"/query-resume/{jid}", json={"action": "approve"}).status_code == 202
    assert _poll(client, jid, "done")["result"]["payload"]["answer"] == "draft 1"
    assert len(main._query_cache) == 1 and len(_l2_entries(r)) == 1   # approved: cached

    jid2 = _ask(client)
    data = _wait_terminal(client, jid2)
    assert data["status"] == "interrupted", data
    assert data["result"]["payload"]["review"]["answer"] == "draft 1"  # the cached answer, under review
    assert drafts["n"] == 1


def test_route_single_flight_result_does_not_bypass_review(hitl_route, monkeypatch):
    """Guards: a follower of a single-flight leader returned the leader's cached answer
    without its own review."""
    main, client, r, _drafts = hitl_route
    calls = {"n": 0}

    def get_cached(key, **kw):
        calls["n"] += 1
        # first look (warm check) misses; the "leader" has cached its answer by the next poll
        return None if calls["n"] == 1 else {"payload": {"answer": "leader answer"}, "status": 200}

    monkeypatch.setattr(main, "_get_cached_query", get_cached)
    sf_key = llm_cache.single_flight_key("what does the doc say", ["doc"], None, None, False, "public")
    r.set(sf_key, "other-leader", ex=30)
    jid = _ask(client)
    data = _wait_terminal(client, jid)
    assert data["status"] == "interrupted", data
    assert main._SF_METRICS["bypass_hitl"] >= 1


def test_route_reject_then_same_question_drafts_again(hitl_route):
    main, client, r, drafts = hitl_route
    jid = _ask(client)
    _poll(client, jid, "interrupted")
    assert client.post(f"/query-resume/{jid}", json={"action": "reject"}).status_code == 202
    assert "từ chối" in _poll(client, jid, "done")["result"]["payload"]["answer"]
    assert main._query_cache == {} and _l2_entries(r) == []
    dup = client.post(f"/query-resume/{jid}", json={"action": "approve"})   # duplicate resume
    assert dup.status_code == 409
    assert main._query_cache == {} and _l2_entries(r) == []
    jid2 = _ask(client)
    assert _poll(client, jid2, "interrupted")["result"]["payload"]["review"]["answer"] == "draft 2"


def test_route_edit_caches_only_the_edited_answer(hitl_route):
    main, client, r, _drafts = hitl_route
    jid = _ask(client)
    _poll(client, jid, "interrupted")
    client.post(f"/query-resume/{jid}", json={"action": "edit", "answer": "reviewed text"})
    assert _poll(client, jid, "done")["result"]["payload"]["answer"] == "reviewed text"
    cached = [v["value"]["payload"]["answer"] for v in main._query_cache.values()]
    assert cached == ["reviewed text"]


def test_hitl_active_follows_the_flag(monkeypatch):
    """HITL off (and no ReviewGate in the graph): single-flight keeps its old behaviour."""
    import app.main as main
    base_env(monkeypatch, HITL_ENABLED="0")
    monkeypatch.setattr(main, "QUERY_GRAPH", None)
    assert main._hitl_active() is False
    base_env(monkeypatch, HITL_ENABLED="1")
    assert main._hitl_active() is True
