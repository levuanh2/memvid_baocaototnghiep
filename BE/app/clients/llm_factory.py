"""
LLM và embedding factory — LangChain (thay ai_provider / ollama_utils).

- get_llm(feature): một ChatModel theo kế hoạch migrate (Gemini > Groq > Ollama).
- ask_ai / summarize_*: giữ thứ tự PROVIDERS (fallback giữa provider như trước).
"""

from __future__ import annotations

import hashlib
import json
import re
import os
import threading
from collections import OrderedDict
from contextlib import contextmanager
from functools import wraps
from typing import Any, Iterator, Optional

import numpy as np

from shared.config import DEFAULT_LOCAL_MODEL
from langchain_core.embeddings import Embeddings as _LCEmbeddings

try:
    from shared.env_loader import load_project_env
    load_project_env(override=False)
except Exception:
    pass

PROVIDERS: list[str] = []

has_gemini = bool((os.getenv("GEMINI_API_KEY") or "").strip())
has_groq = bool((os.getenv("GROQ_API_KEY") or "").strip())
# Đọc thẳng env, KHÔNG gọi `fpt_api_key()`: khối này chạy lúc import, còn helper
# nằm dưới nên gọi lên là NameError.
has_fpt = bool((os.getenv("FPT_AI_API_KEY") or "").strip())
has_any_remote = has_gemini or has_groq or has_fpt

# FPT đứng TRƯỚC ollama: khi có key, đây là provider từ xa dùng cho production, còn
# ollama chỉ là fallback cục bộ. Không có key thì danh sách giữ nguyên như trước —
# thứ tự cũ (ollama, gemini, groq) không đổi một chữ.
if has_fpt:
    PROVIDERS.append("fpt")

if (os.getenv("OLLAMA_HOST") or "").strip() or (not has_any_remote):
    PROVIDERS.append("ollama")

if has_gemini:
    PROVIDERS.append("gemini")

if has_groq:
    PROVIDERS.append("groq")

# Task63: offline fake model for E2E and the Supabase test project (never production).
# E2E_FAKE_LLM=1 replaces EVERY provider, the gRPC gateway included, so the real graphs,
# ingest and repositories run with no network and no cost. It refuses to start beside a
# real provider key: an environment that can reach a paid model is not a test environment.
E2E_FAKE_LLM = (os.getenv("E2E_FAKE_LLM") or "").strip() == "1"
if E2E_FAKE_LLM:
    # Codex task63 recheck: refuse every remote inference path (direct keys, Cohere, a
    # remote reranker), and only inside the E2E harness, which sets E2E_PROCESS itself.
    # A leaked flag in a production env therefore stops the service instead of quietly
    # serving fake answers.
    _remote = has_any_remote or bool((os.getenv("COHERE_API_KEY") or "").strip())
    _rerank = (os.getenv("RERANK_BACKEND") or "").strip().lower()
    if _remote or _rerank in ("fpt", "cohere"):   # rerank.py's _REMOTE_BACKENDS
        raise RuntimeError("E2E_FAKE_LLM=1 next to a real provider key or a remote reranker; "
                           "refusing to start (unset the key or the flag)")
    if (os.getenv("E2E_PROCESS") or "").strip() != "run_e2e_server":
        raise RuntimeError("E2E_FAKE_LLM=1 outside scripts/run_e2e_server.py; refusing to start")
    # The marker is only text: also require the verified test database (Codex recheck2).
    from shared.e2e_guard import e2e_database_problems as _e2e_db_problems
    if _e2e_db_problems(os.environ):
        raise RuntimeError("E2E_FAKE_LLM=1 without a verified test database "
                           "(loopback *_test, or the hosted test project with its refs); refusing to start")
    PROVIDERS[:] = ["fake"]

print("Active providers:", PROVIDERS)

# Ollama num_predict / Groq max_tokens — thấp quá thì cắt giữa câu; mặc định 8192 cho trả lời dài.
_DEFAULT_LLM_OUT = int((os.getenv("LLM_MAX_TOKENS") or "8192").strip() or "8192")


# === llm-gateway chokepoint ===
# Khi LLM_GATEWAY_ADDR được set, mọi lệnh gọi LLM/embedding của monolith (và của
# mindmap-service) đi qua llm-gateway gRPC thay vì gọi trực tiếp. Khi KHÔNG set
# (mặc định, test, và CHÍNH process llm-gateway), giữ nguyên hành vi cũ — nên tiến
# trình gateway không tự gọi lại chính nó.
_GRPC_LLM_CACHE: dict = {}
_GRPC_EMB_CACHE: dict = {}
_provider_cache_lock = threading.RLock()


def _locked_provider_cache(method):
    @wraps(method)
    def locked(*args, **kwargs):
        with _provider_cache_lock:
            return method(*args, **kwargs)
    return locked


def _gateway_addr() -> str:
    return (os.getenv("LLM_GATEWAY_ADDR") or "").strip()


# === PR#4: in-process LLM concurrency cap ===
# Khi KHÔNG có llm-gateway (LLM_GATEWAY_ADDR unset — monolith-only), không có gì
# chặn N pipeline cùng dội generation lên một Ollama CPU. Cap tại chokepoint
# ask_ai (mọi batch pipeline + memory-tree + fallback đi qua đây; cache hit thì
# không). Cùng env với gateway: MAX_CONCURRENT_LLM_CALLS / LLM_QUEUE_WAIT_TIMEOUT_SECONDS.
# Quá hạn chờ → RuntimeError → rơi vào đúng error-path degraded sẵn có của caller.
# Nhánh gateway KHÔNG đi qua gate này (gateway tự cap ở server).
_inproc_gate_lock = threading.Lock()


def _inproc_enabled() -> bool:
    return (os.getenv("LLM_INPROCESS_CAP_ENABLED", "1") or "").strip().lower() in (
        "1", "true", "yes", "on",
    )


def _load_inproc_gate() -> tuple[threading.BoundedSemaphore, int, float]:
    try:
        max_calls = max(1, int((os.getenv("MAX_CONCURRENT_LLM_CALLS") or "").strip() or 2))
    except ValueError:
        max_calls = 2
    try:
        wait = max(0.0, float((os.getenv("LLM_QUEUE_WAIT_TIMEOUT_SECONDS") or "").strip() or 30.0))
    except ValueError:
        wait = 30.0
    return threading.BoundedSemaphore(max_calls), max_calls, wait


_inproc_semaphore, _INPROC_MAX, _INPROC_WAIT = _load_inproc_gate()


def configure_inproc_gate(max_calls: int | None = None, wait_timeout: float | None = None) -> None:
    """Rebuild in-process gate từ env (hook cho test/ops — không gọi per request)."""
    global _inproc_semaphore, _INPROC_MAX, _INPROC_WAIT
    if max_calls is not None:
        os.environ["MAX_CONCURRENT_LLM_CALLS"] = str(max_calls)
    if wait_timeout is not None:
        os.environ["LLM_QUEUE_WAIT_TIMEOUT_SECONDS"] = str(wait_timeout)
    with _inproc_gate_lock:
        _inproc_semaphore, _INPROC_MAX, _INPROC_WAIT = _load_inproc_gate()


def inproc_slots() -> int:
    """Số lời gọi LLM chạy song song được. Cổng tắt → coi như không giới hạn.

    Ai muốn chạy nhiều lời gọi song song (mindmap enrich chẳng hạn) phải hỏi con số
    này thay vì đoán: đẩy nhiều hơn số slot không nhanh hơn, chỉ làm bên thua xếp
    hàng rồi chết vì `LLM_QUEUE_WAIT_TIMEOUT_SECONDS`.
    """
    return 1024 if not _inproc_enabled() else _INPROC_MAX


@contextmanager
def _inproc_slot():
    """Một slot generation in-process (bounded wait). Tắt qua LLM_INPROCESS_CAP_ENABLED=0."""
    if not _inproc_enabled():
        yield
        return
    if not _inproc_semaphore.acquire(timeout=_INPROC_WAIT):
        raise RuntimeError(
            f"LLM busy (in-process): all {_INPROC_MAX} slots in use, waited {_INPROC_WAIT}s"
        )
    try:
        yield
    finally:
        _inproc_semaphore.release()


class _Slot:
    """One in-process generation slot, released exactly once.

    After a timeout the provider call keeps running in its thread (Python cannot stop
    it); `_invoke_chat` then hands this slot to that orphan, which releases it only when
    the call really ends. Otherwise N timeouts would become N concurrent model calls
    above MAX_CONCURRENT_LLM_CALLS (Codex task30)."""

    def __init__(self, sem: Any = None) -> None:
        self._sem = sem            # the semaphore actually acquired (gate may be rebuilt)
        self._lock = threading.Lock()
        self.handed_off = False

    @classmethod
    def take(cls, wait: float | None = None) -> "_Slot":
        if not _inproc_enabled():
            return cls(None)
        sem = _inproc_semaphore
        w = _INPROC_WAIT if wait is None else max(0.0, min(_INPROC_WAIT, wait))
        if not sem.acquire(timeout=w):
            raise RuntimeError(
                f"LLM busy (in-process): all {_INPROC_MAX} slots in use, waited {w:.1f}s")
        return cls(sem)

    def release(self) -> None:
        with self._lock:
            sem, self._sem = self._sem, None
        if sem is not None:
            sem.release()


