# PR #289 review — `338abee1` against `dd3427e1`

**Verdict: REQUEST_CHANGES**

## Findings

1. **P1 — An unrelated summary question still reaches Memory Tree.** `BE/app/domains/memory/tree.py:1025` routes every `overview` or `main_points` question to Memory Tree when no calibrated threshold is configured, regardless of `best_similarity`. For a selected Python document, “Tóm tắt thủ đô của Pháp” is classified `overview`; FAISS supplies its nearest Python node, and the graph generates from that node even if it is very distant. The new test covers an irrelevant *fact* question only, so it does not exercise this path. The default uncalibrated policy does not establish the stated relevance safety invariant. Require a relevance check for these types, or make the no-threshold route fall through to hybrid.

2. **P2 — The displayed evidence can include chunks never sent to generation.** `BE/app/domains/memory/tree.py:1185,1201` passes all candidate chunks to the answer result, but `build_human_context` includes at most five snippets (`tree.py:1265`, and may stop earlier at its character cap). `BE/app/graphs/query_graph.py:320-330` projects all returned chunks and IDs into state; `_attach_evidence` then exposes up to twelve. A document node with six or more chunk refs shows passages 6–12 as evidence although the model saw only the first five. Project the exact chunks placed in `human_context`, or explicitly distinguish supporting source passages from prompt evidence.

3. **P2 — The classifier override changes detail and comparison questions into overview routing.** `BE/app/domains/memory/tree.py:797-801` checks the unanchored “nói về gì” expression before the existing detail/compare/why rules. For example, “So sánh A nói về gì và B nói về gì” now becomes `overview`, takes document-only retrieval and, with no threshold, generates from Memory Tree; previously it was `compare` and the new gate would send it to hybrid. “Phân tích chi tiết phần A nói về gì” has the same problem for `detail`. Constrain the new expression to a standalone overview request or give task-specific intent precedence.

## Checks and scope

- The calibrated threshold is compared only when its identity string matches the current provider/model/strategy (`tree.py:1014-1024`). `choose_threshold` correctly examines distinct similarity cuts from low to high, includes ties, and stops when support cannot be met. No math finding.
- Candidate evidence IDs are checked against current `index.json` metadata and filtered by allowed source stem (`tree.py:1140-1152`). For authenticated `/query`, an empty user selection is expanded to all owned stems; a user with none receives a nonmatching sentinel (`main.py:1590-1615`). No cross-owner finding on this route.
- The production graph wires both candidate and answer functions. Candidate timeout and hybrid route start no Memory Tree generation; a successful hit starts one. Generation errors can still attempt a hybrid answer, as documented. The projected `retrieved_chunks`, IDs, and stems align for the production answer shape; `_attach_evidence` reads those lists consistently (`main.py:2000-2043`).
- Permitted command: `C:\Users\Vu Anh\.venvs\studymap-eval\Scripts\python.exe -m pytest tests/test_mr_pr1c_memory_tree_safety.py tests/test_crag_graph.py tests/test_evaluation_harness.py -q` from `BE/`: **26 passed, 1 skipped**. `git diff dd3427e1..338abee1 --check`: clean.

CODEX PR1C REVIEW DONE.

## Delta review 2d4a0be1

**Verdict: REQUEST_CHANGES**

