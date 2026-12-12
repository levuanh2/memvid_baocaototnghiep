# Round 2 — Memory Tree safety (PR-1c)

PR: [#289](https://github.com/levuanh2/memvid_baocaototnghiep/pull/289), branch `fix/mr-pr1c-memory-tree-safety`, final head `42c02a74`. Owner decision D5: INV-01 and GEN-01 are not deferred; apply a minimal mitigation with no router.
Detail: `.playbook/known-issues.d/mr-r2-pr1c-memory-tree-safety.md`. Tests: `BE/tests/test_mr_pr1c_memory_tree_safety.py`.

## What was wrong (Round 1)

- **INV-01:** Memory Tree is tried first on every production question (`use_memory_tree` defaults to true). It answered whenever FAISS returned any node of the selected sources, however unrelated the question.
- **GEN-01:** Memory Tree answers skipped rerank, NLI and CRAG, and showed no evidence.

## Mitigation

| Part | Behaviour |
|---|---|
| Two phases | `find_memory_candidates`: embed, search, filter to allowed stems and live chunks, decide the route. `answer_from_memory_candidates`: one LLM generation |
| Timeout | Only the candidate phase runs under `run_with_timeout`. A timeout never starts a generation. `run_with_timeout` stops **waiting**; it does not cancel the thread or the in-flight HTTP request, and this PR does not claim it does |
| Route, calibrated | `MEMORY_TREE_MIN_SIMILARITY` applies only when `MEMORY_TREE_THRESHOLD_IDENTITY` equals the runtime embedding identity |
| Route, uncalibrated (production today) | Only `overview` / `main_points` questions that are **document-scoped** go to Memory Tree. All others go to hybrid + rerank |
| Document-scoped | Every word is summary/format vocabulary, a document noun, a deictic word or a number. A document noun needs a deictic word or `của <noun>` with no `về` after it |
| Rollback | `MEMORY_TREE_ROUTE_POLICY=legacy` restores the old behaviour |
| Evidence | A hit projects exactly the snippets placed in the prompt (≤ 5, 400 chars each) into the parallel lists, so the FE shows them. Ids, stems and text stay aligned |
| Classifier | "nói về gì" = overview, unless a detail/locate/how/compare/why keyword is present |
| Calibration tool | `BE/scripts/calibrate_memory_threshold.py`, `choose_threshold(pairs, target_precision=0.95, min_support=5)` |

Not done (minimal by design): rerank, NLI and CRAG on Memory Tree answers (Round 3 VerificationStage, see ROUND3-READINESS), the router (forbidden in Round 2), and threshold calibration (needs a labelled dev set, see DATASET-V2-SPEC).

## Release impact (owner decision O2)

- **Current routing** (with no threshold configured): only document-scoped overview and main_points questions stay on Memory Tree. Every other question goes to hybrid plus FPT rerank.
- **Cost change:** +1 paid rerank call per such question, with no extra LLM call.
- **Rollback:** `MEMORY_TREE_ROUTE_POLICY=legacy`.

The PR body carries a WARNING block. Explicit owner approval is required at release.

## Evidence

| Check | Result |
|---|---|
| New tests on `dd3427e1` (copied) | 10 failed, 1 passed (first version) |
| Branch, `test_mr_pr1c_memory_tree_safety.py` + `test_crag_graph.py` + `test_evaluation_harness.py` | 53 passed, 1 skipped (`42c02a74`) |
| Full suite on merged preview (integ + #285–#290), local | 0 failures beyond the base set (all DB / proto) |
| Production effect | **not measured**: `node_logs` has no graph rows since 2026-12-07 (OBSERVABILITY §5). D1 case "Memory Tree" (1 embedding + 1 chat) prepared, not run |

## Review

The reviewer was Codex; the full review is in `review/codex-pr1c-review.md`.

| Round | SHA reviewed | Verdict | Findings |
|---|---|---|---|
| 1 | `338abee1` | REQUEST_CHANGES | P1: a topic summary reached Memory Tree. P2: evidence shown that the model never saw. P2: the classifier overrode compare/detail |
| 2 | `2d4a0be1` | REQUEST_CHANGES | P1: a document word inside a topic passed the check. P2: shown text was the full chunk. P2: references to the selected source went to hybrid |
| 3 | `7a6bf9c0` | REQUEST_CHANGES | P2 only: topics made of document nouns, and format modifiers |
| 4 | `42c02a74` | **APPROVE** | Known limit: lexical rules cannot prove relevance. The stop rule is recorded in the playbook |
