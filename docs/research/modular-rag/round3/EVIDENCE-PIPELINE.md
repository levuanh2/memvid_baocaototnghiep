# Round 3 PR-R3-05: EvidenceSet consumers behind parity checks

- **Base:** `integ/modular-rag` @ `c40aa2cd1d75ed8537efbf32a8c8918c35d908f3` (merged into the
  branch; work started on `3477adf8`, PR #308 and #309 merged in without conflicts).
- **Branch:** `feat/mr-r3-evidence-consumers`
- **Scope:** shadow consumers only. Local code and offline tests. No production host, file,
  service, index or data was read or changed. No model or provider call. Embedding model and
  production vector index unchanged. Production config unchanged: both flags stay off.
- **Verdict:** each stage can now be computed from the `EvidenceSet` of the stage before it and
  checked against the legacy lists. In the offline tests every stage reports `ok` on the
  normal paths, and every violation the owner listed is caught. The legacy lists stay the
  source of truth. **No claim about RAG quality is made**: no benchmark was run for this PR
  (NOT RUN: out of scope, parity changes no answer).

---

## 1. Flags

| Flag | Default | Effect |
|---|---|---|
| `RAG_EVIDENCE_SET` | `0` | PR-3 projection of legacy lists into `evidence_set` (Round 2, unchanged) |
| `RAG_EVIDENCE_PARITY` | `0` | PR-R3-05 shadow consumers. Effective only with `RAG_EVIDENCE_SET=1` and a route-built `authorized_scope` |

Neither flag appears in `render.yaml`, `docker-compose*.yml` or the `.env.example` files
(`test_flags_not_enabled_in_deploy_config`). With parity off, or the set flag off, or no
scope, the graph state and the `/query` payload are byte-identical to before
(`test_parity_off_and_on_leave_legacy_state_identical`, `test_parity_flag_alone_does_nothing`,
`test_parity_without_scope_does_nothing`, `test_evidence_set_only_output_unchanged_by_this_pr`,
`test_citation_parity_ok_through_finalize_job`).

## 2. What is recorded

- `evidence_set`: with parity on, the set **derived** by the consumers (not the PR-3 projection
  of the same node). `None` after a violation. It is not rebuilt from legacy lists later in
  the same pass, so a violation cannot be laundered by a later projection. A CRAG second
  retrieval starts a new set (new retrieval, new construction check).
- `evidence_parity`: `{stage: "ok" | code}`. Codes come from the closed set
  `evidence_parity.CODES`; `_record` rejects anything else, so no text, question or document
  content can enter it. A violation is sticky: a later `ok` (CRAG second pass) never overwrites it.
- `context_evidence_ids`: chunk ids of the items the context was built from. Ids only.
- Logs: `evidence_parity_violation stage=<stage> code=<code>` and
  `evidence_parity_failed stage=<stage> exception=<TypeName>`. No message text.

`evidence_parity` and `context_evidence_ids` are declared in `QueryState`, so they survive the
SQLite checkpointer and a HITL pause/resume (`test_parity_keys_survive_sqlite_checkpoint`,
`test_hitl_resume_keeps_parity`). A consumer that raises records `parity_error` and the node
output is returned unchanged (`test_parity_error_keeps_legacy_output`).

## 3. Stages, in order

| # | Stage | Hook | Derivation | Violation codes | Status |
|---|---|---|---|---|---|
| 1 | construction | after `RetrieveFAISS`, after a Memory Tree hit | PR-3 projection; `to_legacy_lists(set)` must equal the legacy chunk, id, stem and source lists; live index version recorded | `projection_failed`, `construction_mismatch` | ok in tests |
| 2 | rerank | after `RerankDocuments` | each legacy output item matched by `chunk_id` to the prior set; `prior.then_rerank(indices, scores, status)` (or `reorder_by` when the node returned early) | `added_item`, `edited_item` (text or stem), `rerank_mismatch`, `no_prior_set` | ok in tests (applied, fallback, failed) |
| 3 | filter | after `VerifyContext` (NLI) | `prior.reorder_by(kept)`, stage `"filter"`; kept must be a subset in the prior order | `filter_added_item`, `filter_edited_item`, `filter_reordered`, `filter_mismatch` | ok in tests |
| 3 | grade | after `GradeDocuments` (CRAG) | same as filter; grading drops nothing today, so it is the identity | same codes, key `grade` | ok in tests |
| 4 | context | after `ContextBuilder` | context string rebuilt from item texts with the same rule (`CTX_MAX_CHUNKS`=18, `MAX_CONTEXT_CHARS`=5000, strip, skip empty, stop at the char budget, join `"\n\n---\n\n"`) | `context_mismatch` | ok in tests, incl. truncation |
| 5 | citation | `main._finalize_query_job`, after `_attach_evidence` | payload `sources` and `chunks` must lie inside the set; when `_attach_evidence` built them, they must equal citations computed from the items (first 12, prefix stripped, 600-char snippet) | `citation_outside_set`, `citation_mismatch` | ok in tests, with and without source tags |
| 6 | serialization | after `Finalize` | `from_dict(json(to_dict))` equals the set and its dict; payload sources are a subset of set stems | `roundtrip_loss`, `roundtrip_invalid`, `payload_source_outside_set` | ok in tests |
| 6 | index_version | after `Finalize` | set version vs `llm_cache.index_version()` now | `stale_index_version`, `index_version_unknown` | ok in tests; stale case caught |

The reranker and filters may only reorder, cut or score. An item not in the prior set, or an
item whose text or stem changed, is a violation even if the PR-3 projection of the same node
would have accepted it (`test_graph_edit_by_legacy_projection_is_caught`).

## 4. Index version

`legacy_embedding_id` is a FAISS row id and is not durable across index rebuilds. The contract
now carries an optional `index_version` on `EvidenceSet` and on each `EvidenceItem` that has a
`legacy_embedding_id` (Memory Tree items have none and carry no version).

- Backward compatible: `to_dict` omits the key when it is `None`, so dicts written before this
  PR are unchanged and load with `index_version=None` (`test_index_version_roundtrip_and_old_dict_compat`).
- An item version that differs from the set version is rejected by the contract.
- `reorder_by` and `then_rerank` keep the version.
- The live value is `llm_cache.index_version()` (a stat of `index.json` and the Memory Tree
  files, the same value the answer cache keys on). The cache epoch from PR #308
  (`data_version`) is deliberately not part of it: a soft delete moves the epoch but does not
  renumber FAISS rows.

## 5. What parity proves, and what it does not

Proves, for the paths the tests run:
- the evidence set carries the same texts, ids, stems and scores in the same order as the
  legacy lists at each stage, so a consumer that read the set would see what the legacy code saw;
- rerank and filters selected existing evidence only;
- the shown citations stay inside the set (security invariant 4 in `14-SECURITY-INVARIANTS.md`);
- the set survives JSON, checkpoint and HITL resume;
- an index rebuild between retrieval and Finalize is detected.

Does not prove:
- anything about answer quality, retrieval quality or citation correctness against the
  answer text;
- that the legacy lists are right; parity is agreement, not truth;
- production behaviour: no production run, no production traffic, no live index.

## 6. Limits

- With `USE_LC_QA_CHAIN=0` generation calls `summarize_results` on `retrieved_chunks`, not
  on `context`; the context check then covers a string generation does not use (the lists it
  does use are covered by stages 2 and 3). With an empty context the default chain joins all
  chunks untruncated; that fallback is not rebuilt.
- The context rule and the citation prefix regex are copied into `evidence_parity.py` on
  purpose: a drift in either copy shows as a mismatch, but the copy must be updated with the
  legacy code.
- Citation parity runs on the `/query` and `/query-resume` finalize path only; a single-flight
  or cache serve has no `evidence_set` and is not checked.
- `index_version()` returns `"0"` for a missing `index.json`; two missing reads compare equal.
- The stale check compares two points in time (construction and Finalize); a rebuild and
  rollback in between is not seen.
- Parity results are recorded in state and logs only; nothing aggregates them yet.

## 7. Still legacy source of truth

Retrieval, rerank, NLI, CRAG grading, context, generation, citations in the payload, cache
keys and cache writes all still read the legacy lists. No consumer output is fed back. Moving
any of them to read `evidence_set` is a later step and needs parity data from real runs first.

## 8. Review notes on the earlier draft of this PR

An earlier draft changed `rag_adapters.project_evidence` to drop legacy rerank scores at the
retrieval stage, describing stale scores on a CRAG second pass as a bug. That state is not
reachable: `RewriteQuery` clears `rerank_scores` before the second `RetrieveFAISS`. The change
was reverted so PR-3 behaviour is unchanged; `test_pr3_projection_still_rejects_stale_rerank_scores`
pins the PR-3 behaviour and `test_crag_second_pass_chain_stays_ok` covers the real path. No
bug was fixed in this PR, so no known-issues entry is added.

## 9. Tests

Run in `BE/` with `branch-env.sh` (Postgres `studymap2_test`, Redis db 1), Python 3.11:

- `tests/test_mr_r3_evidence_consumers.py`: **43 passed**.
- Negative control: with `evidence_parity.run_stage` returning `{}` (hooks disabled),
  **21 of 43 fail**; the rest are unit tests of the consumer functions and contract.
- Related: `test_rag_contracts.py test_mr_pr3_adapters.py test_crag_graph.py test_rerank_graph.py
  test_hitl_graph.py test_query_resume_endpoint.py`: 58 passed.
- Full suite after the merge (`python -m pytest -q --timeout=60 --timeout-method=thread -p no:cacheprovider`):
  **3922 passed, 103 skipped, 1 xfailed, 0 failed** (250.8 s).
- `git diff --check`: clean.
