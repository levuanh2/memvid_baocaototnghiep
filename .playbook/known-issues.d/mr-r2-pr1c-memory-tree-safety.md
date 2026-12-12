# Round 2 PR-1c — Memory Tree answered every question, cited stale evidence, and generated twice on timeout (2026-12-11)

Source: Modular RAG Round 1 audit (INV-01, GEN-01; `docs/research/modular-rag/`, PR #284).
Regression tests: `BE/tests/test_mr_pr1c_memory_tree_safety.py` (10 of 11 fail on `dd3427e1`).

## INV-01 — Memory Tree had no relevance gate (P0)

- **Symptom:** Memory Tree is the first path tried in production. It answered any question for which FAISS returned a node of an allowed source. FAISS always returns a nearest node, so "Thủ đô của Pháp là gì?" asked against a Python document was answered from the Python document's summary.
- **Root cause:** `query_with_memory_tree` computed `1/(1+d)` and sorted by it, but never compared it with anything. The squared L2 distance has no fixed scale across embedding models, so no constant threshold would have been right either.
- **Fix:**
  - `find_memory_candidates` (no LLM) is separated from `answer_from_memory_candidates` (one LLM call);
  - `memory_route_decision` decides between Memory Tree and hybrid before any LLM call:
    - with a calibrated threshold (`MEMORY_TREE_MIN_SIMILARITY` plus `MEMORY_TREE_THRESHOLD_IDENTITY` equal to the current embedding identity), similarity ≥ threshold goes to Memory Tree;
    - uncalibrated (today), only overview/main_points questions go to Memory Tree. Detail, fact, how, why and compare go to hybrid + rerank;
    - `MEMORY_TREE_ROUTE_POLICY=legacy` is the rollback switch;
  - `scripts/calibrate_memory_threshold.py` measures the threshold on a labelled dev fixture: lowest cut with precision ≥ 0.95 and at least 5 accepted questions.
- **Classifier fix included:** "Tài liệu này nói về gì?" was classified `fact`. Under the conservative gate that would have sent the most common overview question to hybrid. "nói về (gì|cái gì|điều gì|…)" now classifies as `overview`.
- **Cost note:** questions moved to hybrid add one FPT rerank call and no extra LLM call. Hybrid embeds the query once; Memory Tree also embedded it once.

## GEN-01 — Memory Tree evidence was not checked or shown

- **Root cause:** `chunk_refs` are frozen when the tree is built. After a reindex or delete, an id can point at a chunk of another document, and it was loaded and cited as if it belonged to the selected source. The graph put only `retrieved_chunk_ids` into state, so `_attach_evidence` showed no evidence for Memory Tree answers.
- **Fix:**
  - evidence chunks must exist in the current chunk index and belong to the allowed sources; others are dropped and logged `evidence_out_of_scope_dropped`;
  - Memory Tree answers return `evidence` (chunk id, stem, text). The graph projects it into `retrieved_chunks` / `retrieved_chunk_ids` / `retrieved_stems` / `retrieved_sources`, so the FE shows the passages actually used.

## Duplicate generation when Memory Tree hit the 15 s timeout

- **Root cause:** the whole `query_with_memory_tree` call, including generation, ran under `MEMORY_TREE_TIMEOUT_SEC=15` via `run_with_timeout`. On timeout the graph moved on to hybrid and generated again. Meanwhile the abandoned worker thread kept its HTTP call to the LLM running to the end: `ThreadPoolExecutor.shutdown(wait=False)` and `future.cancel()` cannot stop a running thread or an in-flight HTTP request. A slow provider was therefore billed twice for one question. The late answer was discarded; whether its tokens reach usage metering depends on the usage context still being open when it returns (not verified in Round 2).
- **Fix:** only the candidate phase (embedding + FAISS, no LLM) runs under the timeout. A timeout there abandons no generation. When the gate picks Memory Tree, generation runs exactly once, under the provider's own timeout. A generation error falls through to hybrid, which is the only remaining case with two generation attempts.
- **Not claimed:** nothing here cancels an HTTP request already in flight. The abandoned candidate thread can still finish one embedding call.

## Review fixes (Codex on 338abee1)

- **P1, topic summaries:** "Tóm tắt thủ đô của Pháp" is `overview`, so the first uncalibrated gate sent it to Memory Tree and answered from the selected Python document. The uncalibrated summary route now also requires the question to be **document-scoped**: it mentions the document (tài liệu, file, bài này, video, chương, …), or it is nothing but summary and filler words ("Tóm tắt", "Nội dung chính là gì?").
- **P2, evidence shown ≠ evidence used:** `build_human_context` puts at most 5 snippets (and fewer under its character cap) into the prompt, yet every `chunk_refs` id was returned as evidence. It now reports the chunks it used, and only those are returned and shown.
- **P2, classifier precedence:** the new "nói về gì" overview rule ran before the task keywords, so "So sánh A nói về gì và B nói về gì" became `overview`. It now applies only when no detail, locate, how, compare or why keyword is present.

## Review fixes, round 2 (Codex on 2d4a0be1)

- **P1, any document word passed the check:** `_DOC_REFERENCE` treated any document noun anywhere in the question as proof of scope. "Tóm tắt chương trình vũ trụ của NASA" matched `chương` and "Tóm tắt video games" matched `video`. `_is_document_scoped` now requires **every** word to be summary vocabulary, a document noun, a deictic word or a number. A single topic word sends the question to hybrid.
- **P2, shown text longer than prompt text:** the prompt got `t[:400]` while the evidence showed the whole chunk. `used_chunks` now stores the exact snippet.
- **P2, references to the selected source:** "Tóm tắt PDF này", "Tóm tắt nguồn đã chọn" and "Tóm tắt nó" are now in the vocabulary.
- Known limit: the vocabulary is a fixed list. Replace it with a classifier calibrated on a labelled dev set.

## Review fixes, round 3 (Codex on 7a6bf9c0), and the stop rule

- A document noun with no deictic word could be the topic itself ("Tóm tắt video về giáo trình"). A noun now counts as a reference to the selected source only:
  - with a deictic word (này / đó / đã chọn / nó / …);
  - or as a possessive "của <noun>" with no "về" after it ("Các ý chính của tài liệu là gì?").
- Format modifiers are summary vocabulary: ngắn gọn, bằng ba ý, gạch đầu dòng, ….
- **Stop rule:** this lexical gate has been through three review rounds, and each one finds a new phrasing. No lexical rule can decide scope completely.
  - Hybrid errors are safe: they cost one extra rerank call.
  - Memory Tree errors stay inside the selected sources: no scope leak, and still fewer than the pre-PR-1c policy, which answered every question from the tree.
  - The real fix is a calibrated `MEMORY_TREE_MIN_SIMILARITY` (`scripts/calibrate_memory_threshold.py`) on a labelled dev set (Round 3). Further lexical misses are recorded as known limits, not new rounds, unless one is a P1 (scope or security).
