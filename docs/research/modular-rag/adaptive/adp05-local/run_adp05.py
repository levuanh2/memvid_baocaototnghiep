"""ADP-05 offline evidence. Actual compiled graph; deterministic fixture providers."""
from html import escape
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

from pytest import MonkeyPatch
from tests._qg_build import StubChunk, base_env, build, run, user_state

OUT = Path(sys.argv[1]).resolve()
OUT.mkdir(parents=True, exist_ok=True)
HEAD = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
TREE = subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"], text=True).strip()
STEM = "thu-vien-sao-mai-fixture"
TITLE = "Thư viện Sao Mai (tài liệu giả)"
PASSAGES = [
    "Thời hạn mượn sách là 7 ngày. Được gia hạn một lần khi chưa có người đặt.",
    "Phòng học nhóm phải đặt trước ít nhất một ngày. Nếu quá 15 phút không đến thì mất lượt.",
]
QUESTIONS = (
    ("FAST", "Thời hạn mượn sách là bao nhiêu ngày?"),
    ("QUALITY", "So sánh quy định gia hạn sách với quy định giữ lượt đặt phòng học nhóm."),
)

def quote_evidence(question, chunks, **kwargs):
    joined = "\n".join(map(str, chunks))
    selected = [p for p in PASSAGES if p in joined]
    assert selected, "The actual graph passed no fixture source to the answer function"
    if question == QUESTIONS[0][1]:
        return selected[0].split(". ")[0] + "."
    return " ".join(selected)

def run_evidence():
    from app import main
    from app.domains.retrieval import rerank

    statuses = {}
    results = []
    with MonkeyPatch.context() as m:
        flags = dict(RERANK_ENABLED="1", RERANK_TOP_N="2", RERANK_CANDIDATE_K="10",
                     RAG_EVIDENCE_GATE="0", ADAPTIVE_TRACE_PAYLOAD="1")
        config_client = main.app.test_client()
        for flag in ("0", "1"):
            base_env(m, ADAPTIVE_RETRIEVAL_ENABLED=flag, **flags)
            response = config_client.get("/api/config/status")
            assert response.status_code == 200
            config = response.json
            assert config["adaptive_retrieval"]["enabled"] is (flag == "1")
            statuses[flag] = {"http_status": response.status_code, "adaptive_retrieval": config["adaptive_retrieval"],
                              "rerank": config["rerank"], "skip_model_load": config["skip_model_load"]}

        calls = []
        def fixture_rerank(question, texts, **kwargs):
            calls.append(question)
            # Reorder the same two results; no model weights or remote providers.
            return [(1, 2.0), (0, 1.0)], "applied", "logit"

        with patch.object(rerank, "warmup", lambda: None), patch.object(
            rerank, "rerank_texts_with_status", fixture_rerank
        ):
            graph, _ = build(
                retriever_chunks=[StubChunk(p, stem=STEM, cid=i + 1) for i, p in enumerate(PASSAGES)],
                summarize=quote_evidence,
            )
            for i, (arm, question) in enumerate(QUESTIONS, 1):
                before = len(calls)
                request = f"adp05-local-{i}"
                state = run(graph, user_state(question, "fixture-learner", STEM, job_id=request),
                            thread_id=request)
                response = state["payload"]
                trace = response["retrieval_trace"]
                rerank_used = len(calls) - before
                assert state.get("status_code", 200) == 200
                assert trace["selected_route"] == arm and trace["outcome"] == "retrieved"
                assert trace["executed"] and not trace["cache_hit"] and trace["fallback_reason"] is None
                if arm == "FAST":
                    assert not trace["rerank_requested"] and not trace["rerank_applied"]
                    assert trace["rerank_status"] == "skipped" and rerank_used == 0
                else:
                    assert trace["rerank_requested"] and trace["rerank_applied"]
                    assert trace["rerank_status"] == "applied" and rerank_used == 1
                texts = [str(t) for t in state["retrieved_chunks"]]
                assert all(any(p in t for t in texts) for p in PASSAGES)
                assert state["retrieved_stems"] == [STEM, STEM]
                ids = state["retrieved_chunk_ids"]
                results.append(dict(arm=arm, question=question, answer=response["answer"], request=request,
                                    source=TITLE, source_stem=STEM, passages=list(zip(ids, texts, strict=True)),
                                    trace=trace, fixture_reranker_calls=rerank_used))
    return {"head": HEAD, "tree": TREE, "mode": "local fixture providers; actual compiled query graph",
            "status": statuses, "requests": results}

CSS = """body{font:22px system-ui,sans-serif;background:#edf5f7;color:#112b38;margin:0;padding:48px}
main{max-width:1120px;background:white;margin:auto;padding:36px 46px;border-radius:18px}
.badge{display:inline-block;padding:7px 12px;border-radius:8px;background:#d9efe7;font-weight:bold}
h1{font-size:42px;margin:18px 0} h2{font-size:24px;margin:20px 0 8px}
p{margin:8px 0} small{font-size:16px;color:#325464} pre{font:18px ui-monospace,monospace;white-space:pre-wrap}
li{margin-bottom:7px} footer{margin-top:20px;border-top:1px solid #afc5ce;padding-top:10px}"""
def page(title, body, observation):
    return ("<!doctype html><meta charset=utf-8><html lang=vi><title>" + escape(title)
            + "</title><style>" + CSS + "</style><main><span class=badge>LOCAL · DỮ LIỆU GIẢ · NHÀ CUNG CẤP GIẢ LẬP</span>"
            + f"<h1>{escape(title)}</h1>" + body
            + f"<footer><small>ADP-05 · graph thật, không phải giao diện sản phẩm · {HEAD[:12]} · {escape(observation)}</small></footer></main></html>")

evidence = run_evidence()
(OUT / "evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n")
for i, rec in enumerate(evidence["requests"]):
    arm = rec["arm"]
    title = f"{arm} · Câu hỏi, câu trả lời và nguồn"
    body = f'<h2>Câu hỏi</h2><p>{escape(rec["question"])}</p><h2>Trả lời trích dẫn từ fixture</h2><p>{escape(rec["answer"])}</p>'
    body += f'<h2>Nguồn truy xuất: {escape(rec["source"])}</h2><ul>'
    body += "".join(f"<li>Đoạn {escape(str(cid))}: {escape(p)}</li>" for cid, p in rec["passages"]) + "</ul>"
    name = f"{i * 2 + 1:02}_{arm}_QUERY"
    (OUT / f"{name}.html").write_text(page(title, body, rec["request"]))
    title = f"{arm} · Trace từ graph"
    fields = ("selected_route", "decision_reason", "outcome", "executed", "cache_hit",
              "candidate_count", "final_top_k", "rerank_requested", "rerank_applied",
              "rerank_status", "fallback_reason")
    show = {k: rec["trace"].get(k) for k in fields}
    show["fixture_reranker_calls"] = rec["fixture_reranker_calls"]
    body = "<pre>" + escape(json.dumps(show, ensure_ascii=False, indent=2)) + "</pre>"
    name = f"{i * 2 + 2:02}_{arm}_TRACE"
    (OUT / f"{name}.html").write_text(page(title, body, rec["request"]))
