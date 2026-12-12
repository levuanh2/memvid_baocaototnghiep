"""Offline Memory Tree threshold calibration harness (Round 3, PR-R3-08).

What it does
------------
Picks `MEMORY_TREE_MIN_SIMILARITY` for ONE embedding identity from
(best_similarity, memory_ok) pairs measured on the DEVELOPMENT split only.

What it never does
------------------
- It never loads an embedding model and never calls a network. The model-dependent
  step (embedding the dev questions against a Memory Tree index built from the dev
  documents with the target model) produces a scores file; this harness only reads it.
- It never returns, scores or reports a test-split item. The test split is for one
  final measurement after the threshold is frozen, by a different tool.
- It never derives or relabels an embedding identity from a vector dimension, and it
  never applies a threshold measured for one identity to another.
- It never prints env lines. A report is `deployable` only when the labels are
  human-validated AND the identity is a real one; the AI-drafted corpus_v2 labels are not.

Similarity is exactly what `app/domains/memory/tree.py` computes: `1 / (1 + d)` where `d`
is the SQUARED L2 distance returned by `faiss.IndexFlatL2`. It is not cosine.

Usage
-----
Real scores (model step done elsewhere, offline):
    python -m evaluation.scripts.memory_tree_calibration --items ITEMS.jsonl \
        --scores SCORES.jsonl --identity "local/BAAI/bge-m3/encode"
Synthetic vectors (harness self-check, no model):
    python -m evaluation.scripts.memory_tree_calibration --items ITEMS.jsonl --synthetic

SCORES.jsonl rows: {"query_id": "...", "best_similarity": 0.42 | null, "identity": "..."}.
`null` = no Memory Tree candidate (the question always goes to hybrid). The file must hold
exactly one row for EVERY development item; a partial file is refused.

Exit codes: 0 CALIBRATED, 2 UNCALIBRATED, 3 REFUSED (with the reason on stderr).
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path
from typing import Iterable, Optional

import numpy as np

ALLOWED_SPLIT = "development"
LABEL_RULE = "rule_v0_ai"          # AI-derived labels; see MEMORY-TREE-CALIBRATION.md §4
SYNTHETIC_IDENTITY = "synthetic/gaussian-v0/numpy"
_NON_REAL_PROVIDERS = {"synthetic", "fake", "unknown", "test"}
# Any path component (file or directory, as given or after resolving symlinks) named like a
# held-out split: test, tests, testing, heldout, held-out, held_out, holdout, hold-out, hold_out.
# Word-bounded by non-letters, so "latest" or "contest" do not match.
_HELD_OUT_NAME = re.compile(r"(^|[^a-z])(test|tests|testing|held[-_]?out|hold[-_]?out)([^a-z]|$)")
# A segment that is only a vector dimension: 1024, d1024, d_1024, dim1024, dim-1024, dim=1024,
# dims_1024, dimension=1024, 1024d, 1024-d, 1024dim, 1024-dim, 1024_dims ...
_DIMENSION_LIKE = re.compile(r"(d|dims?|dimensions?)?[-_=:]?\d+([-_]?(d|dims?|dimensions?))?")
_Z95 = 1.959963984540054


class Refused(Exception):
    """A request the harness will not serve (test split, bad identity, mixed identities)."""


# ---- identity ---------------------------------------------------------------------------

def parse_identity(label: str) -> tuple[str, str, str]:
    """`provider/model/strategy` as `tree._identity_label()` writes it.

    The model name may contain '/', so provider = first segment, strategy = last segment.
    Refuses an incomplete triple, an 'unknown' segment, and any '/'-segment that is only a
    dimension (`_DIMENSION_LIKE`: "1024", "d1024", "d_1024", "dim-1024", "1024d", "1024-dim",
    "dimension=1024", ...): a dimension does not identify a vector space.
    """
    parts = (label or "").strip().split("/")
    if len(parts) < 3 or not all(p.strip() for p in parts):
        raise Refused(f"identity must be provider/model/strategy, got {label!r}")
    provider, model, strategy = parts[0], "/".join(parts[1:-1]), parts[-1]
    for p in parts:                       # every segment, including those inside the model name
        seg = p.strip().lower()
        if seg == "unknown":
            raise Refused("identity contains 'unknown': calibrate only a known vector space")
        if _DIMENSION_LIKE.fullmatch(seg):
            raise Refused(f"identity part {p!r} looks like a dimension; never identify by dimension")
    return provider, model, strategy


def is_real_identity(label: str) -> bool:
    return parse_identity(label)[0].lower() not in _NON_REAL_PROVIDERS


# ---- development split loader -------------------------------------------------------------

def _refuse_held_out_path(path: Path) -> None:
    """Best-effort extra guard; the row-level `split` field is the real one.

    Refuses when ANY component of the path as given, or of the path after resolving
    symlinks (file name and every parent directory), is named like a held-out split
    (`_HELD_OUT_NAME`). So `test.jsonl`, `tests/items.jsonl`, `held-out/x.jsonl` and a
    symlink `items.jsonl -> test.jsonl` are all refused. A path whose parents happen to be
    named like that (e.g. `/srv/test/...`) is refused too: move the file.
    """
    for candidate in (path, path.resolve()):
        for part in candidate.parts:
            if _HELD_OUT_NAME.search(part.lower()):
                raise Refused(f"refusing a path with a component named like a held-out split: "
                              f"{part!r} in {str(candidate)!r}")


def load_dev_items(path: Path, split: str = ALLOWED_SPLIT) -> tuple[list[dict], int]:
    """Development rows of a corpus_v2-style JSONL, and how many other rows were skipped.

    Non-development rows are dropped right after reading their `split` field: no other
    field of theirs is looked at or returned. A row with no `split` is an error, because
    an unlabelled row could be a test item.
    """
    if split != ALLOWED_SPLIT:
        raise Refused(f"split {split!r} refused: calibration reads the development split only")
    _refuse_held_out_path(path)
    dev: list[dict] = []
    skipped = 0
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        s = row.get("split")
        if not s:
            raise Refused(f"row {n} has no split field; cannot prove it is not a test item")
        if s != ALLOWED_SPLIT:
            skipped += 1
            continue
        dev.append(row)
    return dev, skipped


# ---- labels (AI-derived, not human-validated) --------------------------------------------

def memory_ok_label(row: dict) -> Optional[bool]:
    """Rule v0 (AI): may this question be answered from Memory Tree summaries alone?

    True  : overview / main_points about the selected document, answerable.
    False : out-of-scope topic summaries, unanswerable, and detail/fact/how/why/compare/
            multi_doc (they need source passages through hybrid + rerank).
    None  : excluded: `locate` (Memory Tree never handles it), ambiguous, partially
            answerable.
    """
    cat = row.get("benchmark_category")
    ans = row.get("answerability_label")
    if cat == "locate" or ans in ("ambiguous", "partially_answerable"):
        return None
    if cat in ("overview", "main_points") and ans == "answerable":
        return True
    return False


# ---- similarity and selection --------------------------------------------------------------

def similarity_from_sq_l2(d: float) -> float:
    """Same mapping as tree.find_memory_candidates (IndexFlatL2 returns squared L2)."""
    return 1.0 / (1.0 + float(d))


def best_similarity(query_vec: np.ndarray, node_vecs: np.ndarray) -> float:
    diff = node_vecs.astype("float64") - query_vec.astype("float64").reshape(1, -1)
    return similarity_from_sq_l2(float(np.min(np.sum(diff * diff, axis=1))))


def wilson_lower(successes: int, n: int, z: float = _Z95) -> float:
    if n <= 0:
        return 0.0
    p = successes / n
    den = 1.0 + z * z / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (centre - margin) / den)


def choose_threshold(pairs: list[tuple[float, bool]], target_precision: float = 0.95,
                     min_support: int = 5, bound: str = "wilson") -> dict:
    """Lowest cut whose accepted set meets the target and has >= min_support items.

    bound="wilson": the 95% Wilson LOWER bound of precision must reach the target (default;
    with every accepted item correct this needs n >= z^2 * t / (1 - t), i.e. 73 for 0.95).
    bound="point" : point precision, same rule as scripts/calibrate_memory_threshold.py.
    """
    if bound not in ("wilson", "point"):
        raise Refused(f"bound must be wilson or point, got {bound!r}")
    positives = sum(1 for _, ok in pairs if ok)
    negatives = len(pairs) - positives
    for cut in sorted({s for s, _ in pairs}):
        acc = [ok for s, ok in pairs if s >= cut]
        if len(acc) < min_support:
            break
        tp = sum(acc)
        prec = tp / len(acc)
        lb = wilson_lower(tp, len(acc))
        if (lb if bound == "wilson" else prec) >= target_precision:
            return {"status": "CALIBRATED", "threshold": cut, "accepted": len(acc),
                    "precision": round(prec, 4), "precision_wilson_lb95": round(lb, 4),
                    "recall": round(tp / positives, 4) if positives else 0.0,
                    "false_memory_rate": round((len(acc) - tp) / negatives, 4) if negatives else 0.0,
                    "n": len(pairs), "positives": positives}
    return {"status": "UNCALIBRATED", "n": len(pairs), "positives": positives,
            "max_reachable_wilson_lb95": round(wilson_lower(positives, positives), 4)
            if positives else 0.0}


def curve(pairs: list[tuple[float, bool]], cuts: Iterable[float]) -> list[dict]:
    pos = sum(1 for _, ok in pairs if ok) or 1
    out = []
    for c in cuts:
        acc = [ok for s, ok in pairs if s >= c]
        tp = sum(acc)
        out.append({"cut": round(float(c), 6), "accepted": len(acc),
                    "precision": round(tp / len(acc), 4) if acc else None,
                    "recall": round(tp / pos, 4)})
    return out


# ---- synthetic vectors (no model) ----------------------------------------------------------

def synthetic_scores(rows: list[dict], seed: int = 0, dim: int = 16) -> list[dict]:
    """Scores from random vectors, for exercising the harness only. Positives sit near
    their document's node vectors, negatives farther. Says nothing about any real model."""
    rng = np.random.default_rng(seed)
    docs = sorted({d for r in rows for d in (r.get("selected_doc_ids") or [])})
    nodes = {d: rng.normal(size=(3, dim)) for d in docs}
    out = []
    for r in rows:
        sel = r.get("selected_doc_ids") or []
        if not sel:
            out.append({"query_id": r["query_id"], "best_similarity": None,
                        "identity": SYNTHETIC_IDENTITY})
            continue
        centre = nodes[sel[0]][0]
        spread = 0.15 if memory_ok_label(r) else 0.6
        q = centre + rng.normal(scale=spread, size=dim)
        allowed = np.vstack([nodes[d] for d in sel])
        out.append({"query_id": r["query_id"], "best_similarity": best_similarity(q, allowed),
                    "identity": SYNTHETIC_IDENTITY})
    return out