@_locked_provider_cache
def _grpc_llm_provider(addr: str):
    p = _GRPC_LLM_CACHE.get(addr)
    if p is None:
        from app.clients.llm_client import GrpcLLMProvider
        p = GrpcLLMProvider(addr)
        _GRPC_LLM_CACHE[addr] = p
    return p


@_locked_provider_cache
def _grpc_embedding_provider(addr: str, name: str):
    key = (addr, name)
    p = _GRPC_EMB_CACHE.get(key)
    if p is None:
        from app.clients.llm_client import GrpcEmbeddingProvider
        p = GrpcEmbeddingProvider(addr, model_name=name)
        _GRPC_EMB_CACHE[key] = p
    return p


def _model_map(feature: str) -> str:
    # Default lấy từ shared.config.DEFAULT_LOCAL_MODEL — MỘT chỗ, xem giải thích ở đó.
    _chat = os.getenv("SLM_MODEL_CHAT", os.getenv("SLM_MODEL", DEFAULT_LOCAL_MODEL))
    return {
        "chat": _chat,
        "summary": os.getenv("SLM_MODEL_SUMMARY", DEFAULT_LOCAL_MODEL),
        "mindmap": os.getenv("MINDMAP_MODEL", DEFAULT_LOCAL_MODEL),
        # Ra đề bám ngữ liệu — cùng hạng model với summary/mindmap. Đổi model không
        # phải sửa code (NFR-05.3), chỉ đặt QUIZ_MODEL.
        "quiz": os.getenv("QUIZ_MODEL", os.getenv("SLM_MODEL_SUMMARY", DEFAULT_LOCAL_MODEL)),
    }.get(feature, _chat)


# Tác vụ factual/grounded → temperature thấp (tiến 0): bám sự thật, tái lập, giảm bịa.
# 'answer' = sinh đáp án RAG (cùng model chat nhưng cần factual). Chat hội thoại giữ
# LLM_TEMPERATURE để văn phong tự nhiên.
_FACTUAL_FEATURES = frozenset({"answer", "summary", "mindmap", "quiz", "grade", "classify", "extract"})


def _resolve_temperature(feature: str, options: dict | None = None) -> float:
    """Per-feature temperature. Ưu tiên options['temperature'] (override tường minh),
    sau đó factual→LLM_TEMPERATURE_FACTUAL (0), còn lại→LLM_TEMPERATURE (0.3)."""
    if options and "temperature" in options:
        return float(options["temperature"])
    if feature in _FACTUAL_FEATURES:
        return float(os.getenv("LLM_TEMPERATURE_FACTUAL", "0"))
    return float(os.getenv("LLM_TEMPERATURE", "0.3"))


def _invoke_chat(
    llm: Any,
    user: str,
    system_prompt: str | None,
    timeout: float | None = None,
    *,
    usage_context: Any = None,
    usage_attempt_id: str | None = None,
    provider: str | None = None,
    model: str | None = None,
    slot: "_Slot | None" = None,
) -> str:
    import time
    from langchain_core.messages import HumanMessage, SystemMessage
    from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout

    if system_prompt:
        msgs = [SystemMessage(content=system_prompt), HumanMessage(content=user)]
    else:
        msgs = [HumanMessage(content=user)]
    # ChatOllama mặc định stream=True — một số model (Qwen 3.x + think) có chunk content rỗng; stream=False lấy 1 response đầy đủ.

    def _call():
        return llm.invoke(msgs, stream=False)

    started = time.monotonic()
    if timeout is not None and timeout > 0:
        # Not `with ThreadPoolExecutor(...)`: its `__exit__` waits for the worker, so the
        # caller only got control back when the provider finished (forever for a stalled
        # Ollama). Give control back AT the deadline. Limit, stated plainly: Python cannot
        # stop that thread; the request already sent keeps running until the HTTP
        # client's own timeout (set by each builder) ends it, and the provider may still
        # finish and bill it.
        ex = ThreadPoolExecutor(max_workers=1, thread_name_prefix="llm-call")
        fut = ex.submit(_call)
        try:
            out = fut.result(timeout=timeout)
        except FuturesTimeout:
            if slot is not None:
                slot.handed_off = True   # the orphan owns the slot until it ends

            def _after_orphan(f: Any) -> None:
                try:
                    late = f.result() if not f.cancelled() and f.exception() is None else None
                    if late is not None and usage_context is not None:
                        # The provider finished (and billed) after we stopped waiting.
                        from app.domains.usage.accounting import record_provider_response
                        record_provider_response(
                            usage_context, late, attempt_id=f"{usage_attempt_id}:late",
                            provider=provider,
                            model=model or getattr(llm, "model", None)
                            or getattr(llm, "model_name", None),
                            usage_source="estimated" if provider == "ollama" else "provider",
                            latency_ms=int((time.monotonic() - started) * 1000),
                            metadata={"late_after_timeout": True})
                except Exception as exc:  # accounting must never break the orphan
                    # Best effort: if the caller already closed its usage reservation, the
                    # metering ledger refuses the late event. Log enough to reconcile by
                    # hand (Codex task30 re-check); a guaranteed late record needs a
                    # metering policy for terminal reservations (not in this PR).
                    print(f"[llm] late usage NOT recorded attempt={usage_attempt_id} "
                          f"provider={provider} err={type(exc).__name__}: {str(exc)[:160]}",
                          flush=True)
                finally:
                    if slot is not None:
                        slot.release()

            fut.add_done_callback(_after_orphan)
            raise TimeoutError(f"LLM call timed out after {timeout:.0f}s") from None
        finally:
            ex.shutdown(wait=False, cancel_futures=True)
    else:
        out = _call()
    if usage_context is not None:
        if not usage_attempt_id:
            raise ValueError("usage_attempt_id is required with usage_context")
        from app.domains.usage.accounting import record_provider_response
        record_provider_response(
            usage_context,
            out,
            attempt_id=usage_attempt_id,
            provider=provider,
            model=model or getattr(llm, "model", None) or getattr(llm, "model_name", None),
            usage_source="estimated" if provider == "ollama" else "provider",
            latency_ms=int((time.monotonic() - started) * 1000),
        )
    return lc_ai_message_text(out).strip()


def _ollama_reasoning_param() -> Any:
    """Map OLLAMA_REASONING / OLLAMA_THINK -> ChatOllama reasoning (think=...). Empty = để None (behavior model)."""
    raw = (os.getenv("OLLAMA_REASONING") or os.getenv("OLLAMA_THINK") or "").strip().lower()
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    return None


def _http_timeout(seconds: float) -> Any:
    """Connect at most 10 s (never more than the budget), read/write/pool = budget."""
    import httpx

    return httpx.Timeout(seconds, connect=min(10.0, seconds))


def _ollama_chat_llm(model: str | None, feature: str, options: dict | None, timeout: float | None = None) -> Any:
    from langchain_ollama import ChatOllama

    host = os.getenv("OLLAMA_HOST", "http://localhost:11434")
    m = model or _model_map(feature)
    kw: dict[str, Any] = {
        "model": m,
        "base_url": host,
        "temperature": _resolve_temperature(feature, options),
        "num_predict": _DEFAULT_LLM_OUT,
        "num_ctx": int(os.getenv("LLM_CTX_SIZE", "4096")),
        "reasoning": _ollama_reasoning_param(),
    }
    if options:
        if "num_predict" in options:
            kw["num_predict"] = int(options["num_predict"])
        if "num_ctx" in options:
            kw["num_ctx"] = int(options["num_ctx"])
    
    # The HTTP timeout must reach the httpx client: `ChatOllama(timeout=...)` is NOT a
    # field in langchain-ollama 0.3.x and was silently ignored (the client kept
    # `Timeout(None)`: a stalled Ollama hung forever). `client_kwargs` is what the
    # adapter passes to `ollama.Client` (Codex task28, 2026-11-17).
    if timeout is not None and timeout > 0:
        kw["client_kwargs"] = {"timeout": _http_timeout(timeout)}

    return ChatOllama(**kw)


# ── FPT AI Marketplace ─────────────────────────────────────────────────────
from shared.interfaces import errors as _loi

FPT_DEFAULT_BASE_URL = "https://mkp-api.fptcloud.com/v1"
FPT_DEFAULT_CHAT_MODEL = "gpt-oss-120b"

# Embedding qua FPT là OPT-IN: phải đặt TÊN MODEL tường minh, có mỗi khoá thì
# chưa đủ. Lý do: đổi model embedding làm index FAISS đang có trở nên vô nghĩa,
# nên nó không được xảy ra như một tác dụng phụ của việc bật chat.
FPT_DEFAULT_EMBEDDING_MODEL = ""


