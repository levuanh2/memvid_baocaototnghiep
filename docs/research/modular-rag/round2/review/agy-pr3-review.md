# PR-3 (`feat/mr-pr3-adapters`) Review

- **Commit reviewed:** `e0cacd21351695198d5242885ace946749d9d7e8` (`e0cacd21`, reviewed via `git show e0cacd21` in `E:\memvid_NCKH\MemVid_BaoCaoTotNghiep\.worktrees\mr-pr3`; 6 files changed, +316 / -4: `.playbook/lessons-learned.d/mr-r2-pr3-adapters.md`, `BE/app/graphs/query_graph.py`, `BE/app/graphs/rag_adapters.py`, `BE/app/graphs/state.py`, `BE/tests/test_mr_pr3_adapters.py`, `docs/research/modular-rag/round2/ADAPTER-PARITY.md`)
- **Spec:** `task_r2_codex_pr3.md`
- **Pytest command (`BE/` with `C:\Users\Vu Anh\.venvs\studymap-eval\Scripts\python.exe`):**
  `python -m pytest tests/test_mr_pr3_adapters.py tests/test_rag_contracts.py tests/test_crag_graph.py tests/test_rerank_graph.py -q`
  Result: **`44 passed, 1 warning in 10.26s`**

**Verdict:** **APPROVE** *(with 1 P2 non-canonical stem edge case and 3 defensive nits)*

---

## 1. Focus Checklist Verification

| Focus Area | Assessment | Observed Behavior / Evidence |
|---|---|---|
| **1. `RAG_EVIDENCE_SET` off / absent scope is byte-identical** | **Verified** | `BE/app/graphs/rag_adapters.py:24-25` returns `None` whenever `RAG_EVIDENCE_SET != "1"` or `authorized_scope is None`. `query_graph.py:1168-1173` (`_project_after`) returns `out` unchanged when `patch is None`. Confirmed by `test_retrieval_parity_and_flag_absence` (`test_mr_pr3_adapters.py:47-58`): neither `"evidence_set"` nor any state change appears when flag is off or scope is absent. |
| **2. Scope only from `state["authorized_scope"]` via `from_json`** | **Verified** | `rag_adapters.py:24-27` passes `state_after_update["authorized_scope"]` directly to `AuthorizedScope.from_json(...)`. The graph/adapters never construct scope from `selected_sources` or `retrieved_sources`; `BE/app/main.py`, `BE/shared/interfaces/rag.py`, and `wiring.py` are untouched. |
| **3. Projection failures never mutate legacy keys or fail requests; logs leak no text** | **Verified** | `rag_adapters.py:26-39` catches out-of-scope stems (`_scope_violation_count`) and `(ValueError, TypeError)`, emits only `evidence_scope_violation stage=%s count=%d` or `evidence_projection_failed stage=%s exception=%s` (zero query/chunk/stem text or raw exception strings), leaves legacy keys intact, and writes `{"evidence_set": None}`. Confirmed by `test_out_of_scope_is_non_fatal_and_redacted` (`113-122`) and `test_length_mismatch_does_not_change_legacy` (`138-147`). |
| **4. `_project_after` `out` vs `{**state, ...}` across all wrapped node paths** | **Verified** *(see Nit-1)* | Audited every `return` in all 4 wrapped nodes: `retrieve_memory_node` (`query_graph.py:320, 324, 349, 368, 385, 390, 394`), `retrieve_faiss_node` (`462, 487, 503`), `rerank_documents_node` (`515, 588, 595`), and `verify_context_node` (`619, 641, 660, 664`). Every success, empty, timeout, filter, and exception path returns `{**state, ...}`, while `CacheLookup` is unwrapped and routes directly to `Finalize`/`ReviewGate` (`_boc_huy` cancels outside `_project_after`). Passing `{**state, **out}` in `_project_after` is still safer long-term (**Nit-1**). |
| **5. `to_legacy_lists` parity vs legacy keys per stage** | **Verified with P2-1 edge case** | Verified across retrieval (`RetrieveFAISS` normal, empty, and `INCLUDE_CHUNK_SOURCE_TAGS=1`), rerank (`applied`, `fallback`, `failed`, and CRAG 2-round retry), NLI (`VerifyContext`), and Memory Tree hits (`RetrieveMemory`). `to_legacy_lists()` matches legacy `retrieved_chunks`, `retrieved_chunk_ids`, `retrieved_stems`, `rerank_scores`, `retrieved_sources`, and `rerank_status` cleanly when stems are pre-canonicalized (see **P2-1** for non-canonical `video_stem`). |
| **6. Stale `rerank_status` across retrieval/CRAG retries** | **Verified** *(see Nit-2)* | `rag_adapters.py:33` sets `legacy["rerank_status"] = state_after_update.get("rerank_status") if stage == "rerank" else None`. Both `test_retrieval_projection_clears_stale_rerank_status` (`150-158`) and a 2-round CRAG probe ending in empty Round-2 retrieval confirm `HybridRetrieverAdapter` forces `rerank_status=None` in `evidence_set` even when `RewriteQuery` leaves Round-1 `state["rerank_status"] = "applied"` untouched. |
| **7. `LegacyMemoryAnswer` gating condition** | **Verified** | `rag_adapters.py:54-59` runs `project_evidence(..., "memory")` only when `runtime_path == "memory_tree"` and `bool(state_after_update.get("done"))`, returning `None` on misses, timeouts, filters, or errors so later retrieval/rerank nodes set `evidence_set`. *(If a hit ever supplies `evidence_chunk_ids` without `"evidence"` items at `query_graph.py:376-387`, projection fails closed to `evidence_set=None` safely.)* |
| **8. Checkpoints (`MemorySaver` + SQLite), HITL on/off interrupt/resume, old checkpoints** | **Verified** *(see Nit-3)* | `test_checkpoint_persists_evidence` (`161-177`) checks both `MemorySaver` and `sqlite_saver_from_path`, verifying `get_state(cfg).values["evidence_set"]` equals a checkpointer-less run. `test_hitl_resume_matches_off` (`179-192`) genuinely pauses (`assert on.get_state(cfg).next`) and resumes via `Command(resume={"action": "approve"})`, matching `HITL_ENABLED="0"` on legacy lists + `evidence_set`. `test_old_checkpoint_resumes_without_new_keys` (`195-207`) pauses in `RAG_EVIDENCE_SET="0"` SQLite and resumes cleanly under `RAG_EVIDENCE_SET="1"`. |

