# Round 2 — Security invariants and regression tests

Each invariant has at least one offline test. A row marked **gap** has no automated test yet.

| ID | Invariant | Where it is enforced | Regression test(s) | PR |
|---|---|---|---|---|
| S1 | Evidence never names a document other than the one its text came from | `_project_parallel` (`query_graph.py`) | `test_post01_rerank_permutes_ids_stems_and_scores_together`, `test_post01_final_evidence_payload_names_the_right_document`, `test_nli_drop_maps_text_positions_back_to_chunk_positions`, `test_projection_that_empties_stems_also_resets_sources` | #285 |
| S2 | Memory Tree evidence comes only from allowed stems and live chunks | `find_memory_candidates` (`memory/tree.py`) | `test_stale_chunk_refs_into_another_document_are_dropped`, `test_memory_answer_returns_evidence_with_its_own_stems` | #289 |
| S3 | Evidence shown = text the model actually saw | `build_human_context(used_chunks=…)` | `test_evidence_shown_is_exactly_what_the_prompt_used`, `test_evidence_text_is_the_prompt_snippet_not_the_whole_chunk` | #289 |
| S4 | No cached answer outlives a delete, soft delete or reindex | `invalidate_query_caches`, `_cache_key_is_current` | `test_delete_routes_call_invalidation`, `test_reindex_mid_query_blocks_the_late_write`, `test_invalidate_drops_entries_and_blocks_in_flight_writes`, `test_cache_key_carries_both_index_versions` | #285 |
| S5 | An answer without evidence is never cached | Finalize, empty-retrieval reset | `test_empty_retrieval_answer_is_not_cached`, `test_memory_answer_without_evidence_is_not_cached` | #285 |
| S6 | Conversation history fails closed | `/query` history builder | `test_builder_failure_fails_closed` | #285 |
| S7 | A failed rerank never reports `applied` or injects scores | `rerank_texts_with_status`, rerank node | `test_rerank_provider_error_is_fallback_not_applied`, `test_graph_fallback_puts_no_scores_into_state`, `test_graph_node_exception_is_failed` | #285 |
| S8 | A scope object can only be built through the trusted factory; JSON is re-validated; `all_sources` never widens a protected scope | `AuthorizedScope` (`shared/interfaces/rag.py`) | `test_scope_factory_and_direct_constructor_guard`, `test_auth_protected_requires_user_and_nonpublic_cache`, `test_scope_json_roundtrip_revalidates` | #288 |
| S9 | An EvidenceSet cannot hold out-of-scope or duplicate items; a rerank cannot add or edit items | `EvidenceSet` | `test_evidence_set_rejects_out_of_scope_and_duplicate_ids`, `test_rerank_reorders_cuts_and_cannot_add_or_change_items` | #288 |
| S10 | Evaluation never calls a paid provider without an explicit flag; gateway is always refused | `evaluation/preflight.py` | `test_paid_provider_refused_by_default`, `test_paid_rerank_and_gateway_refused`, `test_provider_checked_before_index_identity`, `test_rerank_backend_pinned_to_local_cross_encoder` | #286 |
| S11 | Error summaries carry exception types, not question or document text | `evaluation/runner.py` | `test_adapter_exception_invalid_no_official_aggregate` | #286 |
| S12 | Checkpoint audit is read-only and never prints payloads | `scripts/checkpoint_lifecycle_report.py` | `test_readonly_connection_rejects_writes_and_vacuum`, `test_synthetic_db_report_counts_wal_freelist_immutability_and_no_payload_leak` | #287 |
| S13 | A timed-out Memory Tree search never starts a generation (the HTTP call itself is not cancelled) | two-phase memory node | `test_graph_candidate_timeout_never_starts_a_generation` | #289 |
| S14 | Do not enable Redis L2 while the generation bypass is open | operational | **gap**: documented in CACHE-INVALIDATION.md; needs a test once L2 carries the generation | — |
| S15 | Do not enable HITL in production before review | operational | **gap**: #291 (PR-3) adds HITL on/off parity tests for the projection only | #291 |
| S16 | Benchmarks do not bypass quota | operational | **gap**: no benchmark touches the production API in Round 2 (D1 not run) | — |
| S17 | Traces contain no raw question, document text, token or PII | OBSERVABILITY.md proposal | **gap**: no new production tracing enabled (brief) | #287 |

## How to run

```
# from BE/, eval venv
python -m pytest tests/test_mr_pr1a_correctness.py tests/test_mr_pr1c_memory_tree_safety.py \
  tests/test_rag_contracts.py tests/test_evaluation_integrity.py tests/test_checkpoint_lifecycle_report.py -q
```

Results for each PR are in its review file and in INTEGRATION-LEDGER.md.
