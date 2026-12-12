# Round 2 — Correctness fixes (PR-1a)

PR: [#285](https://github.com/levuanh2/memvid_baocaototnghiep/pull/285), branch `fix/mr-pr1a-correctness`, base `integ/modular-rag` = `dd3427e1`. Head at review: `d805b118`.
Detail (root cause, fix, prevention for each finding): `.playbook/known-issues.d/mr-r2-pr1a-correctness-cache-cost.md` in the PR.
Regression tests: `BE/tests/test_mr_pr1a_correctness.py`.

| Finding (Round 1) | Sev | Fix in one line | Test proves | Red on `dd3427e1` |
|---|---|---|---|---|
| POST-01 evidence stem ≠ snippet after rerank / NLI | P0 | `_project_parallel` applies one permutation to chunks, ids, stems, scores and sources; NLI maps text positions back to chunk positions | two-document rerank and NLI-filter cases keep stem[i] with chunk[i] | yes |
| POST-07 failed rerank logged `applied`, sigmoid(0) = 0.5 fed CRAG | P1 | `rerank_texts_with_status` (`applied/skipped/fallback/failed`); scores only when applied; `to_unit_interval` per backend scale | provider error ⇒ no `rerank_scores`, CRAG gets no fake 0.5 | yes |
| GEN-05 "Không tìm thấy" cached 30 min | P1 | empty retrieval sets `cache_write_allowed=False`; Finalize refuses answers with no evidence ids | no cache write without evidence | yes |
| GEN-06 / RET-04 / SEC-08 stale answers after delete / reindex | P1 | see CACHE-INVALIDATION.md | delete routes call invalidation; stale write refused | yes |
| SEC-06 history fail-open | P1 | builder error ⇒ `history = []` | builder raises ⇒ empty history | yes |
| IDX-07 one paid embedding probe per Memory Tree question | P1 | see EMBEDDING-IDENTITY.md | 3 questions ⇒ 1 probe | yes |

## Commands and results

```
# from BE/, venv ~/.venvs/studymap-eval (Python 3.11.9)
python -m pytest tests/test_mr_pr1a_correctness.py tests/test_rerank_graph.py tests/test_crag_graph.py -q
```

| Run | Result |
|---|---|
| PR tests copied onto `dd3427e1` (worktree `mr-base`) | fail (POST-01 tests rewritten to use a fixed-order reranker so they are red on base, not import errors) |
| Branch, targeted | 38 passed (agy, `d805b118`) |
| Full suite, base `dd3427e1` | 49 failed, 2960 passed, 9 errors |
| Full suite, branch | 32 failed, 2982 passed, 4 errors — **0 failures unique to the branch** |

The shared failures need Postgres (`TEST_DATABASE_URL`) or generated protobuf (`shared.proto.gen`). CI provides both; local runs use `--continue-on-collection-errors`. CI did not run on this PR at first because `integ/modular-rag` was missing from the trigger: fixed by [#290](https://github.com/levuanh2/memvid_baocaototnghiep/pull/290).

## Review

| Reviewer | SHA | Verdict | File |
|---|---|---|---|
| agy | `97e8a8cd` | APPROVE with P2-1/2/3, Nit-1/2/3 | `review/agy-pr1a-review.md` |
| agy | `d805b118` (delta) | P2-1b, P2-2, P2-3 and Nit-1 FIXED; P2-1a DOCUMENTED | same file, "Delta review d805b118" |

Open item carried to Round 3 (not a PR-1a regression): Redis L2 must not be enabled until the cache generation is part of `_bucket_id` / `_retrieval_key` and re-checked inside `semantic_store` (agy P2-1a).