1. **P1 — An unrelated topic summary can still enter Memory Tree.** `BE/app/domains/memory/tree.py:1007-1035,1052` treats the presence of *any* document reference as proof that the whole question is about the selected document. The regex includes `chương`, so “Tóm tắt chương trình vũ trụ của NASA” (a summary of NASA's space program against an unrelated Python document) is classified `overview` and `_is_document_scoped` returns true because `chương` is the first word of `chương trình`. “Tóm tắt video games” similarly matches `video`. No similarity check runs in the uncalibrated route; the nearest unrelated node is still sent to generation. A document reference needs to identify the selected source in context, rather than match an arbitrary word in a topic.

2. **P2 — Reported evidence still contains text outside the prompt.** `BE/app/domains/memory/tree.py:1285-1291` records each *whole* chunk in `used_chunks`, while the prompt receives only `t[:400]`. `answer_from_memory_candidates` later returns each chunk's full text (`tree.py:1224-1235`), and `_attach_evidence` displays up to 600 characters. For a 600-character chunk, characters 401–600 appear as cited evidence although the generator never saw them. The new test uses short chunks and misses this. Record the exact snippet used, with its ID and stem, for the evidence projection.

3. **P2 — Common references to the selected item still fall through to hybrid.** `BE/app/domains/memory/tree.py:1019-1035` does not recognize “Tóm tắt PDF này”, “Tóm tắt nguồn đã chọn”, or “Tóm tắt nó”: the remaining tokens are outside `_SUMMARY_FILLER` and no `_DOC_REFERENCE` matches. These are document-scoped requests, so the new conservative gate sends them to hybrid. This is a quality and latency regression relative to the intended document-summary route; include these reference forms or use the selected source context to resolve them.

The moved “nói về gì” rule now preserves the tested compare/detail/why phrases. The answer's evidence IDs and graph lists are aligned for the returned chunks, and the candidate-timeout behavior is unchanged. The permitted pytest command from `BE/` completed with **37 passed, 1 skipped**. The exact delta was inspected with `git diff 338abee1..2d4a0be1`; the PR worktree was clean at `2d4a0be1`.

CODEX PR1C DELTA DONE.

## Delta review 2

**Reviewed:** `2d4a0be1..7a6bf9c0`  
**Verdict: REQUEST_CHANGES**

1. **P2 — Topic summaries composed of vocabulary words still pass the default safety gate.** `BE/app/domains/memory/tree.py:1009-1035,1052` accepts every word in `_DOC_SCOPED_VOCAB` independently, with no check that the document noun refers to the selected source. “Tóm tắt video về giáo trình” against an unrelated Python document is `overview`, and every token is allowed (`tóm`, `tắt`, `video`, `về`, `giáo`, `trình`); `_is_document_scoped` returns true and the uncalibrated route generates from the nearest node. The new tests use topics containing a word outside the allowlist. A topic phrase built from document nouns needs to fall through unless it clearly refers to the selected item; alternatively require calibrated similarity before generation.

2. **P2 — A normal summary modifier sends a document request to hybrid.** At the same lines, “Tóm tắt tài liệu này ngắn gọn” is plainly about the selected document, but `ngắn` and `gọn` are absent from the vocabulary, so it fails the document-scoped gate. “Tóm tắt tài liệu này bằng ba ý” fails on `bằng`/`ba`. This costs the extra hybrid retrieval and rerank and defeats the intended default summary route. The fixed vocabulary needs common output-format modifiers or a structure-aware rule; adding individual words alone can create more false positives like finding 1.

The delta **does fix** the previous evidence issue: `used_chunks` now stores the exact 400-character snippet, and answer evidence IDs derive from that same list. The earlier “NASA”/“video games” examples go hybrid, and the added PDF/selected-source pronoun examples go Memory Tree. The permitted pytest command from `BE/` completed with **47 passed, 1 skipped**. The PR worktree was clean at `7a6bf9c0`.

CODEX PR1C DELTA2 DONE.

## Delta review 3

**Reviewed:** `7a6bf9c0..42c02a74` against the PR-1c baseline `dd3427e1`  
**Verdict: APPROVE** for D5's minimal INV-01/GEN-01 mitigation.

The changed gate now rejects the delta-2 topic example without a deictic reference and accepts the added document-summary modifiers. I found no P0/P1 scope, security, evidence-integrity, or timeout regression. Candidate evidence is still filtered against live chunk metadata and the allowed stems; under protected `/query`, an empty selection resolves to owned stems or a nonmatching sentinel. The answer exposes only the prompt snippets and derives IDs from that same evidence list. The production graph times out candidate search before generation and generates once on a Memory Tree hit.

**Known limit, not a blocker under the stated stop rule:** vocabulary and deictic matching cannot prove semantic relevance. A deictic phrase can still refer to a topic other than the selected source, and an unfamiliar document-summary modifier can fall through to hybrid. The former stays within selected sources and is narrower than the pre-PR policy; the latter takes the safe hybrid path. Calibrating a similarity threshold on labelled data remains the Round 3 remedy.

The permitted pytest command from `BE/` completed with **53 passed, 1 skipped**. `git diff 7a6bf9c0..HEAD --check` was clean. The PR worktree was clean at `42c02a74`.

CODEX PR1C DELTA3 DONE.
