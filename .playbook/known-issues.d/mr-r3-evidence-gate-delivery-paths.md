# Round 3 PR-R3-06 — Evidence gate: missed citation forms and a verdict not enforced on every path (2026-12-13)

Found by the PR #311 delta review (internal, AI) and an independent static Codex review
(AI) of `ae5ee601`. Behind `RAG_EVIDENCE_GATE=1` (default off, set in no production
config); nothing reached production. Final behaviour: branch `final/mr-r3-evidence-gate`
(PR #318 publication boundary with checked publication from `610bdc7f`, plus the detector
ported from the unpushed `8819c70f`).

## P1-A: citation mentions the detector missed

- **Symptom:** `**Nguồn**: doc_b, đoạn 5`, `Nguồn tham khảo: …`, `Nguồn - …`, a markdown
  table cell, `Ngu&#7891;n:`, `Ngu<b>ồ</b>n:`, Cyrillic/Greek look-alike letters, more
  colon look-alikes and the FE's own chip link `[1](#cite:doc_b:5)` all got
  `VERIFIED_PROVENANCE` next to an out-of-scope or invented citation. The FE renders them
  as a citation (react-markdown decodes references and drops emphasis; `#cite:` becomes
  a chip).
- **Root cause:** the mention detector needed the literal word followed directly by a
  colon from a fixed list, on text that still held markup, references and look-alikes;
  `#cite:` links were not read at all.
- **Fix (`BE/app/graphs/evidence_gate.py`):** on detection copies only: `html.unescape`
  (2 passes), HTML tags removed (second copy), markdown marks removed, confusables mapped
  to Latin, NFKC, `Cf` removed, casefold, diacritics folded. A `nguon`/`source` word
  followed on the same line within 64 characters by a digit or any colon look-alike is
  `citation_unparsed`. `#cite:` links are parsed exactly as FE `parseCiteHref` does and
  checked as citations (out-of-scope stem → `INVALID_SCOPE`, unknown id → `UNVERIFIED`);
  any other `#cite` + colon is a mention. Keyword-free forms (`, đoạn N` locators,
  citation labels with a number, `[^x]:` footnotes) added in the combination round.
- **Regression tests:** `BE/tests/test_mr_r3_evidence_gate_detection.py`.

## P1-B: the verdict was applied to one payload, not to every path

- **Symptom:** with the flag on, an `INVALID_SCOPE` answer still had its text shown,
  streamed as tokens over SSE, shown as the HITL review draft, written to the answer
  cache, and saved to session history and the conversation store.
- **Root cause:** the gate was a filter on evidence keys inside `_finalize_query_job` /
  `_finalize_from_cache`; every other publish, persist and cache step read the raw answer.
- **Fix (final, PR #318):** `main._publish_query_answer` is the one publication boundary;
  only `VERIFIED_PROVENANCE` releases answer text, as `checked_plaintext_v2` prose with the
  strict citations detached into server-built `answer_citations`; the FE renders that prose
  literally and draws chips only from `answer_citations`. INVALID_SCOPE / gate error 403,
  STALE_EVIDENCE 409, INSUFFICIENT_EVIDENCE fixed 200 notice, UNVERIFIED 422; no history
  write without a proof; answer cache and single-flight off; no tokens streamed;
  `_query_delivery_result` re-checks live scope and freshness on every poll / SSE / jobs
  read. The `8819c70f` alternative (publish non-verified answers with citations removed,
  cache entries with a verdict) was not adopted: it served STALE content and could not
  re-check scope at publication.
- **Regression tests:** `BE/tests/test_mr_r3_evidence_gate.py` (publication matrix, SSE,
  poll re-check, HITL preview), `BE/tests/test_mr_r3_evidence_gate_delivery.py` (fake
  citations through every delivery path, fixed notices, flag-off identity).
- **Prevention:** a safety verdict must be enforced by one function at every place data
  leaves the process (response, stream, cache, history), not by the one caller that
  happened to compute it. List the delivery paths before writing the gate, and write a
  contract test per path, including the read side of every cache.