@contextlib.contextmanager
def _quiet_app_import():
    saved = {k: os.environ.get(k) for k in ("SKIP_DOTENV", "SKIP_MODEL_LOAD")}
    for k in saved:
        if saved[k] is None:
            os.environ[k] = "1"
    try:
        with contextlib.redirect_stdout(sys.stderr):
            yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)


# ---- uncalibrated lexical gate, measured on the dev split (no model) ----------------------

def lexical_gate_baseline(dev_rows: list[dict]) -> dict:
    """Confusion counts of the CURRENT uncalibrated gate (overview/main_points AND
    document-scoped -> memory) against rule-v0 labels. Pure lexical: no embedding, no
    network. Outputs counts and query ids only, never question text.

    The app import prints provider names on stdout (`llm_factory`) and would load `BE/.env`.
    During the import stdout goes to stderr, so the CLI's stdout stays one JSON document, and
    `SKIP_DOTENV=1` / `SKIP_MODEL_LOAD=1` are set unless already set (restored afterwards).
    If the app was already imported in this process, `.env` may already have been loaded.
    """
    import logging

    with _quiet_app_import():
        from app.domains.memory import tree

    log = logging.getLogger(tree.__name__)
    old = log.level
    log.setLevel(logging.WARNING)          # the classifier logs the question at INFO
    try:
        cm = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
        fp_ids: list[str] = []
        for r in dev_rows:
            label = memory_ok_label(r)
            if label is None:
                continue
            q = r.get("query") or ""
            qt = tree._classify_query_type(q)
            memory = (qt != "locate" and qt in tree._UNCALIBRATED_MEMORY_TYPES
                      and tree._is_document_scoped(q))
            key = ("t" if memory == label else "f") + ("p" if memory else "n")
            cm[key] += 1
            if key == "fp":
                fp_ids.append(r["query_id"])
    finally:
        log.setLevel(old)
    routed = cm["tp"] + cm["fp"]
    pos = cm["tp"] + cm["fn"]
    return {**cm, "precision": round(cm["tp"] / routed, 4) if routed else None,
            "recall": round(cm["tp"] / pos, 4) if pos else None,
            "false_positive_ids": fp_ids, "label_rule": LABEL_RULE}