---

## 2. Findings Table

| ID | Severity | Location | Failure Scenario / Issue | Suggested Fix |
|---|---|---|---|---|
| **P2-1** | **P2** | `BE/app/graphs/query_graph.py:379-384, 480-484`; `BE/app/graphs/rag_adapters.py:32-35` | `retrieve_faiss_node` (`480-484`) and `retrieve_memory_node` (`379-383`) copy raw `stem` into both `retrieved_stems` and `retrieved_sources` without calling `canonical_source_stem()`, whereas `EvidenceSet.from_legacy_lists` (`shared/interfaces/rag.py:259-260`) canonicalizes `stems` before checking `sources != list(dict.fromkeys(canonical_stems))`. Observed in graph probe (`StubChunk("t", "Doc Alpha.pdf", 1)`): `_scope_violation_count` passes (`scope.allows("Doc Alpha.pdf")` is `True`), then `HybridRetrieverAdapter.project` logs `evidence_projection_failed stage=retrieval exception=ValueError` and sets `evidence_set=None` even though production/test stems may contain `.pdf` or uppercase letters. | Normalize `retrieved_sources` (or build `legacy["retrieved_sources"] = list(dict.fromkeys(canonical_source_stem(s) for s in stems if canonical_source_stem(s)))` inside `rag_adapters.py` while still checking raw parity carefully, OR ensure legacy ingest/mocks emit canonical stems before Round 3 consumers rely on `evidence_set`). |
| **Nit-1** | **nit** | `BE/app/graphs/query_graph.py:1168-1173` | `_project_after` passes `out` directly to `adapter.project(out)` instead of `{**state, **out}`. Every wrapped node currently returns `{**state, ...}` on all paths, so nothing breaks today, but a future refactor converting any node to return a partial LangGraph diff dict (e.g. missing `"authorized_scope"` or `"rerank_status"`) would silently suppress or misproject `evidence_set`. | Compute `merged = {**state, **out}` before `adapter.project(merged)` and return `{**out, **patch}` if `patch is not None` else `out`. |
| **Nit-2** | **nit** | `BE/app/graphs/query_graph.py:1231`; `BE/app/graphs/rag_adapters.py:48-51` | When `RERANK_ENABLED=0` and `NLI_ENABLED=1`, `VerifyContext` runs `LegacyRerankerAdapter`, which tags `evidence_set["stage"] == "rerank"` (`rerank_status=None`) even though reranking is disabled (observed in probe). | Acceptable per `task_r2_codex_pr3.md:21`, or pass `stage="nli"` from `VerifyContext` if downstream telemetry distinguishes rerank vs NLI stages. |
| **Nit-3** | **nit** | `BE/tests/test_mr_pr3_adapters.py:103-110, 179-207` | (a) `test_hitl_resume_matches_off` tests `HITL` `approve` on retrieval-only (`RERANK_ENABLED=0`, `NLI_ENABLED=0`) and checks `evidence_set` after resume rather than also checking `on.get_state(cfg).values["evidence_set"]` at pause or `edit`/`reject` resume; (b) `test_old_checkpoint_resumes_without_new_keys` writes its baseline with `HEAD` under `RAG_EVIDENCE_SET="0"` pausing at `ReviewGate` (no `_project_after` node runs during resume); (c) `test_memory_hit_parity` covers `query_with_memory_tree` rather than PR-1c's 2-phase `find_memory_candidates` + `answer_from_memory` path. | Optionally add assertions for paused `get_state(cfg).values["evidence_set"]`, `RERANK_ENABLED=1` HITL resume, and a 2-phase PR-1c memory hit parity test. |

