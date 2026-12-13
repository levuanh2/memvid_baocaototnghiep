# Round 3 PR #318 — Publication boundary released fake citations the detector missed (2026-12-13)

Found by the independent review of PR #318 head `3ee075a7` (AI review, REQUEST CHANGES,
P1-1). Behind `RAG_EVIDENCE_GATE=1` (default off, set in no production config); nothing
reached production.

- **Symptom:** with the flag on, 42 citation spellings (FE chip links `[1](#cite:doc_b:5)`
  and `<a href='#cite:doc_b:5'>`, `**Nguồn**: doc_b, đoạn 5`, `Ngu&#7891;n:`, `Nguồn&#58;`,
  `Nguồnꓽ`, Cyrillic `о`, keyword-free `(doc_a, đoạn 99)` and others) got
  `VERIFIED_PROVENANCE`. Since #318 makes that verdict the only thing that releases
  answer text, the answer with a fake citation was published with status 200, labelled
  VERIFIED_PROVENANCE and written to chat history. A HITL edit containing such a citation
  was published the same way.
- **Root cause:** #318 moved all release authority onto the gate verdict but kept #311's
  answer-text detector, which only knew `(Nguồn: …, đoạn N)`, fullwidth and entity-encoded
  brackets, and `nguon`/`source` + a listed colon. A stronger detector existed only in an
  unpushed attempt whose publication policy was rejected. The boundary was sound; its
  input was weak. Also: `_CHUNK_TAG_RE` and both `_CITE_PREFIX_RE` copies were cubic on a
  failing match (review P2-1).
- **Fix (branch `final/mr-r3-evidence-gate`):** two layers. Structure (`610bdc7f`):
  publication releases only plain prose with the strict citations detached and returned as
  `answer_citations` records built from the matched evidence items; the FE renders the
  prose literally (no Markdown, no `processCitations`) and draws chips only from those
  records, so no text can become a link or a chip. Prose that holds `[`, `]`, `<`, `>`,
  `&`, `{`, `}`, `\` or `@` is withheld. Detection (`8819c70f`, combination round): chip-link
  parsing as FE `parseCiteHref`, character-reference decoding, markdown/HTML removal on
  detection copies, confusables, colon class, bounded keyword window, locator / label /
  footnote patterns; any hit withholds. Without detection, 23 of the 42 spellings still
  went out as VERIFIED prose naming an unselected document when the stem had no `_`.
  Bound the chunk-tag parsers (P2-1). Keep CRAG's fixed "not found" notice and the
  "documents still processing" notice as constants (P2-4).
- **Regression tests:** `BE/tests/test_mr_r3_evidence_gate_detection.py`
  (`test_pr318_review_bypass_list_is_closed`, strict xfails for forms still not detected,
  regex and scan timing), `BE/tests/test_mr_r3_evidence_gate_delivery.py` (Finalize, job
  result, history, `/query-status`, SSE, HITL preview and edit). Negative controls in the
  review `claude-delta-review-pr318.md`.
- **Prevention:** when a change gives one check sole release authority, re-review that
  check's recall against the output format the client actually renders (here the FE
  `#cite:` chip syntax and markdown/HTML decoding), and port probe matrices from earlier
  reviews as tests before relying on it. Bound every regex that can see document text.
- **Still open:** citation forms listed in `docs/research/modular-rag/round3/EVIDENCE-SAFETY-GATE.md`
  ("Still not detected"); false positives withhold correct answers (0.7% on 307
  answer-shaped corpus_v2 texts, synthetic, not model output);
  late-blocked drafts in the LangGraph checkpoint (P2-2) and unchecked history replay
  (P2-3).