def fpt_api_key() -> str:
    """Khoá FPT, rỗng nghĩa là chưa cấu hình. Điểm đọc DUY NHẤT cho cả chat, rerank,
    vision và embedding — bốn năng lực dùng chung một tài khoản, nên cũng dùng chung
    một biến. Không log, không đưa vào thông báo lỗi."""
    return (os.getenv("FPT_AI_API_KEY") or "").strip()


def fpt_base_url() -> str:
    """Gốc URL FPT, đã bỏ dấu `/` cuối để nối path an toàn."""
    return (os.getenv("FPT_AI_BASE_URL") or FPT_DEFAULT_BASE_URL).strip().rstrip("/")


def fpt_headers() -> dict:
    """Header cho mọi lời gọi FPT. Đây là chỗ DUY NHẤT khoá được ghép vào request."""
    return {"Content-Type": "application/json",
            "Authorization": f"Bearer {fpt_api_key()}"}


class _FptChatResponse:
    """Chỉ mang `.content` — đủ cho `lc_ai_message_text` đọc."""

    __slots__ = ("content", "usage_metadata", "response_metadata")

    def __init__(self, content: str, usage: dict | None = None) -> None:
        self.content = content
        self.usage_metadata = usage or {}
        self.response_metadata = {"usage": self.usage_metadata} if usage else {}


class _FptChatLLM:
    """Client tối thiểu cho FPT AI Marketplace, mang hình dạng của một chat model
    LangChain (`.invoke(messages, stream=False)`) để dùng LẠI `_invoke_chat` — không
    dựng thêm một đường gọi LLM thứ hai song song với ba provider hiện có.

    Dùng `requests` (đã có trong requirements), KHÔNG thêm dependency mới.

    Hình dạng response KHÔNG cố định. Tài liệu marketplace mô tả bản bọc trong `data`
    (`body["data"]["choices"][0]["message"]["content"]`), nhưng đo thật 2026-09-03 với
    `gpt-oss-120b` thì endpoint trả thẳng hình dạng OpenAI phẳng (`body["choices"]`),
    không có `data`. Cược vào một bản là hỏng nửa số model, nên đọc cả hai.

    Không đưa API key vào bất kỳ thông báo lỗi nào — chỉ status và một đoạn thân
    response đã cắt ngắn.
    """

    def __init__(self, *, api_key: str, base_url: str, model: str,
                 temperature: float, max_tokens: int, timeout: float) -> None:
        self._api_key = api_key
        self._url = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout

    def _headers(self) -> dict:
        """Chỗ DUY NHẤT khoá được ghép vào request của client này."""
        return {"Content-Type": "application/json",
                "Authorization": f"Bearer {self._api_key}"}

    @staticmethod
    def _vai(message: Any) -> str:
        """LangChain đặt tên loại là system/human/ai; FPT dùng từ vựng OpenAI."""
        loai = getattr(message, "type", "") or ""
        return {"system": "system", "human": "user", "ai": "assistant"}.get(loai, "user")

    def _dung_messages(self, messages: Any) -> list:
        """Chấp nhận cả danh sách message LangChain lẫn MỘT chuỗi trần.

        `llm_cache._judge_same_intent` gọi `get_llm('chat').invoke(prompt_str)` —
        LangChain nhận chuỗi, còn vòng lặp `for m in messages` thì duyệt TỪNG KÝ TỰ
        và dựng một request vài nghìn message rỗng. Không lỗi nào nổ ra, chỉ là câu
        trả lời vô nghĩa."""
        if isinstance(messages, str):
            return [{"role": "user", "content": messages}]
        return [{"role": self._vai(m),
                 "content": lc_message_content_text(getattr(m, "content", m))}
                for m in messages]

    def invoke(self, messages: Any, stream: bool = False) -> _FptChatResponse:
        """`stream` nhận vào cho khớp chữ ký của `_invoke_chat` nhưng bị bỏ qua ở đây:
        lời gọi này luôn là completion đồng bộ. Muốn stream thì dùng `.stream()`,
        đúng như LangChain phân đôi hai đường."""
        import requests

        payload = {
            "model": self.model,
            "messages": self._dung_messages(messages),
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "stream": False,
        }
        try:
            r = requests.post(
                self._url,
                headers=self._headers(),
                json=payload,
                # (connect, read): a dead host fails in <= 10 s instead of the whole
                # budget. `read` is per socket read, not a total: the caller's deadline
                # is enforced by `_invoke_chat`.
                timeout=(min(10.0, self.timeout), self.timeout),
            )
        except Exception as exc:
            # `exc` của requests không chứa header, nhưng vẫn chỉ lấy tên lớp + URL
            # để chắc chắn không có gì từ Authorization lọt ra log.
            raise RuntimeError(
                f"FPT request failed: {type(exc).__name__} khi gọi {self._url}") from None

        if r.status_code >= 400:
            raise RuntimeError(
                f"FPT HTTP {r.status_code}: {r.text[:200]}")

        try:
            body = r.json()
        except ValueError:
            raise RuntimeError(
                f"FPT trả về thân không phải JSON: {r.text[:200]}") from None

        # FPT gói mã lỗi nghiệp vụ TRONG thân, kèm HTTP 200. Không kiểm thì một
        # {"code": 500, "data": null} sẽ đi tiếp và vỡ ở bước bóc `data`.
        ma = body.get("code")
        if ma is not None and int(ma) >= 400:
            raise RuntimeError(
                f"FPT API error code={ma}: {str(body.get('message'))[:200]}")

        # FPT trả HAI hình dạng tuỳ endpoint/model. Tài liệu marketplace mô tả bản có
        # wrapper `data`, nhưng `gpt-oss-120b` (đo thật 2026-09-03) trả thẳng hình dạng
        # OpenAI phẳng, không có `data`. Nhận cả hai thay vì cược vào một bản.
        goi = body.get("data")
        loi = goi if isinstance(goi, dict) else body
        choices = loi.get("choices")
        if not isinstance(choices, list) or not choices:
            raise RuntimeError(
                f"FPT thiếu `choices` (đã thử cả `data.choices` lẫn `choices`): "
                f"{str(body)[:200]}")
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        if not isinstance(message, dict) or "content" not in message:
            raise RuntimeError(
                f"FPT thiếu `choices[0].message.content`: {str(body)[:200]}")

        raw_usage = loi.get("usage") if isinstance(loi.get("usage"), dict) else None
        usage = None
        if raw_usage:
            usage = {
                "input_tokens": int(raw_usage.get("prompt_tokens", raw_usage.get("input_tokens", 0)) or 0),
                "output_tokens": int(raw_usage.get("completion_tokens", raw_usage.get("output_tokens", 0)) or 0),
                "total_tokens": int(raw_usage.get("total_tokens", 0) or 0),
            }
        return _FptChatResponse(lc_message_content_text(message.get("content")), usage)


    def stream(self, messages: Any, **_kw: Any) -> Any:
        """SSE theo lối OpenAI: mỗi dòng `data: {...}` mang một `choices[0].delta`,
        kết thúc bằng `data: [DONE]`.

        CHỈ lấy `delta.content`. `gpt-oss-120b` còn phát `delta.reasoning_content` —
        đo thật 2026-09-04: với `max_tokens` nhỏ thì TOÀN BỘ ngân sách rơi vào
        reasoning và `content` không bao giờ xuất hiện. Trộn hai trường lại thì phần
        suy luận tiếng Anh chảy thẳng vào câu trả lời người dùng đọc.

        Không đặt `reasoning_content` vào `additional_kwargs`: `lc_ai_chunk_text` sẽ
        lấy nó khi `content` rỗng — đúng hành vi cần cho Ollama think, nhưng ở đây là
        đường rò."""
        import json as _json

        import requests

        payload = {
            "model": self.model,
            "messages": self._dung_messages(messages),
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "stream": True,
        }
        try:
            r = requests.post(self._url, headers=self._headers(), json=payload,
                              timeout=(min(10.0, self.timeout), self.timeout), stream=True)
        except Exception as exc:
            raise RuntimeError(
                f"FPT stream request failed: {type(exc).__name__}") from None
        if r.status_code >= 400:
            raise RuntimeError(f"FPT stream HTTP {r.status_code}: {r.text[:200]}")

        # BẮT BUỘC. FPT trả `content-type: text/event-stream` KHÔNG kèm charset, nên
        # requests áp mặc định ISO-8859-1 của HTTP và `decode_unicode=True` sẽ giải mã
        # byte UTF-8 bằng latin-1: "Quang hợp" thành "Quang há»£p". Đường non-stream
        # không dính vì `r.json()` tự giải mã UTF-8 — nên lỗi này chỉ hiện ở stream, và
        # hiện dưới dạng chữ vẫn chạy nhưng mất sạch dấu.
        r.encoding = "utf-8"

        for line in r.iter_lines(decode_unicode=True):
            if not line:
                continue
            if not line.startswith("data:"):
                continue
            data = line[len("data:"):].strip()
            if data == "[DONE]":
                return
            try:
                goi = _json.loads(data)
            except ValueError:
                # Một dòng hỏng không đáng huỷ cả câu trả lời đang chảy dở.
                continue
            choices = goi.get("choices") or []
            if not choices:
                continue
            delta = choices[0].get("delta") or {}
            phan = lc_message_content_text(delta.get("content"))
            if phan:
                yield _FptChatResponse(phan)