# ---- report -------------------------------------------------------------------------------

def join_scores(dev_rows: list[dict], scores: list[dict], identity: str) -> dict:
    """Pairs for calibration. Refuses a score for any id that is not a development item
    (a held-out item was embedded) and any score row of another identity (no transfer)."""
    parse_identity(identity)
    dev_by_id = {r["query_id"]: r for r in dev_rows}
    pairs: list[tuple[float, bool]] = []
    by_cat: dict[str, list[tuple[float, bool]]] = {}
    no_candidate = excluded = 0
    seen = set()
    for s in scores:
        qid = s.get("query_id")
        if qid not in dev_by_id:
            raise Refused("scores contain an id that is not a development item; "
                          "never score the test split before the threshold is frozen")
        if s.get("identity") != identity:
            raise Refused("scores were measured under a different embedding identity; "
                          "a threshold never transfers between vector spaces")
        if qid in seen:
            raise Refused("duplicate query_id in scores")
        seen.add(qid)
        label = memory_ok_label(dev_by_id[qid])
        if label is None:
            excluded += 1
            continue
        if s.get("best_similarity") is None:
            no_candidate += 1
            continue
        p = (float(s["best_similarity"]), label)
        pairs.append(p)
        by_cat.setdefault(dev_by_id[qid].get("benchmark_category") or "?", []).append(p)
    return {"pairs": pairs, "by_category": by_cat, "no_candidate": no_candidate,
            "excluded": excluded, "missing": len(dev_by_id) - len(seen)}


