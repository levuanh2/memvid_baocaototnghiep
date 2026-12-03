import json
import pytest
from services.mindmap.pipeline import enrich as en
from services.mindmap.pipeline.skeleton import build_skeleton


def _input_and_skeleton():
    chunks = [
        {"key": "0", "text": "định nghĩa khái niệm A rất dài", "heading_path": "1. Khái niệm", "chunk_keys": ["0"]},
        {"key": "1", "text": "các bước của phương pháp B", "heading_path": "2. Phương pháp", "chunk_keys": ["1"]},
    ]
    mm = {"title": "Doc", "sources": ["d"], "chunks": chunks, "tree_sections": []}
    nodes, _ = build_skeleton(mm)
    return mm, nodes


def _first_branch(prompt) -> bool:
    """Branches are enriched in parallel and merged as they complete, so a fake that gives
    every branch the same children makes two nodes with one title, in either order. Only
    branch "1. Khái niệm" (allowed key "0") gets children here."""
    return "Nhánh: 1. Khái niệm" in str(prompt)


def test_enrich_merges_llm_children_with_valid_chunk_refs(monkeypatch):
    monkeypatch.delenv("SKIP_MODEL_LOAD", raising=False)
    def fake_ask(prompt, system_prompt=None, model=None, feature=None, options=None, **kw):
        kids = [{"title": "Định nghĩa", "note": "n", "chunk_keys": ["0", "BỊA"]}] if _first_branch(prompt) else []
        return json.dumps({"title": "Khái niệm A" if _first_branch(prompt) else "Phương pháp B",
                           "note": "Tóm 1 câu.", "children": kids})
    monkeypatch.setattr(en, "ask_ai", fake_ask)
    mm, skeleton = _input_and_skeleton()
    nodes, degraded = en.enrich_branches(mm, skeleton, model="m", timeout_sec=5)
    assert degraded is False
    enriched_branch = next(n for n in nodes if n["title"] == "Khái niệm A")
    assert enriched_branch["note"] == "Tóm 1 câu."
    kid = next(n for n in nodes if n["title"] == "Định nghĩa")
    assert kid["parent"] == enriched_branch["id"]
    assert kid["chunk_refs"] == ["0"]           # "BỊA" bị lọc — chỉ giữ key thuộc nhánh


def test_enrich_branch_failure_keeps_skeleton_sets_degraded(monkeypatch):
    monkeypatch.delenv("SKIP_MODEL_LOAD", raising=False)
    def boom(*a, **kw):
        raise RuntimeError("llm chết")
    monkeypatch.setattr(en, "ask_ai", boom)
    mm, skeleton = _input_and_skeleton()
    nodes, degraded = en.enrich_branches(mm, skeleton, model="m", timeout_sec=5)
    assert degraded is True
    assert {n["title"] for n in nodes} >= {"1. Khái niệm", "2. Phương pháp"}  # skeleton còn nguyên


def test_enrich_respects_cancel(monkeypatch):
    monkeypatch.delenv("SKIP_MODEL_LOAD", raising=False)
    calls = {"n": 0}
    def fake_ask(*a, **kw):
        calls["n"] += 1
        return json.dumps({"title": "X", "note": "", "children": []})
    monkeypatch.setattr(en, "ask_ai", fake_ask)
    mm, skeleton = _input_and_skeleton()
    nodes, _ = en.enrich_branches(mm, skeleton, model="m", timeout_sec=5, cancel_cb=lambda: True)
    assert calls["n"] == 0                       # huỷ trước khi gọi


def test_enrich_nested_children_become_detail_nodes(monkeypatch):
    monkeypatch.delenv("SKIP_MODEL_LOAD", raising=False)
    def fake_ask(prompt, system_prompt=None, model=None, feature=None, options=None, **kw):
        if not _first_branch(prompt):
            return json.dumps({"title": "Phương pháp B", "note": "Tóm.", "children": []})
        return json.dumps({"title": "Khái niệm A", "note": "Tóm.", "children": [
            {"title": "Định nghĩa", "note": "n", "chunk_keys": ["0"], "children": [
                {"title": "Ví dụ cụ thể", "note": "vd", "chunk_keys": ["0", "BỊA"]},
            ]},
        ]})
    monkeypatch.setattr(en, "ask_ai", fake_ask)
    mm, skeleton = _input_and_skeleton()
    nodes, degraded = en.enrich_branches(mm, skeleton, model="m", timeout_sec=5)
    assert degraded is False
    idea = next(n for n in nodes if n["title"] == "Định nghĩa")
    detail = next(n for n in nodes if n["title"] == "Ví dụ cụ thể")
    assert detail["parent"] == idea["id"]
    assert detail["kind"] == "detail"
    assert detail["chunk_refs"] == ["0"]  # "BỊA" bị lọc ở cả tầng detail


def test_enrich_numeric_chunk_keys_stored_as_strings(monkeypatch):
    # codex #3: model trả chunk_keys dạng số [0] → chunk_refs phải là chuỗi "0"
    monkeypatch.delenv("SKIP_MODEL_LOAD", raising=False)
    def fake_ask(*a, **kw):
        kids = [{"title": "Con", "note": "", "chunk_keys": [0]}] if _first_branch(a[0]) else []
        return json.dumps({"title": "T", "note": "", "children": kids})
    monkeypatch.setattr(en, "ask_ai", fake_ask)
    mm, skeleton = _input_and_skeleton()
    nodes, _ = en.enrich_branches(mm, skeleton, model="m", timeout_sec=5)
    kid = next(n for n in nodes if n["title"] == "Con")
    assert kid["chunk_refs"] == ["0"]


