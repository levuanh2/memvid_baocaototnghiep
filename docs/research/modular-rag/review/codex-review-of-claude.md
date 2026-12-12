# Codex independent review of Claude reports 02, 04, 07, 08, 09, 10

**Review date:** 2026-12-11. **Reported source SHA:** `dd3427e120c80552851236fbe23e99a039761371`. **Scope:** read-only review of code and archived evaluation artifacts; no git commands or EC2 access. Production configuration and artifact counts are attributed to **prod runtime (Claude, read-only EC2)** and were not independently observed. A code path marked enabled is not proof that production executed it.

## ID verdicts

| ID | Verdict | Evidence | Fix |
|---|---|---|---|
| INV-01 | DOWNGRADE | `BE/app/main.py:4720` defaults `use_memory_tree=True`; `BE/app/graphs/query_graph.py:254-296` tries it first. Actual hit rate is unknown. `category`/`language`, `locate`, missing evidence, errors and explicit disablement can also lead to hybrid retrieval. | Say **first attempted path**, not measured production “main path”; enumerate all fallthrough conditions. |
| INV-02 | CONFIRMED | `BE/app/graphs/query_graph.py:268-269` passes `state["q"]`; chunk retrieval uses `standalone_question` at `:308-312`. | No factual correction. |
| INV-03 | CONFIRMED | `BE/app/domains/memory/tree.py:1195-1200` returns `evidence_chunk_ids`; `BE/app/graphs/query_graph.py:287-289` does not populate displayed `sources`/`chunks`; `BE/app/main.py:1996-2037` needs those state fields. | Say evidence **IDs** exist but displayed evidence objects do not. |
| INV-04 | DOWNGRADE | `BE/app/graphs/query_graph.py:52-74,266-281` wraps the LLM call at `BE/app/domains/memory/tree.py:1187-1193`; timeout leaves worker computation running. Whether late tokens are charged to that user is unproved. | Separate confirmed duplicate-work risk from unmeasured usage-accounting consequence. |
| INV-05 | CONFIRMED | `BE/evaluation/adapters.py:124-217` defines a separate `EvaluationPipeline`; `BE/evaluation/runner.py:91` invokes it, not the graph. | No factual correction. |
| INV-06 | CONFIRMED | `BE/shared/interfaces/retriever.py:25-33` omits kwargs and methods used at `BE/app/graphs/query_graph.py:324-339`. | Add contract tests; `isinstance` alone cannot check method signatures. |
| QU-01 | CONFIRMED | Same `state["q"]` versus standalone mismatch as INV-02 (`BE/app/graphs/query_graph.py:268-269,308-312`). | Consolidate duplicate finding. |
| QU-02 | DOWNGRADE | `BE/app/domains/conversation/rewrite.py:118-121` returns without an LLM call when rendered context is empty. `.invoke()` at `:133` lacks a rewrite-specific short timeout, though provider timeouts may apply. | Qualify “every history” and “no timeout.” |
| QU-03 | DOWNGRADE | Query-type routing exists at `BE/app/domains/memory/tree.py:996-1035`; optional keyword Supervisor exists at `BE/app/graphs/query_graph.py:939-953`. Missing part is a scored, traced **cross-path** decision. | Describe the precise missing router; remove unmeasured P0 impact claim. |
| QU-04 | CONFIRMED | Separate keyword classifiers at `BE/app/domains/memory/tree.py:781-840` and `BE/app/graphs/query_graph.py:939-953` do not normalize Unicode. | No factual correction. |
| QU-05 | CONFIRMED | `BE/app/graphs/query_graph.py:1134-1147` can rewrite/retry the whole query for CRAG; no subquestion decomposition or evidence-hop planner appears in the graph. | Clarify iterative retrieval exists, while decomposition does not. |
| QU-06 | DOWNGRADE | “File này là gì?” fails `is_standalone_question` at `BE/app/domains/cache/llm_cache.py:163-170`, but `BE/app/graphs/query_graph.py:214-217` skips cache on this basis only with history. | Replace “always” with “in a conversation with history.” |
| GEN-01 | DOWNGRADE | A Memory Tree hit bypasses rerank/NLI/CRAG/Evaluate at `BE/app/graphs/query_graph.py:283-289`. It retains evidence IDs, though no displayed evidence objects; production hit frequency is unknown. | Qualify “no evidence” and “main path”; retain bypass finding. |
| GEN-02 | CONFIRMED | `BE/app/main.py:2163` stores retrieved IDs, not answer-to-source attribution; `_attach_evidence` at `:1996-2037` attaches context provenance. | No factual correction. |
| GEN-03 | DOWNGRADE | Memory Tree prompt forbids verbatim copying (`BE/app/domains/memory/tree.py:849-942`). Old benchmark’s “answer then retract” observation cannot establish a causal effect of that prompt: it reports **0/30 Memory Tree hits** at `docs/KET_QUA_THUC_NGHIEM.md:120`. | Present prompt risk as hypothesis requiring Memory Tree-specific testing. |
| GEN-04 | CONFIRMED | `BE/app/graphs/query_graph.py:1024-1031` constructs checkpointer while HITL is off. The 309 MB file size comes from prod runtime (Claude, read-only EC2). | Measure growth before claiming its rate. |
| GEN-05 | CONFIRMED | Empty retrieval creates a nonempty answer at `BE/app/graphs/query_graph.py:356-359`; Finalize at `:773-790` caches nonempty answers absent a separate guard. | Correct report 02’s Finalize row, which says this response is excluded from cache. |
| GEN-06 | CONFIRMED | `BE/app/main.py:5642-5647` invalidates Redis cache; L1 key at `:359-384` lacks index version and has a 1800-second TTL. Same-key reuse can return stale content. | State same-key condition explicitly; invalidate L1 on index changes. |
| GEN-07 | CONFIRMED | `BE/app/graphs/query_graph.py:661-686` emits tokens before later graph nodes. | No factual correction. |
| EVAL-01 | CONFIRMED | `BE/evaluation/runner.py:108-139` catches per-question exceptions and proceeds to aggregate. The reported failed local run artifact was unavailable for independent inspection. | Retain code finding; label 30/30 observation as Claude’s local run. |
| EVAL-02 | DOWNGRADE | Missing local packages/model cache are reported in 10 §3, but no independently inspectable failed-run artifact was available. | Label as environment observation, not verified repository defect. |
| EVAL-03 | CONFIRMED | Same separate harness as INV-05 (`BE/evaluation/adapters.py:124-217`). | Consolidate duplicate finding. |
| EVAL-04 | DOWNGRADE | Published benchmark says Memory Tree hit **0/30** (`docs/KET_QUA_THUC_NGHIEM.md:120`). This proves that benchmark did not exercise a hit, not that the path has never been measured anywhere or dominates production. | Limit claim to this benchmark. |
| EVAL-05 | UPGRADE | `docs/KET_QUA_THUC_NGHIEM.md:19` publishes dataset hash `7e9fe96f…`; archived manifests for the **R1 runs used in its table**, including E0 run `56558e6543cd`, state `0abdf63c…`. This is already an archived-result provenance mismatch; later dataset edit is unproved. | Reconcile published hash with each archived run manifest before attributing cause. |
| EVAL-06 | DOWNGRADE | The 25-question answer-correctness paired intervals span zero (`docs/KET_QUA_THUC_NGHIEM.md:211-225`). “Cannot distinguish tiers” is too broad across all metrics; 300 questions is a target, not a demonstrated power requirement. | Specify outcome/comparisons and run paired power analysis. |