def build_report(dev_rows: list[dict], skipped_non_dev: int, scores: list[dict], identity: str,
                 items_sha256: str, *, target_precision: float = 0.95, min_support: int = 5,
                 bound: str = "wilson", labels_human_validated: bool = False) -> dict:
    j = join_scores(dev_rows, scores, identity)
    if j["missing"]:
        # A truncated or cherry-picked scores file would calibrate on a biased subset.
        raise Refused(f"scores cover {len(dev_rows) - j['missing']} of {len(dev_rows)} development "
                      f"items ({j['missing']} missing); score every development item "
                      "(use best_similarity null for no candidate)")
    sel = choose_threshold(j["pairs"], target_precision, min_support, bound)
    per_cat = {}
    if sel["status"] == "CALIBRATED":
        thr = sel["threshold"]
        per_cat = {c: {"n": len(p), "routed_to_memory": sum(1 for s, _ in p if s >= thr)}
                   for c, p in sorted(j["by_category"].items())}
    sims = sorted(s for s, _ in j["pairs"])
    qs = [sims[int(q * (len(sims) - 1))] for q in (0.1, 0.25, 0.5, 0.75, 0.9)] if sims else []
    return {
        **sel,
        "identity": identity,
        "split": ALLOWED_SPLIT,
        "label_rule": LABEL_RULE,
        "labels_human_validated": bool(labels_human_validated),
        "deployable": bool(labels_human_validated and is_real_identity(identity)
                           and sel["status"] == "CALIBRATED"),
        "target_precision": target_precision, "bound": bound, "min_support": min_support,
        "items_sha256": items_sha256,
        "n_dev_items": len(dev_rows), "n_non_dev_rows_skipped": skipped_non_dev,
        "excluded_by_label_rule": j["excluded"], "no_candidate": j["no_candidate"],
        "missing_scores": j["missing"],
        "similarity_quantiles_p10_p25_p50_p75_p90": [round(x, 6) for x in qs],
        "curve": curve(j["pairs"], qs),
        "routed_by_category_at_threshold": per_cat,
    }


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--items", type=Path, required=True)
    ap.add_argument("--split", default=ALLOWED_SPLIT)
    ap.add_argument("--scores", type=Path)
    ap.add_argument("--identity")
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--lexical-baseline", action="store_true",
                    help="measure the current uncalibrated lexical gate on the dev split")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--target-precision", type=float, default=0.95)
    ap.add_argument("--min-support", type=int, default=5)
    ap.add_argument("--bound", default="wilson")
    args = ap.parse_args(argv)
    try:
        raw = args.items.read_bytes()
        dev, skipped = load_dev_items(args.items, args.split)
        if args.lexical_baseline:
            out = lexical_gate_baseline(dev)
            out.update({"split": ALLOWED_SPLIT, "n_dev_items": len(dev),
                        "items_sha256": hashlib.sha256(raw).hexdigest()})
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 0
        if args.synthetic:
            if args.scores or args.identity:
                raise Refused("--synthetic takes no --scores/--identity")
            identity, scores = SYNTHETIC_IDENTITY, synthetic_scores(dev, args.seed)
        else:
            if not (args.scores and args.identity):
                raise Refused("need --scores and --identity (or --synthetic)")
            _refuse_held_out_path(args.scores)
            identity = args.identity
            scores = [json.loads(x) for x in args.scores.read_text(encoding="utf-8").splitlines()
                      if x.strip()]
        report = build_report(dev, skipped, scores, identity, hashlib.sha256(raw).hexdigest(),
                              target_precision=args.target_precision,
                              min_support=args.min_support, bound=args.bound)
    except Refused as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 3
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "CALIBRATED" else 2


if __name__ == "__main__":
    sys.exit(main())