def test_enrich_retries_once_on_malformed_json(monkeypatch):
    # LLM thi thoảng trả JSON hỏng (đo thật 1/4 nhánh) — retry 1 lần trước khi degraded
    monkeypatch.delenv("SKIP_MODEL_LOAD", raising=False)
    calls = {"n": 0}
    def flaky_ask(*a, **kw):
        calls["n"] += 1
        if calls["n"] == 1:
            return '{"title": "hỏng", broken'
        return json.dumps({"title": "OK sau retry", "note": "n", "children": []})
    monkeypatch.setattr(en, "ask_ai", flaky_ask)
    mm, skeleton = _input_and_skeleton()
    nodes, degraded = en.enrich_branches(mm, skeleton[:2], model="m", timeout_sec=5)  # root + 1 section
    assert degraded is False
    assert any(n["title"] == "OK sau retry" for n in nodes)
    assert calls["n"] == 2


def test_enrich_bao_progress_TRUOC_khi_nhanh_dau_chay_xong(monkeypatch):
    """Dòng progress đầu tiên không được chờ một nhánh chạy xong.

    Trên máy thật, nhánh đầu mất 166 giây. Nếu progress chỉ phát khi nhánh XONG thì
    trong 166 giây đó FE hiện một chip đứng yên — người dùng đọc là treo và bấm huỷ
    đúng lúc công việc vẫn đang chạy. Test chốt: có ít nhất một lần báo được phát ra
    TRƯỚC khi lời gọi LLM đầu tiên trả về.
    """
    monkeypatch.delenv("SKIP_MODEL_LOAD", raising=False)
    moc = []

    def cham(*a, **kw):
        # Ghi lại số lần báo đã phát tại thời điểm LLM bắt đầu trả lời.
        moc.append(("llm", len(bao)))
        return json.dumps({"title": "X", "note": "", "children": []})

    bao = []
    monkeypatch.setattr(en, "ask_ai", cham)
    mm, skeleton = _input_and_skeleton()
    en.enrich_branches(mm, skeleton, model="m", timeout_sec=5, max_workers=1,
                       progress_cb=lambda p, msg: bao.append((p, msg)))

    assert moc, "khong goi LLM lan nao"
    assert moc[0][1] >= 1, "LLM dau tien chay ma chua bao progress lan nao"
    assert bao[0][0] == 30 and "1/" in bao[0][1]


def test_enrich_persists_node_type_through_sanitize(monkeypatch):
    """Regression for the "every node is just topic+summary" fix: node_type
    must survive both enrich_branches' own dict construction AND
    sanitize_nodes' NodeV2 round-trip (which previously would have silently
    dropped it — Pydantic's default extra="ignore" behavior)."""
    monkeypatch.delenv("SKIP_MODEL_LOAD", raising=False)
    def fake_ask(prompt, system_prompt=None, model=None, feature=None, options=None, **kw):
        return json.dumps({"title": "Khái niệm A", "node_type": "definition", "note": "Ý nghĩa.",
                           "children": [{"title": "Bước 1", "node_type": "process", "note": "n",
                                        "chunk_keys": ["0"]}]})
    monkeypatch.setattr(en, "ask_ai", fake_ask)
    mm, skeleton = _input_and_skeleton()
    nodes, degraded = en.enrich_branches(mm, skeleton, model="m", timeout_sec=5)
    assert degraded is False
    branch = next(n for n in nodes if n["title"] == "Khái niệm A")
    assert branch["node_type"] == "definition"
    kid = next(n for n in nodes if n["title"] == "Bước 1")
    assert kid["node_type"] == "process"


def test_enrich_off_taxonomy_node_type_defaults_to_concept(monkeypatch):
    """Never persist a value outside NODE_TYPES, whether the model invents one
    or omits the field entirely — same safety net as `kind`'s own default."""
    monkeypatch.delenv("SKIP_MODEL_LOAD", raising=False)
    def fake_ask(prompt, system_prompt=None, model=None, feature=None, options=None, **kw):
        return json.dumps({"title": "X", "node_type": "not_a_real_type", "note": "",
                           "children": [{"title": "Y", "note": "", "chunk_keys": ["0"]}]})
    monkeypatch.setattr(en, "ask_ai", fake_ask)
    mm, skeleton = _input_and_skeleton()
    nodes, _ = en.enrich_branches(mm, skeleton, model="m", timeout_sec=5)
    branch = next(n for n in nodes if n["title"] == "X")
    assert branch["node_type"] == "concept"
    kid = next(n for n in nodes if n["title"] == "Y")
    assert kid["node_type"] == "concept"  # field omitted entirely by the model


def test_merged_titles_are_unique_per_branch_in_these_tests(monkeypatch):
    """Guard for the fakes above: the second branch really gets no children (else the
    `next(... title ...)` lookups would again depend on which thread finished first)."""
    monkeypatch.delenv("SKIP_MODEL_LOAD", raising=False)
    prompts = []

    def fake_ask(prompt, *a, **kw):
        prompts.append(prompt)
        kids = [{"title": "Con", "note": "", "chunk_keys": ["0"]}] if _first_branch(prompt) else []
        return json.dumps({"title": "T", "note": "", "children": kids})
    monkeypatch.setattr(en, "ask_ai", fake_ask)
    mm, skeleton = _input_and_skeleton()
    nodes, _ = en.enrich_branches(mm, skeleton, model="m", timeout_sec=5)
    assert sum(_first_branch(p) for p in prompts) == 1 and len(prompts) == 2
    assert [n["title"] for n in nodes].count("Con") == 1