def _fpt_chat_llm(feature: str = "chat", options: dict | None = None,
                  timeout: float | None = None) -> Any:
    api_key = fpt_api_key()
    if not api_key:
        raise RuntimeError("Missing FPT_AI_API_KEY for FPT provider.")
    base_url = fpt_base_url()
    model = (os.getenv("FPT_AI_CHAT_MODEL") or FPT_DEFAULT_CHAT_MODEL).strip()

    max_tokens = _DEFAULT_LLM_OUT
    if options:
        # `num_predict` là từ vựng của Ollama; caller (mindmap) đã dùng nó để hạ trần
        # output, nên tôn trọng cả hai tên thay vì bắt caller biết provider nào đang chạy.
        for khoa in ("max_tokens", "num_predict"):
            if khoa in options:
                max_tokens = int(options[khoa])
                break

    # Không dựng hệ timeout mới: lấy timeout của lời gọi, thiếu thì dùng đúng
    # `AI_TIMEOUT_SEC` mà phần còn lại của ứng dụng đã dùng.
    giay = timeout if (timeout is not None and timeout > 0) else float(
        os.getenv("AI_TIMEOUT_SEC", "180"))

    return _FptChatLLM(
        api_key=api_key,
        base_url=base_url,
        model=model,
        temperature=_resolve_temperature(feature, options),
        max_tokens=max_tokens,
        timeout=giay,
    )


def _gemini_chat_llm(feature: str = "chat", options: dict | None = None, *,
                     timeout: float | None = None) -> Any:
    """`timeout` given: the SDK gets it and makes ONE attempt (its default is 6 attempts,
    each with a 600 s GAPIC deadline, all inside our call). No timeout: SDK defaults."""
    from langchain_google_genai import ChatGoogleGenerativeAI

    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not api_key:
        raise RuntimeError("Missing GEMINI_API_KEY for Gemini provider.")
    model = os.getenv("GEMINI_CHAT_MODEL", "gemini-2.5-flash")
    max_out = _DEFAULT_LLM_OUT
    temp = _resolve_temperature(feature, options)
    bounded = ({"timeout": timeout, "max_retries": 1}
               if timeout is not None and timeout > 0 else {})
    try:
        return ChatGoogleGenerativeAI(
            model=model,
            api_key=api_key,
            temperature=temp,
            max_output_tokens=max_out,
            **bounded,
        )
    except TypeError:
        return ChatGoogleGenerativeAI(model=model, api_key=api_key, temperature=temp,
                                      **bounded)


def _groq_chat_llm(feature: str = "chat", options: dict | None = None, *,
                   timeout: float | None = None) -> Any:
    """`timeout` given: the SDK gets it and does not retry (default: 2 retries, each
    with a 60 s read timeout, inside our call). No timeout: SDK defaults."""
    from langchain_groq import ChatGroq

    api_key = (os.getenv("GROQ_API_KEY") or "").strip()
    if not api_key:
        raise RuntimeError("Missing GROQ_API_KEY for Groq provider.")
    model = os.getenv("GROQ_CHAT_MODEL", "llama-3.3-70b-versatile")
    bounded = ({"timeout": timeout, "max_retries": 0}
               if timeout is not None and timeout > 0 else {})
    return ChatGroq(
        model=model,
        api_key=api_key,
        temperature=_resolve_temperature(feature, options),
        max_tokens=_DEFAULT_LLM_OUT,
        **bounded,
    )


