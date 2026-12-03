"""Task63 item 7: an offline fake model at the llm_factory seam (E2E_FAKE_LLM=1).

Each case runs in a fresh interpreter: PROVIDERS is decided at import time.
The sockets are disabled inside the child, so a real provider call would raise.
"""
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

BE = Path(__file__).resolve().parents[1]
KEYS = ("GEMINI_API_KEY", "GROQ_API_KEY", "FPT_AI_API_KEY", "COHERE_API_KEY",
        "OLLAMA_HOST", "LLM_GATEWAY_ADDR", "RERANK_BACKEND", "E2E_PROCESS", "DATABASE_URL",
        "E2E_HOSTED_TEST", "E2E_EXPECT_REF", "E2E_DENY_REF")


def _child(code, **env_over):
    env = {k: v for k, v in os.environ.items() if k not in KEYS}
    env.update({"SKIP_DOTENV": "1", "SKIP_MODEL_LOAD": "1", "PYTHONIOENCODING": "utf-8",
                "E2E_FAKE_LLM": "1", "E2E_PROCESS": "run_e2e_server",
                "RERANK_BACKEND": "identity",
                "DATABASE_URL": "postgresql://u:p@127.0.0.1:5432/fake_llm_test"}, **env_over)
    for k in KEYS:
        env.setdefault(k, "")
    prelude = textwrap.dedent("""
        import socket
        class _NoNet(socket.socket):
            def connect(self, *a, **k): raise OSError("network disabled in test")
        socket.socket = _NoNet
        socket.create_connection = lambda *a, **k: (_ for _ in ()).throw(OSError("network disabled"))
    """)
    return subprocess.run([sys.executable, "-c", prelude + textwrap.dedent(code)], cwd=BE,
                          env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)


def test_fake_replaces_every_provider_and_needs_no_network():
    r = _child("""
        from app.clients import llm_factory as lf
        assert lf.PROVIDERS == ["fake"], lf.PROVIDERS
        text = lf.ask_ai("Giải thích context switch", feature="chat")
        assert "E2E_FAKE_LLM" in text, text
        msg = lf.get_llm("chat").invoke("Giải thích context switch")
        assert "E2E_FAKE_LLM" in msg.content, msg.content
        print("ok")
    """)
    assert r.returncode == 0 and "ok" in r.stdout, r.stdout + r.stderr


def test_fake_streams_through_get_llm():
    r = _child("""
        from app.clients import llm_factory as lf
        parts = [c.content for c in lf.get_llm("chat").stream("hỏi")]
        assert "".join(parts).strip(), parts
        print("ok")
    """)
    assert r.returncode == 0 and "ok" in r.stdout, r.stdout + r.stderr


def test_a_json_prompt_gets_parseable_json():
    r = _child("""
        import json
        from app.clients import llm_factory as lf
        out = lf.ask_ai("Trả về JSON với khoá items", system_prompt="Chỉ trả JSON.", feature="mindmap")
        json.loads(out)
        print("ok")
    """)
    assert r.returncode == 0 and "ok" in r.stdout, r.stdout + r.stderr


def test_the_fake_wins_over_the_llm_gateway():
    r = _child("""
        from app.clients import llm_factory as lf
        assert "E2E_FAKE_LLM" in lf.ask_ai("x")
        print("ok")
    """, LLM_GATEWAY_ADDR="127.0.0.1:50051")
    assert r.returncode == 0 and "ok" in r.stdout, r.stdout + r.stderr


def test_the_fake_refuses_to_start_beside_a_real_provider_key():
    r = _child("from app.clients import llm_factory", FPT_AI_API_KEY="real-looking-key")
    assert r.returncode != 0
    assert "E2E_FAKE_LLM" in r.stderr and "real-looking-key" not in r.stdout + r.stderr


def test_without_the_flag_nothing_changes():
    r = _child("""
        from app.clients import llm_factory as lf
        assert "fake" not in lf.PROVIDERS, lf.PROVIDERS
        print("ok")
    """, E2E_FAKE_LLM="")
    assert r.returncode == 0 and "ok" in r.stdout, r.stdout + r.stderr


# Codex task63 recheck P1: every remote path is refused, and only the E2E harness may enable it.
def test_the_fake_refuses_beside_a_cohere_key():
    r = _child("from app.clients import llm_factory", COHERE_API_KEY="real-looking-key")
    assert r.returncode != 0 and "E2E_FAKE_LLM" in r.stderr and "real-looking-key" not in r.stderr


def test_the_fake_refuses_a_remote_reranker():
    r = _child("from app.clients import llm_factory", RERANK_BACKEND="cohere")
    assert r.returncode != 0 and "E2E_FAKE_LLM" in r.stderr


