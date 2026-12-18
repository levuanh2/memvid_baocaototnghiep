"""Static contract for the hash-locked backend image recipe (BE/Dockerfile).

No network, no Docker: reads BE/Dockerfile and the two lock files and fails when the
recipe can resolve anything at build time that the lock does not name exactly.
"""
from __future__ import annotations

import re
from pathlib import Path

BE = Path(__file__).resolve().parents[1]
DOCKERFILE = BE / "Dockerfile"
LOCK = BE / "requirements.lock.txt"
BOOTSTRAP = BE / "requirements-bootstrap.lock.txt"

DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")
HASH = re.compile(r"--hash=sha256:[0-9a-f]{64}\b")
TORCH_URL = re.compile(
    r"^torch @ https://download\.pytorch\.org/whl/cpu/torch-2\.5\.1%2Bcpu-cp311-cp311-linux_x86_64\.whl$"
)


def _logical_lines(path: Path) -> list[str]:
    """Requirement-file lines with continuations joined and comments dropped."""
    joined, out = "", []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = re.sub(r"(^|\s)#.*$", "", raw).rstrip()
        if line.endswith("\\"):
            joined += line[:-1] + " "
            continue
        joined += line
        if joined.strip():
            out.append(" ".join(joined.split()))
        joined = ""
    return out


def _requirements(path: Path) -> list[str]:
    return [l for l in _logical_lines(path) if not l.startswith("-")]


def _options(path: Path) -> list[str]:
    return [l for l in _logical_lines(path) if l.startswith("-")]


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def test_syntax_frontend_is_pinned_by_digest():
    first = DOCKERFILE.read_text(encoding="utf-8").splitlines()[0]
    assert first.startswith("# syntax=docker/dockerfile:1@sha256:")
    assert DIGEST.search(first)


def test_every_from_is_pinned_by_the_same_digest():
    froms = [l.split()[1] for l in DOCKERFILE.read_text(encoding="utf-8").splitlines()
             if l.startswith("FROM ")]
    assert len(froms) == 2
    assert all(f.startswith("python:3.11-slim@sha256:") and DIGEST.search(f) for f in froms)
    assert len(set(froms)) == 1


def test_dockerfile_installs_only_from_hash_locks():
    text = DOCKERFILE.read_text(encoding="utf-8")
    pip_lines = [l for l in text.splitlines() if "pip install" in l]
    assert pip_lines, "expected pip install steps"
    assert "requirements.txt" not in "\n".join(pip_lines)
    assert "--upgrade" not in text
    assert all("--require-hashes" in l and "--no-deps" in l for l in pip_lines)
    assert any("requirements-bootstrap.lock.txt" in l for l in pip_lines)
    assert any("requirements.lock.txt" in l and "--no-build-isolation" in l for l in pip_lines)
    assert "pip check" in text
    assert text.index("-r requirements-bootstrap.lock.txt") < text.index("-r requirements.lock.txt")


def test_lock_files_have_one_index_and_no_extra_index():
    for path in (LOCK, BOOTSTRAP):
        opts = _options(path)
        assert opts == ["--index-url https://pypi.org/simple"], (path.name, opts)
        assert "extra-index-url" not in path.read_text(encoding="utf-8")


def test_every_lock_line_is_exact_and_hashed_once():
    names = []
    for req in _requirements(LOCK):
        hashes = HASH.findall(req)
        assert len(hashes) == 1, req
        spec = req.split(" --hash")[0]
        if spec.startswith("torch @ "):
            assert TORCH_URL.match(spec), spec
            names.append("torch")
            continue
        m = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9._-]*)==([0-9A-Za-z.+!-]+)", spec)
        assert m, spec
        names.append(_norm(m.group(1)))
    assert len(names) == len(set(names)), "duplicate package in lock"
    assert len(names) == 150


def test_bootstrap_pins_only_pip():
    reqs = _requirements(BOOTSTRAP)
    assert len(reqs) == 1
    assert reqs[0].startswith("pip==26.3.1 --hash=sha256:")
    assert len(HASH.findall(reqs[0])) == 1


def test_every_direct_requirement_is_in_the_lock():
    lock_names = {
        "torch" if r.startswith("torch @ ") else _norm(r.split("==")[0])
        for r in _requirements(LOCK)
    }
    direct = set()
    for req in _requirements(BE / "requirements.txt"):
        name = re.split(r"[\[<>=!~; ]", req, maxsplit=1)[0]
        direct.add(_norm(name))
    assert direct <= lock_names, sorted(direct - lock_names)
