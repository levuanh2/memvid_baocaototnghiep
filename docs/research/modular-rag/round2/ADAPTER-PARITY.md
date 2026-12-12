# PR-3 adapter parity

The graph still decides from its legacy evidence lists. `RAG_EVIDENCE_SET=1` projects those lists into a JSON-safe `EvidenceSet.to_dict()` value when an `authorized_scope` dictionary is already present in state. The graph revalidates that dictionary with `AuthorizedScope.from_json`; it never derives authorization from `selected_sources`. With the flag off, or with no scope, the graph emits no `evidence_set` key.

| Adapter | Hook | Stage | Input |
| --- | --- | --- | --- |
| `HybridRetrieverAdapter` | after `RetrieveFAISS` | `retrieval` | chunks, ids, stems, sources, scores |
| `LegacyRerankerAdapter` | after `RerankDocuments` and `VerifyContext` | `rerank` | reordered legacy lists and `rerank_status` |
| `LegacyMemoryAnswer` | after a completed Memory Tree hit | `memory` | PR-1c evidence lists |

The projection never rereads chunk storage. Evidence text is the exact `retrieved_chunks` text, including any citation prefix. Rerank scores are included only when the legacy status is `applied`. Contract errors set `evidence_set` to `None` without changing legacy lists. Logs contain only `evidence_projection_failed` with stage and exception type, or `evidence_scope_violation` with stage and count; neither log includes question or document text.

## Verification

Run from `BE/` with `C:\Users\Vu Anh\.venvs\studymap-eval\Scripts\python.exe`:

```text
python -m pytest tests/test_mr_pr3_adapters.py tests/test_rag_contracts.py tests/test_mr_pr1a_correctness.py tests/test_mr_pr1c_memory_tree_safety.py tests/test_crag_graph.py tests/test_rerank_graph.py tests/test_hitl_graph.py tests/test_hitl_fail_closed.py tests/test_query_resume_endpoint.py tests/test_checkpoint_legacy_rows.py tests/test_checkpoint_serde_hardening.py tests/test_checkpoint_lifecycle_report.py -q
```

Result: **171 passed**. The adapter tests cover retrieval, applied/fallback/failed rerank, NLI reorder, Memory Tree hit, flag-off/no-scope parity, out-of-scope redacted logging, MemorySaver and SQLite checkpoint persistence, HITL resume, an old checkpoint without the new keys, and stale rerank status after a new retrieval.

The graph tests have a negative control that disables `HybridRetrieverAdapter.project`. In that run, the retrieval parity assertion raises because the projection is absent; the out-of-scope expectation (`evidence_set is None`) would likewise fail because no hook writes the failure marker. Restoring the hook makes the tests pass. This demonstrates the assertions depend on the graph hook, not merely the adapter function.

## Not done

- Route wiring of `authorized_scope` (PR-4a).
- Consumers of `evidence_set` (Round 3).
- Production checkpoint migration (forbidden in this PR).

## Known limits (from agy review at e0cacd21)

- **Stage label when only NLI runs:** with `RERANK_ENABLED=0` and `NLI_ENABLED=1`, VerifyContext runs `LegacyRerankerAdapter`, so `evidence_set.stage` is `"rerank"` with `rerank_status=None`. This was accepted in the PR-3 spec. Telemetry that needs to tell rerank from NLI must check `rerank_status`.
- **Test coverage gaps:** HITL is tested only for approve-resume on the retrieval-only path, not for edit or reject. The old-checkpoint test resumes at ReviewGate, where no projected node runs. The memory parity test covers `query_with_memory_tree`, not the PR-1c routing branch. These are Round 3 test items, not open defects.