def test_the_fake_refuses_outside_the_e2e_harness():
    r = _child("from app.clients import llm_factory", E2E_PROCESS="")
    assert r.returncode != 0 and "E2E_FAKE_LLM" in r.stderr


# Codex task63 recheck round 2: the marker is only text, so the database decides too.
PROD_POOLER = ("postgresql://studymap_app.zyxwvutsrqponmlkjihg:pw@"
               "aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres")


def test_the_fake_refuses_a_production_shaped_database_even_with_the_marker():
    r = _child("from app.clients import llm_factory", DATABASE_URL=PROD_POOLER)
    assert r.returncode != 0 and "E2E_FAKE_LLM" in r.stderr and "zyxwvutsrqponmlkjihg" not in r.stderr


def test_a_local_reranker_is_not_treated_as_remote():
    r = _child("""
        from app.clients import llm_factory as lf
        assert lf.PROVIDERS == ["fake"]
        print("ok")
    """, RERANK_BACKEND="cross_encoder")
    assert r.returncode == 0 and "ok" in r.stdout, r.stdout + r.stderr


def test_the_fpt_reranker_is_refused():
    r = _child("from app.clients import llm_factory", RERANK_BACKEND="fpt")
    assert r.returncode != 0 and "E2E_FAKE_LLM" in r.stderr


# V9.3 Task 4: the fake must drive each flow's SUCCESS path through the app's own parsers and
# validators (no degraded skeleton, no "model failed"), still offline.
CHUNKS = [{"chunk_id": f"id-{i}", "chunk_keys": [f"k{i}"], "heading": f"Mục {i}",
           "text": f"Nội dung đoạn {i} về hệ điều hành và lập lịch tiến trình."} for i in range(4)]


def test_quiz_generation_passes_validation_with_the_fake():
    r = _child(f"""
        from app.domains.quiz.generator import build_context, generate_questions
        from app.domains.ai_validation.rules import validate_questions
        ctx, ref_map = build_context({CHUNKS!r})
        qs, err, calls = generate_questions(ctx, {{"question_count": 5, "question_types": ["multiple_choice"]}})
        assert err is None and calls == 1, (err, calls)
        ok, bad = validate_questions(qs, allowed_chunk_refs=list(ref_map), allowed_types=["multiple_choice"])
        assert len(ok) == 5 and not bad, (len(ok), bad)
        print("ok")
    """)
    assert r.returncode == 0 and "ok" in r.stdout, r.stdout + r.stderr


def test_mind_map_outline_enrich_and_relations_succeed_with_the_fake():
    r = _child(f"""
        from services.mindmap.pipeline.outline import build_outline
        from services.mindmap.pipeline.enrich import enrich_branches
        from services.mindmap.pipeline.relations import extract_relations
        mm = {{"title": "Hệ điều hành", "chunks": {CHUNKS!r}}}
        nodes = build_outline(mm, model="fake")
        assert nodes and sum(n["kind"] == "section" for n in nodes) == 3, nodes
        enriched, degraded = enrich_branches(mm, nodes, model="fake")
        assert degraded is False, "enrich degraded"
        assert any(n.get("note") for n in enriched), enriched
        rels, rel_degraded = extract_relations(enriched, model="fake")
        assert rel_degraded is False and rels == [], (rels, rel_degraded)
        print("ok")
    """)
    assert r.returncode == 0 and "ok" in r.stdout, r.stdout + r.stderr


def test_summary_sections_and_overview_succeed_with_the_fake():
    r = _child(f"""
        from services.summary.pipeline.summarize import summarize_sections
        from services.summary.pipeline.synthesize import synthesize
        mm = {{"title": "Hệ điều hành", "chunks": {CHUNKS!r}}}
        sections = [{{"id": "s1", "title": "Lập lịch", "chunk_refs": ["k0", "k1"]}},
                    {{"id": "s2", "title": "Bộ nhớ", "chunk_refs": ["k2"]}}]
        out, missing = summarize_sections(mm, sections)
        assert missing == [] and all(s["summary"] for s in out), (missing, out)
        meta, degraded = synthesize(out, doc_title="Hệ điều hành")
        assert degraded is False and meta["overview"], (meta, degraded)
        print("ok")
    """)
    assert r.returncode == 0 and "ok" in r.stdout, r.stdout + r.stderr


def test_without_the_fake_skip_model_load_still_skips_the_model():
    r = _child("""
        from services.mindmap.pipeline.outline import build_outline
        from app.clients.llm_factory import llm_disabled
        assert llm_disabled() is True
        assert build_outline({"chunks": [{"chunk_keys": ["k0"], "text": "x"}]}, model="m") is None
        print("ok")
    """, E2E_FAKE_LLM="")
    assert r.returncode == 0 and "ok" in r.stdout, r.stdout + r.stderr
