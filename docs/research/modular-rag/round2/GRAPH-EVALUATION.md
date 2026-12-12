# Graph evaluation seam (PR-4)

`GraphEvaluationAdapter` runs the compiled `build_query_graph` path. The existing evaluation pipeline remains the default; `--pipeline graph` selects this path **after** the same mandatory preflight. Graph flags (HITL, CRAG, NLI, rerank) come from the evaluation config. The adapter stores node events and job updates in lists, uses a fresh run directory and in-memory checkpointer, disables answer/retrieval cache reads and writes, injects no usage context, and turns off streaming token persistence. It projects a route-authorized public `AuthorizedScope` dictionary into state so PR-3 can produce `evidence_set` without the graph inventing scope from selected sources.

## Hidden-store inventory

| Path | Production access | Evaluation isolation |
| --- | --- | --- |
| `app/graphs/query_graph.py:156,258-1168` | `log_node_event` writes `LOG_DB_PATH` SQLite | Injected `log_sink` captures events in memory |
| `query_graph.py:157-160,276-318,424-446,876-905` | `llm_cache` retrieval/metrics and route-provided L1/L2 answer cache callbacks | Null cache get/put callbacks and private metrics facade |
| `query_graph.py:1141` | `sqlite_saver_from_path` creates checkpoint SQLite | Injected `MemorySaver` |
| `query_graph.py:229-234,761-781` | jobs update and streamed tokens | Captured `jobs_update` and token sink; streaming disabled |
| `query_graph.py:172-188,719,984` | usage reservation context may meter provider calls | Injected context factory returns `None`; no real quota reservation |
| `app/domains/retrieval/hybrid.py:173-181` and `app/domains/vectorstore/chunk_text_store.py:21` | Hybrid retrieval reads global chunk-text index and can create `chunks.sqlite` | Copy index artifacts into a fresh run directory and temporarily bind vectorstore paths to the copy |
| Memory Tree callbacks | Tree files and chunk text store use module paths | Evaluation requires an explicitly supplied isolated `memory_answer` callback when Memory Tree is enabled; otherwise it fails before graph execution |
| Conversation store | The query graph no longer reads `sessions_store` directly | Empty conversation history; no store read |

`BE/app/wiring.py` passes no new overrides in production, so the default graph retains the same dependency objects and nodes. `main.py` was left unchanged: constructing `AuthorizedScope` in `/query` would alter the route's ownership handling and belongs in a separate route-wiring change. Flag-off production therefore has no `evidence_set` key.

## Output and limits

The trace includes final evidence IDs in graph order, source stems, rerank status, runtime path, total timing, answer, and `evidence_set` when projection succeeds. HITL remains an awaiting-review trace; evaluation does not auto-approve. Existing production inference/model behavior is unchanged.

The default real retriever's private index binding changes module globals during a run; graph evaluations must run sequentially in one process. A concurrent production graph in the same process would require a deeper retriever refactor. The adapter does not isolate model caches or remote provider scheduling; preflight still rejects paid providers unless explicitly authorized. It does not migrate production checkpoints or make the graph evaluation pipeline the default.

## Verification

From `BE/` with `C:\Users\Vu Anh\.venvs\studymap-eval\Scripts\python.exe`:

```text
python -m pytest tests/test_mr_pr4_graph_eval.py tests/test_mr_pr3_adapters.py tests/test_rag_contracts.py tests/test_evaluation_integrity.py tests/test_evaluation_harness.py tests/test_crag_graph.py tests/test_rerank_graph.py tests/test_mr_pr1a_correctness.py tests/test_mr_pr1c_memory_tree_safety.py -q
```

The isolation test runs twice with forbidden production log, cache, checkpointer, jobs token, and usage functions; none is called. Its negative control removes the injected log sink and proves the production default sentinel is reached. Other tests compare graph output with a direct graph run, verify default dependency identities and node sets, preserve a frozen index directory, and prove preflight failure does not start graph evaluation.
