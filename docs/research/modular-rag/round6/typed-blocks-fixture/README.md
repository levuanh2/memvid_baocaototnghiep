# R6 typed answer blocks: isolated compatibility fixture

From the repository root: `R6_QUERY_TEXT="file://$PWD/FE/src/utils/queryText.js" node --test docs/research/modular-rag/round6/typed-blocks-fixture/blocks.test.mjs docs/research/modular-rag/round6/typed-blocks-fixture/citation-locators.test.mjs docs/research/modular-rag/round6/typed-blocks-fixture/structured-ranges.test.mjs docs/research/modular-rag/round6/typed-blocks-fixture/range-adoption.test.mjs`.

This test-only proposal validates the existing frontend consumer and models an additive, bounded text/math descriptor list. Block text must concatenate to the exact already approved plain-text answer. Unsupported additions fall back to that literal; no HTML/Markdown/math rendering, network, application import or build changes. Provenance is not semantic claim verification. For non-verified results the fixture does not emit blocks; backend withheld payloads must already omit answer text. This is not an end-to-end stream, poll, history or HITL test. Names are fixture-only, not a production schema decision.

The optional locator fixture checks exact document, chunk and version in the server-checked citation order against a separately supplied invented manifest. Missing, mismatched or ambiguous bindings drop only the extension; the old checked answer, citations and blocks are unchanged. This does not resolve links, authorize, verify chunk contents or semantic claims, or replace the citation detector.

The separate optional structured-range fixture admits inert code, heading, list, and table descriptors only when each supplied literal exactly matches a sorted, nonoverlapping span of the already checked answer. UTF-16 offsets cannot split a surrogate pair or CRLF. Non-annotated prose, existing blocks and citations are unchanged; there is no parsing, rendering or runtime adoption.

The test-only adoption adapter keeps status prose outside the raw-answer offset space. It drops ranges unless both endpoints land on whole grapheme boundaries of the unchanged answer, and falls back to the literal if segmentation is unavailable. Node evidence is not a real browser layout or transport/history certification.