def lc_message_content_text(content: Any) -> str:
    """Chuẩn hoá message.content (str | list blocks | None) thành một chuỗi — stream/invoke LC đôi khi trả list."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                t = block.get("text") or block.get("content")
                if isinstance(t, str):
                    parts.append(t)
            else:
                tx = getattr(block, "text", None)
                if isinstance(tx, str):
                    parts.append(tx)
        return "".join(parts)
    return str(content)


def lc_ai_message_text(message: Any) -> str:
    """Lấy text hiển thị từ AIMessage — kể cả reasoning_content/thinking nếu content rỗng (Ollama think)."""
    base = lc_message_content_text(getattr(message, "content", None))
    if base.strip():
        return base
    ak = getattr(message, "additional_kwargs", None) or {}
    for key in ("reasoning_content", "thinking"):
        v = ak.get(key)
        if isinstance(v, str) and v.strip():
            return v
    return base


def lc_ai_chunk_text(chunk: Any) -> str:
    """Tương tự lc_ai_message_text cho chunk khi stream."""
    base = lc_message_content_text(getattr(chunk, "content", None))
    if base.strip():
        return base
    ak = getattr(chunk, "additional_kwargs", None) or {}
    for key in ("reasoning_content", "thinking"):
        v = ak.get(key)
        if isinstance(v, str) and v.strip():
            return v
    return base


def stream_chat_tokens(llm: Any, messages: list) -> Iterator[str]:
    """Yield nội dung token/chunk từ LangChain chat model (.stream)."""
    for chunk in llm.stream(messages):
        piece = lc_ai_chunk_text(chunk)
        if piece:
            yield piece


class _MeteredChatModel:
    """Explicit per-operation wrapper; no global or thread-local usage state."""

    def __init__(self, llm: Any, context: Any, attempt_id: str, provider: str) -> None:
        self._llm = llm
        self._context = context
        self._attempt_id = attempt_id
        self._provider = provider

    def __getattr__(self, name: str) -> Any:
        return getattr(self._llm, name)

    def _record(
        self, response: Any, *, latency_ms: int | None = None,
        status: str = "committed",
    ) -> None:
        from app.domains.usage.accounting import record_provider_response
        record_provider_response(
            self._context,
            response,
            attempt_id=self._attempt_id,
            provider=self._provider,
            model=(getattr(self._llm, "model", None)
                   or getattr(self._llm, "model_name", None)),
            usage_source="estimated" if self._provider == "ollama" else "provider",
            status=status,
            latency_ms=latency_ms,
        )

    def invoke(self, *args: Any, **kwargs: Any) -> Any:
        import time
        started = time.monotonic()
        response = self._llm.invoke(*args, **kwargs)
        self._record(response, latency_ms=int((time.monotonic() - started) * 1000))
        return response

    def stream(self, *args: Any, **kwargs: Any) -> Any:
        import time
        from app.domains.usage.accounting import raw_provider_usage

        started = time.monotonic()
        latest_usage_chunk = None
        try:
            for chunk in self._llm.stream(*args, **kwargs):
                # Some providers emit cumulative counters more than once. Keep
                # the latest evidence and write one idempotent event only after
                # normal exhaustion; otherwise an early cumulative chunk would
                # permanently win over the final official usage chunk.
                if raw_provider_usage(chunk):
                    latest_usage_chunk = chunk
                yield chunk
        except BaseException:
            if latest_usage_chunk is not None:
                self._record(
                    latest_usage_chunk,
                    status="partial",
                    latency_ms=int((time.monotonic() - started) * 1000),
                )
            raise
        else:
            if latest_usage_chunk is not None:
                self._record(
                    latest_usage_chunk,
                    latency_ms=int((time.monotonic() - started) * 1000),
                )


def get_llm(
    feature: str = "chat",
    *,
    usage_context: Any = None,
    usage_attempt_id: str | None = None,
) -> Any:
    """Chat model cho các chain gọi `.invoke()`/`.stream()` trực tiếp.

    Trước đây hàm này hardcode Ollama. Trên production `OLLAMA_HOST` rỗng, nên NĂM
    đường đi qua đây đều trỏ vào hư không: bộ sinh câu trả lời RAG
    (`summary.qa_chain`, cả bản đồng bộ lẫn bản stream), viết lại truy vấn
    (`retrieval.query_rewrite`), phân giải câu hỏi nối tiếp (`conversation.rewrite`),
    judge của cache ngữ nghĩa, và `RERANK_BACKEND=llm`. Quiz vẫn chạy vì nó dùng
    `ask_ai`, còn `/query` thì không — cùng một ứng dụng, hai kết cục.

    Giờ đi theo ĐÚNG thứ tự `PROVIDERS` mà `ask_ai` dùng, nên chỉ có MỘT nơi trả lời
    câu hỏi 'provider nào'. Không có khoá từ xa nào thì `PROVIDERS` vẫn là
    `['ollama']` và hàm này trả về đúng thứ nó vẫn trả về.

    Chỉ bỏ qua provider nào DỰNG hỏng (thường là thiếu khoá) — lỗi lúc gọi vẫn ném
    lên như trước, không thêm tầng fallback lúc invoke. `ask_ai` đã giữ vai trò đó
    cho mọi tác vụ sinh nội dung nặng; dựng thêm một vòng fallback thứ hai ở đây là
    hai luật cùng nói về một chuyện.
    """
    if E2E_FAKE_LLM:
        return FakeChatModel()
    loi: Exception | None = None
    if usage_context is not None and not usage_attempt_id:
        raise ValueError("usage_attempt_id is required with usage_context")
    for provider in PROVIDERS:
        try:
            if provider == "fpt":
                llm = _fpt_chat_llm(feature, None)
                return (_MeteredChatModel(llm, usage_context, usage_attempt_id, provider)
                        if usage_context is not None else llm)
            if provider == "gemini":
                llm = _gemini_chat_llm(feature, None)
                return (_MeteredChatModel(llm, usage_context, usage_attempt_id, provider)
                        if usage_context is not None else llm)
            if provider == "groq":
                llm = _groq_chat_llm(feature, None)
                return (_MeteredChatModel(llm, usage_context, usage_attempt_id, provider)
                        if usage_context is not None else llm)
            if provider == "ollama":
                llm = _ollama_chat_llm(None, feature, None)
                return (_MeteredChatModel(llm, usage_context, usage_attempt_id, provider)
                        if usage_context is not None else llm)
        except Exception as exc:  # noqa: BLE001 — thiếu khoá thì thử provider kế
            loi = exc
            continue
    raise RuntimeError(
        f"Khong dung duoc chat model tu PROVIDERS={PROVIDERS}: {loi}"
        if PROVIDERS else
        "No AI provider configured. Set OLLAMA_HOST for local Ollama, or set "
        "FPT_AI_API_KEY/GEMINI_API_KEY/GROQ_API_KEY."
    )


_emb_instance: Any = None
_emb_bound_name: str | None = None


def _late_chunking_enabled() -> bool:
    """Late chunking bật? (env LATE_CHUNKING, mặc định ON). Đọc env trực tiếp để không
    phụ thuộc thứ tự reload settings trong test."""
    return (os.getenv("LATE_CHUNKING", "1") or "").strip().lower() in ("1", "true", "yes", "on")


class LateChunkEmbeddings(_LCEmbeddings):
    """langchain Embeddings dùng encoder mean-pool (late chunking) cho query-time.
    PHẢI cùng pooling với vector chunk đã index → cosine query↔chunk có nghĩa.
    PHẢI subclass Embeddings: LC FAISS isinstance-check, không thì bị coi là callable."""

    def __init__(self, encoder: Any) -> None:
        self._enc = encoder

    def embed_query(self, text: str) -> list[float]:
        return np.asarray(self._enc.embed_query(text), dtype=np.float32).reshape(-1).tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        arr = np.atleast_2d(np.asarray(self._enc.encode(list(texts), convert_to_numpy=True), dtype=np.float32))
        return [row.tolist() for row in arr]


def fpt_embedding_model() -> str:
    """Tên model embedding FPT, rỗng = không bật."""
    return (os.getenv("FPT_AI_EMBEDDING_MODEL") or FPT_DEFAULT_EMBEDDING_MODEL).strip()


def fpt_embedding_enabled() -> bool:
    """Cần CẢ khoá lẫn tên model. Xem chú thích ở `FPT_DEFAULT_EMBEDDING_MODEL`."""
    return bool(fpt_api_key()) and bool(fpt_embedding_model())


class FptEmbeddings(_LCEmbeddings):
    """Embedding qua `/embeddings` của FPT AI Marketplace (hình dạng OpenAI).

    Đo thật 2026-09-04: `Vietnamese_Embedding` (fine-tune từ BGE-M3, ctx 8000) và
    `multilingual-e5-large` đều trả 1024 chiều, thân
    `{"data": [{"embedding": [...], "index": n}]}`.

    KHÔNG làm được late chunking. Late chunking cần hidden state ở MỨC TOKEN để
    mean-pool theo span; API chỉ trả vector đã pool sẵn. Nên chiến lược của
    provider này là `api_pooled`, khác hẳn `mean_late` của encoder cục bộ — và
    đó là lý do danh tính index phải ghi cả chiến lược, không chỉ số chiều.

    PHẢI subclass Embeddings: LC FAISS isinstance-check.
    """

    def __init__(self, model: str, *, timeout: float | None = None,
                 batch_size: int = 32) -> None:
        self.model_name = model
        self._timeout = timeout or float(os.getenv("FPT_AI_EMBED_TIMEOUT_SEC", "60"))
        self._batch = max(1, int(os.getenv("EMBED_BATCH_SIZE", str(batch_size))))

    @staticmethod
    def _cho_bao_lau(resp: Any, lan: int, tran: float) -> float:
        """Giây cần chờ trước lần thử lại. Ưu tiên `Retry-After` của server."""
        thu = ""
        try:
            thu = (resp.headers or {}).get("Retry-After", "") if resp is not None else ""
        except Exception:
            thu = ""
        try:
            if str(thu).strip():
                return min(float(str(thu).strip()), tran)
        except ValueError:
            pass
        return min(2.0 ** lan, tran)          # 1, 2, 4, 8… giây

    def _goi_mot_lan(self, texts: list[str]) -> Any:
        import requests

        return requests.post(fpt_base_url() + "/embeddings", headers=fpt_headers(),
                             json={"model": self.model_name, "input": texts},
                             timeout=self._timeout)

    def _goi(self, texts: list[str], *, usage_context=None,
             usage_attempt_id: str | None = None) -> list[list[float]]:
        """Gọi `/embeddings`, thử lại khi bị giới hạn tần suất hoặc server lỗi tạm.

        Vì sao cần retry ở ĐÂY chứ không để caller lo: dựng lại index là vài nghìn
        chunk chia thành hàng trăm lô. Một lượt 429 giữa chừng làm hỏng cả lượt dựng,
        và mỗi lần chạy lại là trả tiền lại từ đầu cho những lô đã xong.

        CHỈ thử lại 429 và 5xx — hai loại nói "thử lại đi". 4xx khác (400 sai payload,
        401 sai khoá, 404 sai tên model) thử lại bao nhiêu lần cũng thế, chỉ tốn thêm
        thời gian trước khi báo đúng lỗi đó.

        Tôn trọng `Retry-After` khi server có gửi; không thì lùi theo luỹ thừa 2, chặn
        trên bằng `FPT_AI_EMBED_RETRY_MAX_WAIT` để không treo vô hạn.
        """
        import time

        so_lan = max(0, int(os.getenv("FPT_AI_EMBED_RETRIES", "3")))
        tran_cho = float(os.getenv("FPT_AI_EMBED_RETRY_MAX_WAIT", "30"))
        r = None
        for lan in range(so_lan + 1):
            try:
                r = self._goi_mot_lan(texts)
            except Exception as exc:
                if lan >= so_lan:
                    # Không gọi tới nơi: hết thời gian chờ, đứt kết nối, DNS hỏng.
                    # KHÔNG kèm chuỗi lỗi gốc — nó có thể mang URL kèm tham số.
                    raise _loi.EmbeddingProviderUnavailable(
                        f"không gọi được dịch vụ embedding: {type(exc).__name__}") from None
                time.sleep(self._cho_bao_lau(None, lan, tran_cho))
                continue
            if r.status_code == 429 or r.status_code >= 500:
                if lan >= so_lan:
                    break
                time.sleep(self._cho_bao_lau(r, lan, tran_cho))
                continue
            break

        # Dịch mã HTTP sang lỗi NGỮ NGHĨA. Trước đây chỗ này ném `RuntimeError` với
        # thông điệp chứa chữ "embeddings", và `query_graph` dò chuỗi đó rồi kết luận
        # "chỉ mục không tương thích" — một lỗi 401 bị báo thành lỗi index, đẩy người
        # đọc đi dựng lại một index lành lặn (.playbook 2026-09-05).
        if r.status_code in (401, 403):
            # CỐ Ý không kèm `r.text`: thân phản hồi của tầng xác thực là chỗ dễ lọt
            # thông tin nhạy cảm nhất. Mã trạng thái đã đủ để chẩn đoán.
            raise _loi.EmbeddingProviderAuthFailed(
                f"dịch vụ embedding từ chối xác thực (HTTP {r.status_code})")
        if r.status_code == 429 or r.status_code >= 500:
            # Còn tới đây nghĩa là đã thử lại hết lượt ở vòng trên mà vẫn vậy.
            raise _loi.EmbeddingProviderUnavailable(
                f"dịch vụ embedding chưa sẵn sàng (HTTP {r.status_code})")
        if r.status_code >= 400:
            raise _loi.EmbeddingRequestFailed(
                f"FPT embeddings HTTP {r.status_code}: {r.text[:200]}")
        try:
            body = r.json()
        except ValueError:
            raise _loi.EmbeddingRequestFailed(
                f"FPT embeddings thân không phải JSON: {r.text[:200]}") from None
        muc = body.get("data")
        if not isinstance(muc, list) or len(muc) != len(texts):
            raise _loi.EmbeddingRequestFailed(
                f"FPT embeddings trả {len(muc) if isinstance(muc, list) else '?'} vector "
                f"cho {len(texts)} đầu vào: {str(body)[:200]}")
        # `index` cho biết vector nào ứng với đầu vào nào. Giả định thứ tự giữ
        # nguyên là cách lặng lẽ gán nhầm vector cho chunk.
        theo_idx: dict[int, list[float]] = {}
        for it in muc:
            if not isinstance(it, dict) or not isinstance(it.get("embedding"), list):
                raise _loi.EmbeddingRequestFailed(
                    f"FPT embeddings phần tử thiếu `embedding`: {str(it)[:120]}")
            theo_idx[int(it.get("index", len(theo_idx)))] = [float(x) for x in it["embedding"]]
        if sorted(theo_idx) != list(range(len(texts))):
            raise _loi.EmbeddingRequestFailed(
                f"FPT embeddings thiếu/lệch `index`: {sorted(theo_idx)[:10]}")
        if usage_context is not None and usage_attempt_id and isinstance(body.get("usage"), dict):
            from app.domains.usage import commit_reservation, normalize_provider_usage
            commit_reservation(
                usage_context.reservation_id,
                attempt_id=usage_attempt_id,
                close_reservation=False,
                provider="fpt", model=self.model_name,
                usage_source="provider", status="committed",
                **normalize_provider_usage(body["usage"], kind="embedding"),
            )
        return [theo_idx[i] for i in range(len(texts))]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        ra: list[list[float]] = []
        for i in range(0, len(texts), self._batch):
            ra.extend(self._goi(list(texts[i:i + self._batch])))
        return ra

    def embed_query(self, text: str) -> list[float]:
        return self._goi([text])[0]

    def embed_documents_metered(self, texts: list[str], *, usage_context,
                                attempt_prefix: str) -> list[list[float]]:
        """Explicit upload/rebuild path; never relies on thread-local context."""
        result: list[list[float]] = []
        for i in range(0, len(texts), self._batch):
            result.extend(self._goi(
                list(texts[i:i + self._batch]),
                usage_context=usage_context,
                usage_attempt_id=f"{attempt_prefix}:batch-{i // self._batch + 1}",
            ))
        return result


@_locked_provider_cache
def get_embeddings() -> Any:
    """
    Lazy singleton embeddings.
    - SKIP_MODEL_LOAD=1 → FakeEmbeddings.
    - Late chunking ON (mặc định) → LateChunkEmbeddings (mean-pool, cùng encoder với ingest).
    - Tắt → HuggingFaceEmbeddings (CLS) như cũ.
    """
    global _emb_instance, _emb_bound_name

    from langchain_core.embeddings import Embeddings

    # Trước cả `SKIP_MODEL_LOAD`: cờ đó nghĩa là 'đừng nạp weight vào tiến trình
    # này', mà provider từ xa không nạp gì. Production chạy cờ đó, nên nếu để nó
    # chặn thì FPT embedding không bao giờ có tác dụng ở đúng nơi cần.
    if fpt_embedding_enabled():
        bound = f"fpt:{fpt_embedding_model()}"
        if _emb_instance is not None and _emb_bound_name == bound:
            return _emb_instance
        _emb_instance = FptEmbeddings(fpt_embedding_model())
        _emb_bound_name = bound
        return _emb_instance

    if os.getenv("SKIP_MODEL_LOAD") == "1":
        from langchain_core.embeddings.fake import FakeEmbeddings

        return FakeEmbeddings(size=384)

    if _late_chunking_enabled():
        from app.domains.ingest.late_chunk import get_late_chunk_encoder

        # KHÔNG fallback all-MiniLM (max 512 → vỡ late chunking): để encoder áp default
        # bge-m3 khi EMBEDDING_MODEL_NAME chưa set. Bind theo tên model đã resolve để
        # get_embeddings/get_embedding_model dùng CÙNG encoder.
        enc = get_late_chunk_encoder(os.getenv("EMBEDDING_MODEL_NAME") or None)
        bound = f"late:{enc.model_name}"
        if _emb_instance is not None and _emb_bound_name == bound:
            return _emb_instance
        _emb_instance = LateChunkEmbeddings(enc)
        _emb_bound_name = bound
        return _emb_instance

    model_name = os.getenv("EMBEDDING_MODEL_NAME", "sentence-transformers/all-MiniLM-L6-v2")
    if _emb_instance is not None and _emb_bound_name == model_name:
        return _emb_instance

    from langchain_huggingface import HuggingFaceEmbeddings

    # `use_safetensors=True` là BẮT BUỘC, không phải tối ưu.
    #
    # `transformers` mới từ chối `torch.load` mọi checkpoint `.bin` khi torch < 2.6
    # (CVE-2025-32434) và ném thẳng ValueError. bge-m3 có CẢ HAI định dạng trong
    # kho, nhưng sentence-transformers chọn `.bin` nên nạp là chết. Đường ingest
    # của app không lộ ra lỗi này vì late chunking dùng loader riêng — chỉ những
    # nhánh đi qua get_embeddings() với LATE_CHUNKING=0 mới dính, và đó đúng là
    # cách bộ dựng index ablation (R0/R1) chạy.
    from shared.device import torch_device, use_safetensors_flag

    # Default True. Only the eval env (EVAL_ALLOW_BIN_WEIGHTS=1, torch >= 2.6) relaxes it.
    _emb_instance = HuggingFaceEmbeddings(
        model_name=model_name,
        model_kwargs={"device": torch_device(), "model_kwargs": {"use_safetensors": use_safetensors_flag()}},
        encode_kwargs={"normalize_embeddings": True, "batch_size": 32},
    )
    _emb_bound_name = model_name
    assert isinstance(_emb_instance, Embeddings)
    return _emb_instance


def embedding_identity() -> dict:
    """Danh tính của KHÔNG GIAN VECTOR đang dùng — thứ mà index phải khớp.

    Số chiều KHÔNG đủ để nhận diện. `BAAI/bge-m3` và `Vietnamese_Embedding` (bản
    fine-tune từ chính nó) đều 1024 chiều, nên hàng rào chỉ so chiều sẽ cho nạp
    một index dựng bằng model này rồi truy vấn bằng model kia: không lỗi nào nổ
    ra, chỉ là kết quả truy hồi thành rác.

    `strategy` cũng phải nằm trong danh tính: cùng một model bge-m3 nhưng pool
    theo `mean_late` và pool theo `encode` cho hai không gian khác nhau — đã có
    một buổi debug về đúng chuyện đó (.playbook 2026-09-01).
    """
    if fpt_embedding_enabled():
        return {"embedding_provider": "fpt",
                "embedding_model_name": fpt_embedding_model(),
                "embedding_strategy": "api_pooled"}
    if os.getenv("SKIP_MODEL_LOAD") == "1":
        return {"embedding_provider": "fake",
                "embedding_model_name": "FakeEmbeddings",
                "embedding_strategy": "fake"}
    if _late_chunking_enabled():
        from app.domains.ingest.late_chunk import get_late_chunk_encoder

        ten = get_late_chunk_encoder(os.getenv("EMBEDDING_MODEL_NAME") or None).model_name
        return {"embedding_provider": "local",
                "embedding_model_name": ten,
                "embedding_strategy": "mean_late"}
    return {"embedding_provider": "local",
            "embedding_model_name": os.getenv("EMBEDDING_MODEL_NAME",
                                              DEFAULT_EMBEDDING_MODEL_NAME),
            "embedding_strategy": "encode"}


_EMB_QUERY_VEC_CACHE: OrderedDict[str, np.ndarray] = OrderedDict()
QUERY_EMBED_CACHE_MAX = int(os.getenv("QUERY_EMBED_CACHE_MAX", "512"))


@_locked_provider_cache
def clear_embeddings_cache() -> None:
    global _emb_instance, _emb_bound_name, _EMB_QUERY_VEC_CACHE
    _emb_instance = None
    _emb_bound_name = None
    _EMB_QUERY_VEC_CACHE.clear()


def _note_trace(kind: str) -> None:
    """PR-R3-10 local trace counter; a no-op unless a traced query job is running."""
    try:
        from app.graphs.local_trace import note_provider_call
        note_provider_call(kind)
    except Exception:
        pass


def encode_query_cached(query: str, model_name: Optional[str] = None) -> Optional[np.ndarray]:
    """
    Cache embedding vector cho một câu query (retrieve). LRU theo md5(query_normalized).
    Trả về float32 shape (1, dim) hoặc None (CI / lỗi).
    """
    global _EMB_QUERY_VEC_CACHE

    if os.getenv("SKIP_MODEL_LOAD") == "1" and not fpt_embedding_enabled():
        return None
    q = (query or "").strip()
    if not q:
        return None
    key = hashlib.md5(q.lower().encode("utf-8")).hexdigest()
    with _provider_cache_lock:
        if key in _EMB_QUERY_VEC_CACHE:
            _EMB_QUERY_VEC_CACHE.move_to_end(key)
            _note_trace("embedding_cache_hit")
            return _EMB_QUERY_VEC_CACHE[key]

    m = get_embedding_model(model_name)
    if m is None:
        return None
    _note_trace("embedding")
    v = m.encode([q], convert_to_numpy=True).astype("float32")
    with _provider_cache_lock:
        _EMB_QUERY_VEC_CACHE[key] = v
        _EMB_QUERY_VEC_CACHE.move_to_end(key)
        while len(_EMB_QUERY_VEC_CACHE) > QUERY_EMBED_CACHE_MAX:
            _EMB_QUERY_VEC_CACHE.popitem(last=False)
    return v


# --- Embedding adapter (.encode tương thích SentenceTransformer) ---
DEFAULT_EMBEDDING_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
DEFAULT_MODEL_NAME = DEFAULT_EMBEDDING_MODEL_NAME


class LangChainEmbeddingAdapter:
    """Tương thích .encode() như SentenceTransformer cho index / memory_tree / mindmap."""

    def encode(
        self,
        texts: list[str] | str,
        convert_to_numpy: bool = True,
        batch_size: int = 32,
        show_progress_bar: bool = False,
        **kwargs: Any,
    ) -> Any:
        emb = get_embeddings()
        if isinstance(texts, str):
            v = emb.embed_query(texts)
            return np.array(v, dtype=np.float32)

        vecs: list[list[float]] = []
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            vecs.extend(emb.embed_documents(batch))
        out = np.array(vecs, dtype=np.float32)
        return out if convert_to_numpy else out.tolist()


_emb_adapter_cache: Optional[LangChainEmbeddingAdapter] = None
_emb_adapter_name: Optional[str] = None


@_locked_provider_cache
def get_embedding_model(model_name: Optional[str] = None) -> Optional[LangChainEmbeddingAdapter]:
    """SKIP_MODEL_LOAD=1 → None. Đổi model_name → cập nhật env + clear cache embeddings."""
    global _emb_adapter_cache, _emb_adapter_name

    # FPT đứng trước cả `SKIP_MODEL_LOAD` lẫn late chunking: nó KHÔNG nạp weight,
    # và late chunking không chạy được qua HTTP (cần hidden state mức token).
    if fpt_embedding_enabled():
        bound = f"fpt:{fpt_embedding_model()}"
        if _emb_adapter_cache is None or _emb_adapter_name != bound:
            _emb_adapter_cache = LangChainEmbeddingAdapter()
            _emb_adapter_name = bound
        return _emb_adapter_cache

    if os.getenv("SKIP_MODEL_LOAD") == "1":
        return None

    # Late chunking: embed CỤC BỘ bằng encoder mean-pool (bỏ qua gateway Embed — model/pooling
    # của gateway khác → cosine query↔chunk sai). Encoder .encode() tương thích SentenceTransformer.
    # BỎ QUA model_name của caller: late chunking là scheme TOÀN CỤC → MỘT encoder duy nhất
    # (env EMBEDDING_MODEL_NAME hoặc bge-m3). Nhiều caller truyền MODEL_NAME = all-MiniLM (default
    # khi env chưa set) → nếu tôn trọng sẽ tách không gian embedding (MiniLM 384 vs bge-m3 1024).
    if _late_chunking_enabled():
        from app.domains.ingest.late_chunk import get_late_chunk_encoder

        return get_late_chunk_encoder(os.getenv("EMBEDDING_MODEL_NAME") or None)

    _addr = _gateway_addr()
    if _addr:
        # Embed qua llm-gateway (giữ MỘT model embedding cho cả hệ thống).
        _name = model_name or os.environ.get("EMBEDDING_MODEL_NAME", DEFAULT_EMBEDDING_MODEL_NAME)
        return _grpc_embedding_provider(_addr, _name)

    name = model_name or os.environ.get("EMBEDDING_MODEL_NAME", DEFAULT_EMBEDDING_MODEL_NAME)
    env_name = os.environ.get("EMBEDDING_MODEL_NAME", DEFAULT_EMBEDDING_MODEL_NAME)

    if name != env_name:
        os.environ["EMBEDDING_MODEL_NAME"] = name
        clear_embeddings_cache()
        _emb_adapter_cache = None
        _emb_adapter_name = None

    if _emb_adapter_cache is not None and _emb_adapter_name == name:
        return _emb_adapter_cache

    clear_embeddings_cache()
    get_embeddings()
    _emb_adapter_cache = LangChainEmbeddingAdapter()
    _emb_adapter_name = name
    return _emb_adapter_cache


def _tighter(a: float | None, b: float | None) -> float | None:
    """The smaller of two optional limits (None = no limit)."""
    if a is None or a <= 0:
        return b
    if b is None:
        return a
    return min(a, b)


class _Deadline:
    """`timeout` seconds from now, or no limit. `remaining()` is None without a limit."""

    def __init__(self, timeout: float | None) -> None:
        import time

        self._end = (time.monotonic() + timeout) if timeout is not None and timeout > 0 else None

    def remaining(self) -> float | None:
        import time

        return None if self._end is None else self._end - time.monotonic()


def ask_ai(
    prompt: str,
    system_prompt: str | None = None,
    model: str | None = None,
    options: dict | None = None,
    feature: str = "chat",
    timeout: float | None = None,
    *,
    usage_context: Any = None,
    usage_attempt_id: str | None = None,
    total_timeout: float | None = None,
) -> str:
    """Gọi AI qua Ollama. `feature` xác định model mặc định khi `model` không truyền.
    feature='chat'    -> SLM_MODEL_CHAT (mặc định DEFAULT_LOCAL_MODEL)
    feature='summary' -> SLM_MODEL_SUMMARY (dùng cho summarize_advanced, memory_tree)
    feature='mindmap' -> MINDMAP_MODEL
    timeout: số giây tối đa cho MỖI provider (None = không giới hạn), as before: every
      provider in the fallback chain gets its own `timeout`. Since 2026-11-17 it is a
      real limit (the caller gets control back at it, the HTTP client has it) instead of
      a wait that could block until the provider finished.
    total_timeout (opt-in): ONE deadline for the whole operation, shared by the fallback
      chain: each provider gets min(timeout, what is left), none starts once it is
      spent. Measured from when the in-process slot is held (the queue wait has its own
      limit, LLM_QUEUE_WAIT_TIMEOUT_SECONDS). Used by grading, whose claim lease must
      outlast one grading call. Other callers keep per-provider timeouts unchanged.
    A request already sent is not cancelled at the provider (see `_invoke_chat`).
    """
    # Phase 0 observability: đếm MỘT lần cho mỗi invocation (cả nhánh gateway lẫn
    # in-process; cache hit không đi qua ask_ai). Đếm không bao giờ chặn call.
    try:
        from app.graphs.logger import note_llm_call
        note_llm_call()
    except Exception:
        pass
    if usage_context is not None and not usage_attempt_id:
        raise ValueError("usage_attempt_id is required with usage_context")
    if E2E_FAKE_LLM:
        return fake_reply(prompt, system_prompt or "", feature)
    _addr = _gateway_addr()
    if _addr:
        # Định tuyến qua llm-gateway. Temperature resolve theo `feature` ở PHÍA SERVER
        # (ProviderPool.ask → builder nhận feature) cho đồng nhất cả 3 provider — KHÔNG
        # inject temp client-side (proto3 double không phân biệt 0.0-đặt-rõ vs mặc định,
        # truthy-check ở server sẽ rớt 0.0). Override per-call (mindmap) vẫn đi qua options.
        return _grpc_llm_provider(_addr).ask(
            prompt,
            system_prompt=system_prompt,
            model=model,
            options=options,
            feature=feature,
            # The gRPC client deadline is real; with a total deadline, use the tighter one.
            timeout=_tighter(timeout, total_timeout),
        )

    last_error: Exception | None = None
    errors: list[str] = []

    # Nếu không truyền model cụ thể, tự động chọn theo feature
    effective_model = model or _model_map(feature)

    # PR#4: một slot cho TOÀN BỘ vòng fallback provider (retry không bypass cap,
    # mirror gateway). Quá hạn chờ → RuntimeError → error-path degraded sẵn có.
    # A timed-out call keeps its slot until it really ends (`_Slot`); the next provider
    # then takes its own slot, waiting at most what is left of the deadline.
    builders = {
        "ollama": lambda b: _ollama_chat_llm(effective_model, feature, options, timeout=b),
        "fpt": lambda b: _fpt_chat_llm(feature, options, timeout=b),
        "gemini": lambda b: _gemini_chat_llm(feature, options, timeout=b),
        "groq": lambda b: _groq_chat_llm(feature, options, timeout=b),
    }
    slot = _Slot.take()
    try:
        deadline = _Deadline(total_timeout)
        for provider in PROVIDERS:
            if provider not in builders:
                continue
            left = deadline.remaining()
            if left is not None and left <= 0:
                errors.append(f"deadline of {total_timeout:.0f}s spent before trying '{provider}'")
                break
            try:
                if slot.handed_off:
                    slot = _Slot.take(wait=left)
                llm = builders[provider](_tighter(timeout, left))
                # Building a client takes time too: the call gets what is left NOW.
                budget = _tighter(timeout, deadline.remaining())
                if budget is not None and budget <= 0:
                    errors.append(f"deadline of {total_timeout:.0f}s spent while building '{provider}'")
                    break
                usage = ({
                    "usage_context": usage_context,
                    "usage_attempt_id": f"{usage_attempt_id}:{provider}",
                    "provider": provider,
                    **({"model": effective_model} if provider == "ollama" else {}),
                } if usage_context is not None else {})
                # The slot is handed over only on the timeout path (an orphan can exist
                # only there), so a call without a timeout keeps the old signature.
                return _invoke_chat(llm, prompt, system_prompt, timeout=budget,
                                    **({"slot": slot} if budget is not None else {}), **usage)
            except Exception as e:
                # Chỉ giữ `last_error` là nuốt mất lỗi của provider ĐẦU. Khi Ollama
                # timeout rồi rơi sang Gemini hết hạn key, thông báo cuối là "Gemini
                # 401" — người đọc đi sửa nhầm chỗ hoàn toàn. Log từng provider và
                # gộp hết vào lỗi cuối.
                errors.append(f"{provider}: {type(e).__name__}: {str(e)[:200]}")
                print(f"[llm] provider '{provider}' thất bại (feature={feature}, "
                      f"model={effective_model}): {type(e).__name__}: {str(e)[:200]}",
                      flush=True)
                last_error = e
                if isinstance(e, RuntimeError) and str(e).startswith("LLM busy"):
                    raise   # no slot for the next provider: same as before the chain started
                continue
    finally:
        if not slot.handed_off:
            slot.release()

    if not PROVIDERS:
        raise RuntimeError(
            "No AI provider configured. Set OLLAMA_HOST for local Ollama, or set "
            "FPT_AI_API_KEY/GEMINI_API_KEY/GROQ_API_KEY."
        )

    raise RuntimeError(
        "All AI providers failed — " + " | ".join(errors or [str(last_error)]))


def summarize_results(
    query: str,
    chunks: list[str],
    model: str | None = None,
    *,
    usage_context: Any = None,
    usage_attempt_id: str | None = None,
) -> str:
    sources = "\n".join(f"{i + 1}. {c}" for i, c in enumerate(chunks))
    system_prompt = (
        "Bạn là trợ lý nghiên cứu cá nhân. Trả lời bằng tiếng Việt, tự nhiên, đi thẳng vào nội dung.\n"
        "Chỉ dùng thông tin có trong các đoạn trích người dùng cung cấp; nếu thiếu thì nói rõ thiếu."
    )
    _cite_on = (os.getenv("ENABLE_QUERY_CITATION_PROMPT", "0") or "").strip().lower() in ("1", "true", "yes", "on")
    if _cite_on:
        extra = (os.getenv("QUERY_CITATION_SYSTEM_SUFFIX") or "").strip()
        if not extra:
            extra = (
                "\n\nQuy tắc trích dẫn:\n"
                "- Các đoạn tài liệu có dạng [Nguồn: tên_file, đoạn N].\n"
                "- Khi dùng ý từ một đoạn, ghi rõ (Nguồn: tên_file, đoạn N) trong câu trả lời.\n"
                "- Nếu không có trong đoạn đã cho, nói rõ không tìm thấy trong tài liệu."
            )
        system_prompt = system_prompt + "\n" + extra
    user_msg = (
        f"Câu hỏi: {query}\n\n"
        f"Nội dung liên quan từ tài liệu:\n{sources}\n\n"
        "Hãy trả lời trực tiếp câu hỏi, mạch lạc."
    )
    # feature='answer' → factual temperature (≈0): bám đoạn trích, giảm bịa đặt.
    return ask_ai(
        user_msg,
        system_prompt=system_prompt,
        model=model,
        feature="answer",
        usage_context=usage_context,
        usage_attempt_id=usage_attempt_id,
    )


# ── E2E_FAKE_LLM (task63) ─────────────────────────────────────────────────────────────
from langchain_core.language_models.chat_models import BaseChatModel as _BaseChatModel  # noqa: E402
from langchain_core.messages import AIMessage as _AIMessage  # noqa: E402
from langchain_core.outputs import ChatGeneration as _ChatGeneration, ChatResult as _ChatResult  # noqa: E402


def llm_disabled() -> bool:
    """SKIP_MODEL_LOAD=1 means "no model in this process", so pipelines skip their LLM calls;
    under E2E_FAKE_LLM the offline fake IS the model, so they run (V9.3 Task 4)."""
    return os.getenv("SKIP_MODEL_LOAD") == "1" and not E2E_FAKE_LLM


def _fake_ids(prompt: str) -> list:
    m = re.search(r"Danh sách id hợp lệ:\s*([^\n]*)", prompt)
    return [x.strip() for x in (m.group(1).split(",") if m else []) if x.strip()]


def fake_reply(prompt: str, system_prompt: str = "", feature: str = "chat") -> str:
    """Deterministic, offline, shaped like a good answer for the success path of each flow
    the E2E harness drives (V9.3 Task 4): quiz generation, mind-map outline / branch
    enrichment / relations. Anything else that asks for JSON gets `{}` (its parser's own
    fallback runs); plain prompts get one labelled sentence citing source [1].
    Fixtures cite only ids/labels the prompt itself offers, so the app's validators accept
    them for the right reason. ponytail: add a shape here when another flow needs one."""
    both = f"{system_prompt} {prompt}"
    if feature == "quiz" and "question_text" in system_prompt:
        n = int((re.search(r"Số câu:\s*(\d+)", prompt) or [0, 3])[1])
        labels = re.findall(r"^\[(c\d+)\]", prompt, flags=re.M) or ["c0"]
        typ = "true_false" if "multiple_choice" not in system_prompt and "true_false" in system_prompt else "multiple_choice"
        qs = []
        for i in range(max(1, min(n, 20))):
            ref = labels[i % len(labels)]
            q = {"question_text": f"Câu hỏi thử nghiệm số {i + 1} về đoạn {ref} (E2E_FAKE_LLM)?",
                 "question_type": typ, "explanation": f"Giải thích thử nghiệm cho câu {i + 1}, dựa trên đoạn {ref}.",
                 "chunk_refs": [ref], "concept_tags": [f"khái niệm {i + 1}"], "difficulty": "easy"}
            if typ == "multiple_choice":
                q["options"] = [f"Đáp án đúng {i + 1}", f"Phương án sai A{i + 1}", f"Lựa chọn khác B{i + 1}", f"Ý không liên quan C{i + 1}"]
                q["correct_answer"] = q["options"][0]
            else:
                q["correct_answer"] = "true"
            qs.append(q)
        return json.dumps({"questions": qs}, ensure_ascii=False)
    ids = _fake_ids(prompt)
    if '"sections"' in system_prompt and ids:
        return json.dumps({"sections": [
            {"title": f"Mục thử nghiệm {k + 1}",
             "children": [{"title": f"Ý con thử nghiệm {k + 1}", "chunk_keys": [ids[k % len(ids)]]}]}
            for k in range(3)]}, ensure_ascii=False)
    if '"node_type"' in system_prompt and ids:
        branch = (re.search(r"Nhánh:\s*([^\n]*)", prompt) or [None, "Nhánh thử nghiệm"])[1].strip()
        return json.dumps({"title": branch[:60] or "Nhánh thử nghiệm", "node_type": "concept",
                           "note": "Vai trò của nhánh này trong tài liệu (dữ liệu thử nghiệm).",
                           "children": [{"title": f"Ý con {k + 1} của nhánh", "node_type": "definition",
                                         "note": "Ý nghĩa thử nghiệm.", "chunk_keys": [ids[k % len(ids)]], "children": []}
                                        for k in range(2)]}, ensure_ascii=False)
    if '"summary": "tóm tắt markdown"' in system_prompt:
        out = {"summary": "Tóm tắt thử nghiệm của mục này (E2E_FAKE_LLM).",
               "key_points": ["Ý chính thử nghiệm 1", "Ý chính thử nghiệm 2"],
               "chunk_keys": ids[:1]}
        if '"facts"' in system_prompt:
            out["facts"] = {"key_points": ["Ý chính thử nghiệm 1"], "definitions": [], "formulas": [], "examples": [],
                            "important_terms": [], "common_mistakes": [], "open_questions": []}
        return json.dumps(out, ensure_ascii=False)
    if '"overview"' in system_prompt and '"entities"' in system_prompt:
        return json.dumps({"title": "Tài liệu thử nghiệm", "overview": "Tổng quan thử nghiệm của tài liệu (E2E_FAKE_LLM).",
                           "entities": ["Khái niệm thử nghiệm"]}, ensure_ascii=False)
    if '"relations"' in system_prompt and "source_group" not in system_prompt:
        return json.dumps({"relations": []})
    if "json" in both.lower():
        return "{}"
    return "Câu trả lời thử nghiệm (E2E_FAKE_LLM, không gọi mô hình thật) [1]."


class FakeChatModel(_BaseChatModel):
    @property
    def _llm_type(self) -> str:
        return "studymap-e2e-fake"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        system = " ".join(str(m.content) for m in messages if getattr(m, "type", "") == "system")
        user = " ".join(str(m.content) for m in messages if getattr(m, "type", "") != "system")
        text = fake_reply(user, system)
        return _ChatResult(generations=[_ChatGeneration(message=_AIMessage(content=text))])
