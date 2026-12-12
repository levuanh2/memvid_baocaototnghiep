# Round 2 — Owner decisions: how each was applied, and what is still open

Date: 2026-12-11. Base: `integ/modular-rag` = main `dd3427e1`.

## Applied decisions (D1–D8)

| ID | Owner decision (summary) | How Round 2 applied it | Status |
|---|---|---|---|
| D1 | Prepare 3 production test cases with a call/cost estimate; do not run paid production requests without approval; do not mark PRODUCTION VERIFIED from flags | Test cases and estimates below. Nothing run. `node_logs` root cause analysed locally (#287) | Prepared, **not run** |
| D2 | Local eval stack allowed (langchain-classic, bge-m3, bge-reranker-v2-m3) in a separate env; no production dependency change | Separate venv `~/.venvs/studymap-eval` (Python 3.11.9, from `BE/requirements.txt`, freeze saved). Models not yet downloaded (see LOCAL-BASELINE-RESULTS) | Env ready; models pending |
| D3 | No paid API budget for evaluation | All tests use fakes, stubs and local fixtures. Preflight refuses paid keys unless `--allow-paid-provider` (#286) | Applied |
| D4 | 300-question Vietnamese benchmark from public, self-made or synthetic docs; ≥150 PENDING HUMAN REVIEW | Spec in DATASET-V2-SPEC.md | Spec only |
| D5 | Do not defer INV-01 and GEN-01; minimal mitigation, no full router | PR-1c (#289): relevance gate, scoped and visible evidence, no duplicate generation | Applied (merged into integ `f35888ae`) |
| D6 | Do not delete production `checkpoints.sqlite`; metadata audit, retention policy and dry-run allowed | #287: read-only report (`mode=ro&immutable=1` without a live WAL; a private temp copy when a WAL exists), `--plan` dry run, no DELETE/VACUUM | Applied (merged into integ `f2b24258`) |
| D7 | Reword thesis results as research configuration; keep old numbers | Scope blockquote added to `docs/KET_QUA_THUC_NGHIEM.md` (additive, old numbers untouched; #294) | Applied |
| D8 | Bug-fix PRs independent of refactor PRs; no merge to main or deploy without approval | PR-1a/1b/1c and audit are separate from PR-2/3/4; all merged into `integ/modular-rag` only (#285–#293); nothing on `main` | Applied |

## D1 — three production test cases (prepared, not run)

Preconditions:
- Use a dedicated test account and a public test document. No user documents.
- First run the read-only EC2 checks in OBSERVABILITY.md (#287). Without them `node_logs` cannot confirm which path ran, and the result would rest on flags alone.
- Run only on a build that contains the fix under test. Production `dd3427e1` contains none of the Round 2 fixes.

Call counts come from the code at the PR heads. Token counts are upper bounds from the prompt limits in code. Prices are left as symbols because no current FPT price sheet is in the repo: `Pe` per embedding call, `Pr` per rerank call, `Pin`/`Pout` per 1k chat input/output tokens.

| Case | Question (test doc) | Expected path | Provider calls per question | Tokens per question (upper bound) | Pass criteria |
|---|---|---|---|---|---|
| 1. Memory Tree | "Tài liệu này nói về gì?" | `memory_tree`, route reason `uncalibrated_summary_question` | 1 embedding + 1 chat. Before PR-1a: 2 embeddings (+1 dimension probe) | input ≈ 3 000 chars evidence + system prompt ≈ 1.5k tokens; output ≤ max tokens of the chat model | `runtime_path=memory_tree`; `payload.chunks` non-empty and every stem = test doc |
| 2. Hybrid + rerank | A fact question whose answer is in one paragraph of the test doc | `RetrieveFAISS → Rerank (applied) → Generate` | 1 embedding + 1 rerank + 1 chat | context ≤ `HYBRID_TOP_K` chunks ≈ 1–2k tokens | `rerank_status=applied`; evidence stems match snippets (POST-01) |
| 3. Cache L1 | Case 2 repeated within 30 min, same scope | `cache` | **0** | 0 | `runtime_path=cache`; after deleting the doc, the same question is **not** served from cache (SEC-08) |

Estimated cost of one full pass (3 questions plus the post-delete check, which repeats case 2) ≈ `3·Pe + 2·Pr + 3·(1.5·Pin + 0.5·Pout)`. Approve a cap of **10 questions** to cover retries.

## Open decisions for the owner

### O1 — Memory Tree index label (raised by the side agent)

Facts:
- Production `memory_index.json` labels the vectors MiniLM, but they are FPT 1024-d (Round 1).
- PR-1a no longer trusts labels for new indexes; it compares the full identity triple.
- For label-only meta, PR-1a reports `unknown` and keeps the old label comparison, so **production behaviour is unchanged**: Memory Tree keeps working, nothing is relabelled, nothing is rebuilt.

Options:
- **A (recommended for Round 2):** keep `unknown`. Cost 0. Risk: the index identity stays unverified.
- **B, verified relabel:** embed N node summaries with the current FPT model and compare them with the stored vectors (cosine ≈ 1). If they match, write the identity triple into the meta. Cost: N embedding calls (N = 20 is enough), so it needs a small approved budget. Never relabel from dimension alone.
- **C, rebuild:** re-embeds every node. A paid and production-touching rebuild; forbidden without explicit approval.

### O2 — Memory Tree routing changes at release (PR-1c)

With PR-1c, an uncalibrated deployment sends only overview/main-points questions to Memory Tree. Detail, fact, how, why and compare questions move to hybrid + rerank:
- this costs one extra FPT rerank call per moved question and no extra LLM call;
- it is the intended INV-01 mitigation;
- it changes user-visible behaviour, so it needs explicit approval in the release that ships it;
- rollback: `MEMORY_TREE_ROUTE_POLICY=legacy`.

### O3 — Production verification of D1

Approve running D1 (max 10 questions, test account, public doc) after a release that contains PR-1a and PR-1c.