## Baseline calculation (report 10 §2–3)

Recomputed per-question harmonic F1 from `reports/evaluation/results/retrieval_results.csv`, filtering `*_R1` and the 25 questions with `n_relevant>0`, then bootstrapping 2,000 means with Python `random.Random(20260811)` as in `BE/evaluation/metrics.py:45-53`. Duplicate archived R1 runs for E0–E3 agree.

| Run tier | Mean F1@6 | 95% bootstrap CI | Verdict |
|---|---:|---:|---|
| E0 BM25 | 0.291319 | 0.245714–0.338352 | Matches report 10 |
| E1 FAISS | 0.247033 | 0.188571–0.298462 | Matches report 10 |
| E2 hybrid | 0.276044 | 0.225714–0.327143 | Matches report 10 |
| E3 rerank | 0.318901 | 0.275714–0.365934 | Matches report 10 |
| E4–E7 | 0.318901 | 0.275714–0.365934 | Same retrieval F1 as E3 |

This is **retrieval** F1@6, not answer token F1. Report 10 §3’s failed local run is an attributed observation, not independently reproduced in this review.

## RAG classification (report 09 §3)

- **Advanced Hybrid RAG, partially modular** is a fair descriptive label: the implementation includes BM25 + dense fusion, rerank, optional CRAG and a conditional Memory Tree path. Production **execution** of any path is unknown because recent node logs have zero rows (prod runtime, Claude, read-only EC2).
- **GraphRAG: no** is correct. `BE/app/domains/memory/tree.py:1087` searches a flat FAISS index of summary nodes; the QA path does not traverse relation edges. Mind Map relations are not QA retrieval edges. No reviewed report wrongly labels Memory Tree as GraphRAG.
- “Modular RAG (full) = no because no registry/pipeline-as-data/parallelism” is a **project-specific stricter rubric**, not a necessary criterion from the cited [Modular RAG paper](https://arxiv.org/html/2407.21059v1), which treats Advanced RAG as a special case of Modular RAG. State those three as design goals. A keyword Supervisor and Memory Tree query-type routing exist, though no calibrated cross-pipeline router does.
- Report 09 §2 says **14 nodes** while `BE/app/graphs/query_graph.py:1063-1137` declares **17 possible node names**. The production graph connects fewer under disabled flags. Its “IMPLEMENTED” ratings for failure isolation and security invariants should be **PARTIAL** under its own rubric because cited rows acknowledge incomplete coverage.

## Missing findings and report corrections

1. **Production vector-store status:** Report 08 §2 says unset `USE_LC_VECTOR_STORE` means legacy `0`. `BE/app/main.py:7-8` loads the environment and `BE/shared/env_loader.py:52-61` sets this flag to `1` for the app process unless defaults are disabled. `BE/app/domains/vectorstore/store.py:79` has a direct `0` fallback only when the loader has not set it. `docker exec printenv` cannot show changes to another process’s environment. Inspect the app process’s effective value before marking LC or legacy enabled. The same correction applies to reports 03 and 05.
2. **Provider fallback:** Reports 02/08 describe FPT → Gemini as though an FPT invocation error falls through. `BE/app/clients/llm_factory.py:818-873` only tries the next provider when **constructing** a model fails; `.invoke()`/`.stream()` errors do not trigger Gemini in `get_llm()`.
3. **Disabled logic versus executing nodes:** Evaluate and FeedbackLoop remain connected and run no-op branches with `EVAL_ENABLED=false` (`BE/app/graphs/query_graph.py:728-762,1159-1169`). Report 08 should mark evaluation *logic* disabled, nodes connected, and production execution unknown. Zero recent `node_logs` does not establish zero queries.
4. **Inventory and line references:** Report 02 cites `evaluation/test_crag_graph.py`; the file is `BE/tests/test_crag_graph.py`. Report 08 cites `BE/shared/config.py:219` for `RERANK_TIMEOUT_SEC`; the setting is at `:218`. No major QA graph operator is absent across the six reports, but report 02’s inventory should list Redis retrieval cache, single-flight gate, source authorization and usage accounting explicitly; report 08 covers them.
5. **Provenance mismatch:** Report 10 frames hash `0abdf63c…` as a current dataset difference from published `7e9fe96f…`. The archived R1 run manifests already use `0abdf63c…`; check publication/manifests before hypothesizing a later dataset edit. Neither hash discrepancy nor the 460-versus-459 production index count identifies a specific bad ID without set-level comparison.

**CODEX REVIEW DONE**
