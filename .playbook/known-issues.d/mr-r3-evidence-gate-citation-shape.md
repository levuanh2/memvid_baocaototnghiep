# Round 3 PR-R3-06 — Evidence gate draft missed the citation shape the prompt asks for (2026-12-13)

Found while finishing the uncommitted PR-R3-06 draft, before it was committed. Nothing
reached `integ/modular-rag` or production; the gate is behind `RAG_EVIDENCE_GATE=1`
(default off).

- **Symptom:** an answer whose text cited a chunk id the retriever never returned could
  still get `VERIFIED_PROVENANCE`, so the payload showed evidence next to an invented
  citation.
- **Root cause:** the draft parsed answer-text citations only in the chunk-tag shape
  `[Nguồn: stem, đoạn N]` (square brackets, stem without commas). The generation prompt
  (`BE/app/clients/llm_factory.py`, "Quy tắc trích dẫn") tells the model to write
  `(Nguồn: tên_file, đoạn N)` in parentheses, so real citations were never checked.
  A stem containing a comma (`Report, 2024.pdf`) also failed to parse and was skipped.
- **Fix:** `evidence_gate._ANSWER_CITE_RE` reads both bracket shapes and stems with
  commas. Every `[Nguồn:` / `(Nguồn:` mention that cannot be parsed (ranges `5-7`, no
  `đoạn`) is counted as `citation_unparsed` and forces `UNVERIFIED`: a citation the gate
  cannot read is a citation it cannot verify.
- **Other draft defects fixed in the same pass:** a Memory Tree summary answer with no
  chunk evidence was `INSUFFICIENT_EVIDENCE` (owner rule: `UNVERIFIED`); an exception in
  the `/query` payload wiring (`main._apply_evidence_gate`) was not caught and could leave
  the job unfinished, now it withholds evidence with `INVALID_SCOPE`; two tests used data
  that could not pass (scope without the item's canonical stem; `chunks=[]` replaced by
  the default chunk through `or`).
- **Regression tests:** `BE/tests/test_mr_r3_evidence_gate.py`
  (`test_answer_text_citations_are_checked`, `test_answer_text_citation_stem_with_comma_is_read`,
  `test_memory_tree_summary_without_chunks_withholds_evidence`,
  `test_main_wiring_fails_closed_and_still_finishes_the_job`).
- **Prevention:** a checker for model output must parse the format the prompt asks for,
  not the format the system writes into the context. Read the prompt text before writing
  the parser, and treat anything citation-like that does not parse as unverified.
