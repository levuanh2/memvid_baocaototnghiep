"""Eval-only .bin relaxation must never change the production default."""
import pytest

from shared import device


@pytest.mark.parametrize("env,torch_version,expected", [
    (None, "2.10.0+cpu", True),      # production: flag unset
    ("0", "2.10.0+cpu", True),
    ("1", "2.5.1+cpu", True),        # CVE-2025-32434 range: flag ignored
    ("1", "2.6.0", True),            # CVE-2026-24747: weights_only bypass before 2.10.0
    ("1", "2.9.1+cpu", True),
    ("1", "2.10.0", None),
    ("1", "2.10.0+cpu", None),
    ("1", "2.11.0", None),
    ("1", "2.10.0a0+git1234abc", True),  # pre-release built before the 2.10.0 fix
    ("1", "2.10.0.dev20251201", True),
    ("1", "2.11.0.dev20260301+cpu", None),  # nightly after 2.10.0 contains the fix
    ("1", "not-a-version", True),         # unparseable: fail closed
    ("yes", "2.10.0", True),         # only the exact "1" opts in
])
def test_use_safetensors_flag(monkeypatch, env, torch_version, expected):
    import torch
    if env is None:
        monkeypatch.delenv("EVAL_ALLOW_BIN_WEIGHTS", raising=False)
    else:
        monkeypatch.setenv("EVAL_ALLOW_BIN_WEIGHTS", env)
    monkeypatch.setattr(torch, "__version__", torch_version)
    assert device.use_safetensors_flag() is expected


def test_loaders_use_the_flag():
    import inspect
    from app.clients import llm_factory
    from app.domains.ingest import late_chunk
    assert "use_safetensors_flag()" in inspect.getsource(llm_factory.get_embeddings)
    src = inspect.getsource(late_chunk)
    assert "use_safetensors=use_safetensors_flag()" in src
    assert "use_safetensors=True)" not in src  # the old hard-coded call
