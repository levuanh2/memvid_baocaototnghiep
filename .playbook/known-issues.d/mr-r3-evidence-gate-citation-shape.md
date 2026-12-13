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

## Review round (PR #311 review, 2026-12-13): citation variants, quadratic regex, unknown version

Found by the independent review of `5f5a1c0f` (REQUEST CHANGES). Behind
`RAG_EVIDENCE_GATE=1` (default off); nothing reached production.

- **P1-1 Symptom:** `Nguồn: doc_b, đoạn 5` without a bracket, NFD text, a fullwidth colon,
  a zero-width space inside `Nguồn`, `Nguon`/`doan` without diacritics, `{…}` brackets and
  `[Source: …]` all got `VERIFIED_PROVENANCE` next to an invented or out-of-scope citation.
  **Root cause:** the mention counter matched only `[Nguồn:` / `(Nguồn:` with an ASCII
  colon on raw text, so every other form was neither parsed nor counted.
  **Fix:** strip format (`Cf`) and default-ignorable characters, NFKC, strict-parse, then
  search what the parser did not consume, casefolded and diacritic-folded (`đ` → `d`), for
  `nguon`/`source(s)` + any colon. Any hit is `citation_unparsed` (UNVERIFIED).
- **P1-2 Symptom:** `"(Nguồn:" * 40000` (280 KB) took 121 s. **Root cause:** unbounded lazy
  stem `[^\])\n]+?` followed by `\s*`: each match start scanned to the end of the line.
  **Fix:** stem `{1,256}?` directly followed by `,` (stripped in code), ASCII digits
  `{1,12}`, no competing quantifiers; answers over 200 000 chars are not scanned
  (`answer_too_long_for_gate`); parse memoised so it runs once per request.
- **P2-1:** an unknown data version (delete in progress, Redis down) was informational,
  so the likeliest stale case was VERIFIED. Now `index_version_unknown` is UNVERIFIED.
- **Merge with #310 (found here):** the gate preferred `evidence_set["index_version"]`
  (PR-R3-05: `llm_cache.index_version`, no epoch, read after retrieval) over its own
  `data_version` token, so with `RAG_EVIDENCE_SET=1` every answer would be STALE. The
  gate now compares only its own token.
- **P2-2:** the follower path read `payload["answer"].strip()` before the flag check and
  raised on a non-str cached answer with the flag off. The flag is checked first.
- **P2-3/P2-4:** displayed entries are deduplicated and their text must be the item's text
  (or its prefix); the gate also runs for payloads without an answer (`answer_missing`).
- **Regression tests:** `BE/tests/test_mr_r3_evidence_gate.py` — every reviewer probe
  (`test_review_probe1_answer_citation_variants`, `test_review_probe2_*`,
  `test_review_probe3_follower_non_string_cached_answer`, `test_review_probe4_5_scan_is_linear`,
  `test_one_megabyte_answer_is_too_long_for_the_gate`), `test_answer_is_parsed_once_per_request`,
  `test_unreadable_data_version_is_unverified_not_stale`,
  `test_gate_filters_evidence_when_payload_has_no_answer`,
  `test_evidence_set_index_version_from_pr310_does_not_make_every_answer_stale`.
- **Prevention:** a gate over free text must normalise (NFKC, `Cf`, case, diacritics)
  before it decides that something is absent, and must fail closed on anything it sees
  but cannot parse. Bound every regex quantifier that runs on user- or model-controlled
  text and cap the input. Two version tokens with the same field name are not the same
  token: compare only values produced by the same function.
