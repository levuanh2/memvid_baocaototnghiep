"""Use fake SDK/CLI inputs only. No provider calls or real credentials."""

import logging
from threading import Condition

import pytest


SENTINEL = "SYNTHETIC_TEST_PRIVATE_9dc2"


def test_provider_error_omits_prompt_response_url_and_token(monkeypatch, caplog, capsys):
    from app.clients import llm_factory as lf

    def _fail(*args, **kwargs):
        raise RuntimeError(
            f"prompt={SENTINEL}_prompt response={SENTINEL}_response "
            f"https://example.invalid?signature={SENTINEL}_sig token={SENTINEL}_token"
        )

    monkeypatch.setattr(lf, "_gateway_addr", lambda: None)
    monkeypatch.setattr(lf, "E2E_FAKE_LLM", False)
    monkeypatch.setattr(lf, "PROVIDERS", ["ollama"])
    monkeypatch.setattr(lf, "_ollama_chat_llm", _fail)
    with pytest.raises(RuntimeError, match="All AI providers failed") as failure:
        lf.ask_ai(f"{SENTINEL}_question")
    out = capsys.readouterr()
    assert SENTINEL not in caplog.text + out.out + out.err + str(failure.value)
    assert "provider=ollama error_class=RuntimeError" in caplog.text


def test_cache_logs_no_cached_question_or_judge_response(monkeypatch, caplog):
    from app.clients import llm_factory as lf
    from app.domains.cache import llm_cache as lc

    class Judge:
        def invoke(self, _prompt):
            return '{"same_intent": false, "reason": "' + SENTINEL + '_judge"}'

    monkeypatch.delenv("SKIP_MODEL_LOAD", raising=False)
    monkeypatch.setattr(lc.logger, "propagate", True)
    monkeypatch.setattr(lf, "get_llm", lambda *a, **k: Judge())
    with caplog.at_level(logging.INFO, logger=lc.logger.name):
        assert not lc._answer_ok({"q": SENTINEL + "_cached", "payload": {"answer": ""}})
        assert not lc.judge_reuse(f"{SENTINEL}_new", f"{SENTINEL}_old")
    assert "event=cache_miss_empty_cached_answer" in caplog.text
    assert "reason=model_denied" in caplog.text
    assert SENTINEL not in caplog.text


def test_evaluation_unexpected_failure_is_safe_on_stderr(monkeypatch, capsys):
    from evaluation import runner

    def _fail(*args, **kwargs):
        raise ValueError(SENTINEL + "_diagnostic")

    monkeypatch.setattr(runner, "run", _fail)
    assert runner.main(["run", "--config", "fixture", "--dataset", "fixture"]) == 3
    assert capsys.readouterr().err == "evaluation failed: ValueError\n"



def test_query_http_status_hides_worker_failure(client, monkeypatch, caplog):
    from app import main

    def _fail(*args, **kwargs):
        raise RuntimeError(f"{SENTINEL}_conversation https://example.invalid/?sig={SENTINEL}")

    # The worker publishes HTTP error state before writing its diagnostic.
    # Synchronize on the actual caplog record, not on that earlier state.
    diagnostics = Condition()
    captured_job_ids = set()
    original_emit = caplog.handler.emit

    def capture_and_signal(record):
        original_emit(record)
        if record.msg == "query_job_failed job_id=%s error_class=%s":
            with diagnostics:
                captured_job_ids.add(record.args[0])
                diagnostics.notify_all()

    monkeypatch.setattr(caplog.handler, "emit", capture_and_signal)
    monkeypatch.setattr(main, "_langgraph_invoke", _fail)
    posted = client.post("/query", json={"q": SENTINEL + "_question", "sources": [],
                                          "use_memory_tree": False})
    assert posted.status_code == 202
    job_id = posted.get_json()["job_id"]
    with diagnostics:
        assert diagnostics.wait_for(lambda: job_id in captured_job_ids, timeout=5), (
            "query worker did not log its fixture failure"
        )
    result = client.get(f"/query-status/{job_id}").get_json()
    assert result["status"] == "error"
    assert result["error"]
    assert SENTINEL not in result["error"]
    assert SENTINEL not in caplog.text
    assert f"query_job_failed job_id={job_id} error_class=RuntimeError" in caplog.text



def test_provider_constructor_keeps_only_the_fixed_error_class(monkeypatch):
    from app.clients import llm_factory as lf

    def unavailable(*_args, **_kwargs):
        raise RuntimeError("fixture provider initialization failed")

    monkeypatch.setattr(lf, "E2E_FAKE_LLM", False)
    monkeypatch.setattr(lf, "PROVIDERS", ["ollama"])
    monkeypatch.setattr(lf, "_ollama_chat_llm", unavailable)
    with pytest.raises(RuntimeError) as exc:
        lf.get_llm("chat")
    assert str(exc.value) == "Khong dung duoc chat model: PROVIDERS exhausted (RuntimeError)"


def test_eval_preflight_model_failure_has_fixed_diagnostic():
    from evaluation.preflight import PreflightError, check_provider

    with pytest.raises(PreflightError) as exc:
        check_provider({}, generator_model="fixture/model", local_models=lambda _host: set())
    assert exc.value.status == "NOT_RUN"
    assert str(exc.value) == "required Ollama model unavailable"


def test_rerank_preserves_order_when_predict_fails(monkeypatch, caplog):
    from app.domains.retrieval import rerank

    class Unavailable:
        def rerank(self, *_args, **_kwargs):
            raise RuntimeError("fixture model prediction failed")

    monkeypatch.setattr(rerank, "get_reranker", lambda: Unavailable())
    result, status, _ = rerank.rerank_texts_with_status("fixture question", ["first", "second"], top_n=2)
    assert result == [(0, 0.0), (1, 0.0)] and status == rerank.RERANK_FALLBACK
    assert "RuntimeError" in caplog.text
    assert "fixture model prediction failed" not in caplog.text
