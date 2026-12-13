"""Offline-first integrity gate for evaluation, before the first question."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path
from typing import Callable, Mapping
from urllib.parse import urljoin
from urllib.request import urlopen

from app.log_privacy import exception_kind
from evaluation.dataset import (
    V2_SCOPE_BLOCKED_REASON,
    V2EvaluationScopeError,
    load_jsonl,
    require_benchmarkable_v2_scope,
    validate_dataset,
)
from evaluation.reproducibility import sha256_path


class PreflightError(RuntimeError):
    def __init__(self, status: str, message: str):
        super().__init__(message)
        self.status = status


DEPENDENCIES = ("yaml", "numpy", "faiss", "langchain_core", "langchain_community",
                "langchain_classic", "langchain_huggingface")
IDENTITY_KEYS = ("embedding_provider", "embedding_model_name", "embedding_strategy")


def check_dependencies(probe: Callable[[str], bool] | None = None) -> None:
    probe = probe or (lambda name: importlib.util.find_spec(name) is not None)
    missing = [name for name in DEPENDENCIES if not probe(name)]
    if missing:
        raise PreflightError("NOT_RUN", "missing evaluation dependencies: " + ", ".join(missing))


def check_python_version(version: tuple[int, int] | None = None) -> None:
    version = version or sys.version_info[:2]
    if not ((3, 11) <= version < (3, 13)):
        raise PreflightError("NOT_RUN", f"unsupported Python {version[0]}.{version[1]}; expected 3.11 or 3.12")


def _ollama_models(host: str) -> set[str]:
    endpoint = urljoin(host.rstrip("/") + "/", "api/tags")
    try:
        with urlopen(endpoint, timeout=3) as response:
            body = json.load(response)
        return {str(model.get("name")) for model in body.get("models", []) if isinstance(model, dict)}
    except Exception as exc:
        raise PreflightError("NOT_RUN", f"local Ollama is unavailable: {exception_kind(exc)}") from None


def check_provider(env: Mapping[str, str], *, generator_model: str | None,
                   allow_paid_provider: bool = False,
                   local_models: Callable[[str], set[str]] | None = None) -> dict:
    """Mirror provider priority without importing the production factory or making paid calls."""
    keys = {name: str(env.get(name) or "").strip() for name in
            ("FPT_AI_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "COHERE_API_KEY", "OLLAMA_HOST")}
    if not allow_paid_provider and any(keys[name] for name in
                                       ("FPT_AI_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "COHERE_API_KEY")):
        raise PreflightError("NOT_RUN", "paid provider key configured; pass --allow-paid-provider explicitly")
    # A paid reranker or the gRPC gateway would be called by production code even with
    # every chat key absent (review agy P2-1a).
    backend = str(env.get("RERANK_BACKEND") or "").strip().lower()
    if not allow_paid_provider and backend in ("fpt", "cohere", "llm"):
        raise PreflightError("NOT_RUN", f"paid rerank backend {backend} refused; pass --allow-paid-provider explicitly")
    if str(env.get("LLM_GATEWAY_ADDR") or "").strip():
        raise PreflightError("NOT_RUN", "LLM_GATEWAY_ADDR is set; evaluation must not route through the gateway")
    if keys["FPT_AI_API_KEY"]:
        provider, configured_model = "fpt", env.get("FPT_AI_CHAT_MODEL")
    elif keys["OLLAMA_HOST"] or not any(keys[name] for name in
                                          ("FPT_AI_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY")):
        provider, configured_model = "ollama", generator_model
    elif keys["GEMINI_API_KEY"]:
        provider, configured_model = "gemini", env.get("GEMINI_CHAT_MODEL")
    else:
        provider, configured_model = "groq", env.get("GROQ_CHAT_MODEL")
    if provider != "ollama" and not allow_paid_provider:
        raise PreflightError("NOT_RUN", f"paid provider {provider} refused; pass --allow-paid-provider explicitly")
    if generator_model and configured_model and generator_model != str(configured_model):
        raise PreflightError("INVALID", "generator model mismatch between config and provider")
    if provider == "ollama":
        host = keys["OLLAMA_HOST"] or "http://localhost:11434"
        available = (local_models or _ollama_models)(host)
        if not generator_model or generator_model not in available:
            raise PreflightError("NOT_RUN", "required Ollama model unavailable")
    return {"provider": provider, "generator_model": generator_model or configured_model}


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dataset_hashes(dataset_dir: Path) -> dict[str, str]:
    root = Path(dataset_dir)
    files = sorted(root.glob("*.jsonl"))
    queries = load_jsonl(root / "queries.jsonl")
    return {
        "dataset_hash": hashlib.sha256("".join(f"{p.name}:{_digest(p)}\n" for p in files).encode()).hexdigest(),
        "split_hash": hashlib.sha256("\n".join(sorted(f"{q['query_id']}:{q['split']}" for q in queries)).encode()).hexdigest(),
        "annotation_hash": hashlib.sha256("".join(f"{p.name}:{_digest(p)}\n" for p in files
                                                        if p.name != "documents.jsonl").encode()).hexdigest(),
    }


def check_dataset_hashes(dataset_dir: Path) -> dict:
    root = Path(dataset_dir)
    manifest = json.loads((root / "dataset_manifest.json").read_text(encoding="utf-8"))
    if manifest.get("status") != "frozen" and not str(manifest.get("purpose") or "").startswith("SOFTWARE VALIDATION ONLY"):
        raise PreflightError("INVALID", "research dataset is not frozen")
    if not manifest.get("corpus_hash"):
        raise PreflightError("INVALID", "dataset corpus manifest/hash is missing")
    documents_path = root / "documents.jsonl"
    if documents_path.is_file():
        documents = [d for d in load_jsonl(documents_path) if d.get("eligible_for_study")]
        entries = [f"{d['doc_id']}:{d['split']}:{d['sha256']}\n" for d in documents]
        corpus_hash = hashlib.sha256("".join(sorted(entries)).encode()).hexdigest()
        if not documents or corpus_hash != manifest["corpus_hash"]:
            raise PreflightError("INVALID", "corpus manifest identity mismatch")
    actual = dataset_hashes(root)
    mismatches = [key for key, value in actual.items() if manifest.get(key) != value]
    if mismatches:
        raise PreflightError("INVALID", "dataset manifest hash mismatch: " + ", ".join(mismatches))
    return manifest


def check_index_identity(index_dir: Path, dataset_manifest: dict, cfg: dict,
                         identity_probe: Callable[[], dict] | None = None) -> dict:
    root = Path(index_dir)
    path = root / "evaluation_index_manifest.json"
    if not path.is_file():
        raise PreflightError("INVALID", "frozen representation index manifest is missing")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    rep = manifest.get("representation") or {}
    if rep.get("corpus_hash") != dataset_manifest.get("corpus_hash"):
        raise PreflightError("INVALID", "index corpus hash differs from dataset")
    if rep.get("representation_id") != cfg.get("representation_id"):
        raise PreflightError("INVALID", "index representation_id differs from config")
    expected = {"embedding_provider": "local", "embedding_model_name": rep.get("embedding_model"),
                "embedding_strategy": "mean_late" if rep.get("late_chunking") else "encode"}
    if not expected["embedding_model_name"]:
        raise PreflightError("INVALID", "index embedding model identity is missing")
    # Import the production identity only after the runner has forced YAML environment.
    if identity_probe is None:
        from app.clients.llm_factory import embedding_identity
        from app.domains.vectorstore.store import INDEX_IDENTITY_KEYS
        if tuple(INDEX_IDENTITY_KEYS) != IDENTITY_KEYS:
            raise PreflightError("INVALID", "index identity contract changed")
        identity_probe = embedding_identity
    actual = identity_probe()
    if any(actual.get(k) != expected[k] for k in IDENTITY_KEYS):
        raise PreflightError("INVALID", "embedding identity differs from frozen index representation")
    for name, digest in (manifest.get("files") or {}).items():
        if not digest or sha256_path(root / name) != digest:
            raise PreflightError("INVALID", "index artifact hash mismatch")
    meta_path = root / "index.json"
    if meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8")).get("__meta__")
        if isinstance(meta, dict) and any(meta.get(k) is not None and meta[k] != expected[k] for k in IDENTITY_KEYS):
            raise PreflightError("INVALID", "index.json embedding identity differs from representation manifest")
    return manifest


def check_local_models(cfg: dict, identity: dict, *, probe: Callable[[str], bool] | None = None) -> None:
    if probe is None:
        def probe(model: str) -> bool:
            from huggingface_hub import snapshot_download
            try:
                snapshot_download(repo_id=model, local_files_only=True)
                return True
            except Exception:
                return False
    required = []
    if identity.get("embedding_provider") == "local" and cfg.get("retrieval", {}).get("mode") != "bm25":
        required.append(identity["embedding_model_name"])
    if cfg.get("rerank", {}).get("enabled") and os.getenv("RERANK_BACKEND", "cross_encoder") == "cross_encoder":
        required.append(cfg["rerank"].get("model") or os.getenv("RERANK_MODEL"))
    if cfg.get("nli", {}).get("enabled"):
        required.append(cfg["nli"].get("model") or os.getenv("NLI_MODEL"))
    missing = [model for model in required if not model or not probe(str(model))]
    if missing:
        raise PreflightError("NOT_RUN", f"local HF model unavailable in cache (count={len(missing)})")


def check_preflight(cfg: dict, dataset_dir: Path, index_dir: Path, *,
                    allow_paid_provider: bool = False) -> dict:
    check_dependencies()
    check_python_version()
    try:
        manifest = check_dataset_hashes(dataset_dir)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        raise PreflightError("INVALID", f"frozen dataset manifest unreadable: {exception_kind(exc)}") from None
    try:
        validate_dataset(dataset_dir)
        require_benchmarkable_v2_scope(Path(dataset_dir), manifest, split=cfg.get("split", "test"))
    except V2EvaluationScopeError:
        raise PreflightError("INVALID", V2_SCOPE_BLOCKED_REASON) from None
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        raise PreflightError("INVALID", f"dataset validation failed: {exception_kind(exc)}") from None
    index_path = Path(index_dir) / "evaluation_index_manifest.json"
    if not index_path.is_file():
        raise PreflightError("INVALID", "frozen representation index manifest is missing")
    try:
        rep = json.loads(index_path.read_text(encoding="utf-8")).get("representation") or {}
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        raise PreflightError("INVALID", f"index manifest unreadable: {exception_kind(exc)}") from None
    identity = {"embedding_provider": "local", "embedding_model_name": rep.get("embedding_model")}
    check_local_models(cfg, identity)
    # Production imports load BE/.env (override=False). Load it NOW, then check providers,
    # so a key that only lives in .env is refused as NOT_RUN before any production import,
    # instead of surfacing later as an identity mismatch (review agy P2-1b).
    try:
        from shared.env_loader import load_project_env
        load_project_env(override=False)
    except ImportError:
        pass
    provider = check_provider(os.environ, generator_model=cfg.get("generator_model"),
                              allow_paid_provider=allow_paid_provider)
    # Production embedding_identity may instantiate a local model. It must remain offline.
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    index = check_index_identity(index_dir, manifest, cfg)
    return {"ok": True, "provider": provider["provider"],
            "embedding_identity": {k: index["representation"].get(k) for k in ("embedding_model", "late_chunking")}}
