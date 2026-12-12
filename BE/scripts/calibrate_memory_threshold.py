"""Calibrate the Memory Tree relevance threshold on a labelled dev fixture.

The Memory Tree gate (`memory_route_decision` in app/domains/memory/tree.py) only uses a
similarity threshold when one was measured for the CURRENT embedding space. This script
measures it. It makes one embedding call per fixture question and no LLM call.

Fixture: JSONL, one object per line:
    {"q": "...", "sources": ["stem_a"], "memory_ok": true}
`memory_ok` = a person (or a labelled rule, say which in the fixture README) judged that
the Memory Tree nodes for this question are relevant enough to answer from. Use public or
self-made documents only, never production user documents.

Run against an isolated DATA_DIR built from the fixture documents:
    DATA_DIR=/path/to/eval_data python -m scripts.calibrate_memory_threshold fixture.jsonl

Prints a JSON report. When a threshold is found it also prints the two env lines to set.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path


def choose_threshold(pairs: list[tuple[float, bool]], target_precision: float = 0.95,
                     min_support: int = 5) -> dict:
    """Lowest similarity cut whose accepted set reaches `target_precision`.

    Lower cut = more questions answered by Memory Tree, so take the lowest cut that is
    still precise enough. Needs at least `min_support` accepted questions, otherwise one
    lucky question would "calibrate" the gate.
    """
    positives = sum(1 for _, ok in pairs if ok)
    best = None
    for cut in sorted({s for s, _ in pairs}):
        accepted = [ok for s, ok in pairs if s >= cut]
        if len(accepted) < min_support:
            break
        precision = sum(accepted) / len(accepted)
        if precision >= target_precision:
            best = {"threshold": cut, "precision": round(precision, 4),
                    "recall": round(sum(accepted) / positives, 4) if positives else 0.0,
                    "accepted": len(accepted)}
            break
    return {"status": "CALIBRATED" if best else "UNCALIBRATED",
            "n": len(pairs), "positives": positives, **(best or {})}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("fixture", type=Path)
    ap.add_argument("--target-precision", type=float, default=0.95)
    ap.add_argument("--min-support", type=int, default=5)
    args = ap.parse_args(argv)

    os.environ["MEMORY_TREE_ROUTE_POLICY"] = "legacy"  # we want raw similarities, not the gate
    from app.domains.memory import tree

    raw = args.fixture.read_bytes()
    pairs: list[tuple[float, bool]] = []
    no_candidate = 0
    for line in raw.decode("utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        cand = tree.find_memory_candidates(row["q"], row.get("sources") or [])
        if not cand:
            no_candidate += 1
            continue
        pairs.append((float(cand["best_similarity"]), bool(row["memory_ok"])))

    report = choose_threshold(pairs, args.target_precision, args.min_support)
    report.update({
        "no_candidate": no_candidate,
        "identity": tree._identity_label(),
        "fixture_sha256": hashlib.sha256(raw).hexdigest(),
        "target_precision": args.target_precision,
    })
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["status"] == "CALIBRATED":
        print(f"MEMORY_TREE_MIN_SIMILARITY={report['threshold']}")
        print(f"MEMORY_TREE_THRESHOLD_IDENTITY={report['identity']}")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