---

## 3. Verdict Rationale

**APPROVE.** Commit `e0cacd21` implements `PR-3a/b/c` cleanly inside the scoped files (`query_graph.py`, `rag_adapters.py`, `state.py`, tests, docs, playbook) with zero route/contract edits, byte-identical flag-off behavior, strict route-scope-only `from_json` validation, fail-closed non-fatal error handling with text-free logs, full `{**state, ...}` returns across every wrapped node path, safe stale-`rerank_status` isolation across CRAG retries, checkpoint/HITL/legacy-resume compatibility, and **`44 passed, 1 warning in 10.26s`** on the targeted test suite. **P2-1** (non-canonical `video_stem` vs `from_legacy_lists` `retrieved_sources`) is non-fatal today (logs `evidence_projection_failed`, sets `evidence_set=None`, preserves legacy behavior) and should be kept in view or resolved before PR-4/Round 3 consumers depend on `evidence_set`.

---

## Delta review at a5c5a7f6

- **Commits reviewed:** `95fab3bd` (code fix), `9be33376` (merge `origin/integ/modular-rag` including PR #289 `f35888ae`), and `a5c5a7f6` (docs update) on `E:\memvid_NCKH\MemVid_BaoCaoTotNghiep\.worktrees\mr-pr3` (PR #291).
- **Re-test command (`BE/` with `C:\Users\Vu Anh\.venvs\studymap-eval\Scripts\python.exe`):**
  `python -m pytest tests/test_mr_pr3_adapters.py tests/test_rag_contracts.py tests/test_crag_graph.py tests/test_rerank_graph.py -q`
  Result: **`45 passed, 1 warning in 11.89s`** (44 prior tests + new `test_non_canonical_stems_still_project`).

| Prior ID | Status | Verified Evidence in `95fab3bd` / `a5c5a7f6` |
|---|---|---|
| **P2-1** | **FIXED** | `BE/app/graphs/rag_adapters.py:37-40` canonicalizes `legacy["retrieved_sources"]` in first-appearance order using `canonical_source_stem` *after* `_scope_violation_count(scope, state_after_update)` runs (`28-31`). Legacy state keys remain untouched; covered by `test_non_canonical_stems_still_project` (`BE/tests/test_mr_pr3_adapters.py:210-220`). |
| **Nit-1** | **FIXED** | `BE/app/graphs/query_graph.py:1173` updates `_project_after` to pass `{**state, **out}` into `adapter.project(...)`, ensuring partial-update nodes preserve `authorized_scope` and `rerank_status`. |
| **Nit-2** | **ACCEPTED-LIMIT** | `docs/research/modular-rag/round2/ADAPTER-PARITY.md:33` documents explicitly that `VerifyContext` emits `stage="rerank"` with `rerank_status=None` when `RERANK_ENABLED=0` and `NLI_ENABLED=1` (consistent with the PR-3 spec; check `rerank_status` to separate NLI-only stages). |
| **Nit-3** | **ACCEPTED-LIMIT** | `docs/research/modular-rag/round2/ADAPTER-PARITY.md:34` logs the remaining HITL (`edit`/`reject`, rerank/memory), old-checkpoint non-projected resume, and two-phase PR-1c memory parity test additions as Round 3 follow-up items rather than blocking defects. |

### Scope Canonicalization Security Check (`rag_adapters.py:17-42`)
- Verified `_scope_violation_count(scope, state_after_update)` (`17-20`) executes at lines `28-31` **before** `legacy["retrieved_sources"]` canonicalization (`37-40`) and inspects every entry of `state["retrieved_stems"]` directly via `scope.allows(stem)` (which canonicalizes internally and checks `source_stems`).
- Verified by probe on allowed `["Doc Alpha.pdf"]` with `retrieved_stems=["Doc Alpha.pdf", "Doc Beta.pdf"]`: `_scope_violation_count` returns `1` and `project_evidence` logs `evidence_scope_violation stage=retrieval count=1` and returns `{"evidence_set": None}` before reaching canonicalization or `EvidenceSet.from_legacy_lists` (which also re-checks `scope.allows`). Canonicalizing `retrieved_sources` cannot hide an out-of-scope stem.

### Delta Verdict

**APPROVE.** `P2-1` and `Nit-1` are cleanly fixed, `Nit-2` and `Nit-3` are accurately documented as accepted limits in `ADAPTER-PARITY.md`, canonicalization preserves `_scope_violation_count` fail-closed enforcement, and **`45 passed, 1 warning in 11.89s`** pass without regression.
