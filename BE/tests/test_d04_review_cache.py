"""D04-PD-REPAIR-002: a derivative cache denial survives review, and an edit is rechecked.

Synthetic graph stubs only (no LLM, no network). Each case checks the final payload
and the actual cache contents after Finalize, not just the review status.
"""
from __future__ import annotations

from langgraph.types import Command

from tests._qg_build import StubChunk, base_env, build, init_state

Q = "Đạo hàm của x² là gì?"
REFUSAL = "Không đủ căn cứ trong tài liệu để xác nhận công thức đạo hàm này."
SOURCE = StubChunk("Đa thức x² có đạo hàm 2x.")


def _run(monkeypatch, chunks, generated, decision, thread):
    base_env(monkeypatch, HITL_ENABLED="1")
    g, cache = build(retriever_chunks=chunks, summarize=lambda *a, **k: generated)
    cfg = {"configurable": {"thread_id": thread}}
    g.invoke(init_state(Q), config=cfg)
    final = g.invoke(Command(resume=decision), config=cfg)
    return final, cache


def test_unsupported_claim_approved_stays_uncached(monkeypatch):
    final, cache = _run(monkeypatch, [StubChunk("Hàm số liên tục.")], "Đạo hàm x² là 2x.",
                        {"action": "approve"}, "d04-deny-approve")
    assert final["payload"]["answer"] == REFUSAL
    assert final["cache_write_allowed"] is False
    assert cache == {}


def test_unsupported_claim_edited_by_reviewer_stays_uncached(monkeypatch):
    final, cache = _run(monkeypatch, [StubChunk("Hàm số liên tục.")], "Đạo hàm x² là 2x.",
                        {"action": "edit", "answer": "Đạo hàm x² là 2x."}, "d04-deny-edit")
    assert final["payload"]["answer"] == "Đạo hàm x² là 2x."
    assert final["cache_write_allowed"] is False
    assert cache == {}


def test_supported_claim_approved_is_cached(monkeypatch):
    final, cache = _run(monkeypatch, [SOURCE], "Đạo hàm x² là 2x.",
                        {"action": "approve"}, "d04-ok-approve")
    assert final["payload"]["answer"] == "Đạo hàm x² là 2x."
    assert final["cache_write_allowed"] is True
    assert [v["payload"]["answer"] for v in cache.values()] == ["Đạo hàm x² là 2x."]


def test_supported_generation_edited_to_unsupported_claim_is_not_cached(monkeypatch):
    final, cache = _run(monkeypatch, [SOURCE], "Đạo hàm x² là 2x.",
                        {"action": "edit", "answer": "Đạo hàm x² là x."}, "d04-ok-edit-bad")
    assert final["payload"]["answer"] == "Đạo hàm x² là x."
    assert final["cache_write_allowed"] is False
    assert cache == {}


def test_supported_generation_edited_to_supported_claim_is_cached(monkeypatch):
    final, cache = _run(monkeypatch, [SOURCE], "Đạo hàm x² là 2x.",
                        {"action": "edit", "answer": "Theo tài liệu, đạo hàm của x² là 2x."},
                        "d04-ok-edit-good")
    assert final["cache_write_allowed"] is True
    assert [v["payload"]["answer"] for v in cache.values()] == [
        "Theo tài liệu, đạo hàm của x² là 2x."]
