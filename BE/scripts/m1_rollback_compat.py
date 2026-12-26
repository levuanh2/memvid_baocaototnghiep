#!/usr/bin/env python3
"""M1 code-only rollback: static compatibility report between two exact git refs.

Usage (from the repository root or anywhere inside it):

    python BE/scripts/m1_rollback_compat.py --candidate <sha> --known-good <sha> [--out FILE]

Reads git objects only. It never checks out, builds, connects to a database or touches
data. It answers the questions a code-only rollback must settle BEFORE anyone runs the
known-good app on data the candidate wrote:

* schema: does the candidate add Alembic revisions the known-good code does not know?
* local stores: which CREATE/ALTER statements and on-disk artifact names differ?
* cache: do key namespace and prompt version differ (old entries become misses or hits)?
* dependencies: did requirements, the Dockerfile or compose change? Requirements use
  ranges and no lock file, so a rollback rebuild resolves versions again.

The report is evidence for a human decision, not a verdict. A green static report does
not prove read compatibility; the dynamic reader check in docs/release/m1 does that.
Exit code: 0 always for a successful run, 2 for a bad ref.
"""
from __future__ import annotations

import argparse
import ast
import re
import subprocess
import sys

ALEMBIC_DIR = "BE/alembic/versions"
CODE_DIRS = ("BE/app", "BE/shared", "BE/services")
FILES_ANY_CHANGE = ("BE/requirements.txt", "BE/Dockerfile", "docker-compose.prod.yml",
                    "BE/alembic.ini", "scripts/deploy.sh", "scripts/rollback.sh")
DDL = re.compile(r"(CREATE\s+(?:UNIQUE\s+)?(?:TABLE|INDEX)[^\"';]*|ALTER\s+TABLE[^\"';]*)",
                 re.I)
ARTIFACT = re.compile(r"""["']([\w.\-]+\.(?:sqlite|json|jsonl|faiss|npy|pkl|bin|db))["']""")
CACHE_CONST = re.compile(r"^(PROMPT_VERSION|_NS|_ENV|[A-Z_]*SCHEMA_VERSION|[A-Z_]*CONTRACT)\s*=\s*(.+)$",
                         re.M)


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def resolve(ref: str) -> str:
    try:
        return git("rev-parse", "--verify", f"{ref}^{{commit}}").strip()
    except subprocess.CalledProcessError:
        print(f"unknown ref: {ref}", file=sys.stderr)
        raise SystemExit(2)


def files(sha: str, prefix: str) -> list[str]:
    out = git("ls-tree", "-r", "--name-only", sha, "--", prefix)
    return [p for p in out.splitlines() if p.endswith(".py")]


def show(sha: str, path: str) -> str:
    try:
        return git("show", f"{sha}:{path}")
    except subprocess.CalledProcessError:
        return ""


def alembic_graph(sha: str) -> dict[str, tuple]:
    graph = {}
    for path in files(sha, ALEMBIC_DIR):
        try:
            tree = ast.parse(show(sha, path))
        except SyntaxError:
            continue
        rev, down = None, None
        for node in tree.body:
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                target = node.targets[0] if isinstance(node, ast.Assign) else node.target
                name = getattr(target, "id", None)
                try:
                    value = ast.literal_eval(node.value) if node.value is not None else None
                except ValueError:
                    continue
                if name == "revision":
                    rev = value
                elif name == "down_revision":
                    down = value
        if rev:
            downs = down if isinstance(down, (tuple, list)) else ((down,) if down else ())
            graph[rev] = tuple(downs)
    return graph


def heads(graph: dict[str, tuple]) -> set[str]:
    parents = {d for downs in graph.values() for d in downs}
    return set(graph) - parents


def scan_code(sha: str) -> tuple[set, set, set]:
    ddl, artifacts, consts = set(), set(), set()
    for prefix in CODE_DIRS:
        for path in files(sha, prefix):
            text = show(sha, path)
            for m in DDL.finditer(text):
                ddl.add(f"{path}: {' '.join(m.group(1).split())[:140]}")
            for m in ARTIFACT.finditer(text):
                artifacts.add(m.group(1))
            for m in CACHE_CONST.finditer(text):
                consts.add(f"{path}: {m.group(1)} = {m.group(2).strip()[:100]}")
    return ddl, artifacts, consts


def section(title: str, only_k: set, only_c: set) -> list[str]:
    lines = [f"## {title}", ""]
    if not only_k and not only_c:
        return lines + ["No difference.", ""]
    for label, items in (("Only in known-good", only_k), ("Only in candidate", only_c)):
        if items:
            lines.append(f"{label}:")
            lines += [f"- `{i}`" for i in sorted(items)]
            lines.append("")
    return lines


def report(cand: str, good: str) -> str:
    out = ["# M1 code-only rollback: static compatibility", "",
           f"- Candidate: `{cand}`", f"- Known-good: `{good}`", ""]

    g_c, g_k = alembic_graph(cand), alembic_graph(good)
    new_revs = set(g_c) - set(g_k)
    out += ["## Alembic", "",
            f"- Known-good heads: {sorted(heads(g_k))}",
            f"- Candidate heads: {sorted(heads(g_c))}",
            f"- Revisions only in candidate: {sorted(new_revs) or 'none'}",
            f"- Revisions only in known-good: {sorted(set(g_k) - set(g_c)) or 'none'}", ""]
    if new_revs:
        out += ["Known-good code would run against a schema with these revisions applied. "
                "Each must be expand-only (additive, nullable or defaulted) for a code-only "
                "rollback, and `alembic` on the known-good tree will not know the head.", ""]

    changed = [p for p in FILES_ANY_CHANGE if show(cand, p) != show(good, p)]
    out += ["## Build and deploy inputs", "",
            ("Changed: " + ", ".join(f"`{p}`" for p in changed)) if changed else "No difference.",
            "", "`BE/requirements.txt` uses ranges and there is no lock file: a rollback "
            "rebuild resolves dependency versions again, so even an unchanged file does "
            "not guarantee the libraries that ran before.", ""]

    ddl_c, art_c, const_c = scan_code(cand)
    ddl_k, art_k, const_k = scan_code(good)
    out += section("Local store DDL in app code", ddl_k - ddl_c, ddl_c - ddl_k)
    out += section("On-disk artifact names in app code", art_k - art_c, art_c - art_k)
    out += section("Cache and contract constants", const_k - const_c, const_c - const_k)

    diffstat = git("diff", "--stat", good, cand, "--", *CODE_DIRS).strip().splitlines()
    out += ["## App code changed", "", diffstat[-1] if diffstat else "No difference.", ""]
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--candidate", required=True)
    ap.add_argument("--known-good", required=True)
    ap.add_argument("--out")
    a = ap.parse_args()
    text = report(resolve(a.candidate), resolve(a.known_good))
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(text + "\n")
    else:
        print(text)


if __name__ == "__main__":
    main()
