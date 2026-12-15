# R6 typed answer blocks: isolated compatibility fixture

From the repository root: `R6_QUERY_TEXT="file://$PWD/FE/src/utils/queryText.js" node --test docs/research/modular-rag/round6/typed-blocks-fixture/blocks.test.mjs docs/research/modular-rag/round6/typed-blocks-fixture/citation-locators.test.mjs`.

This test-only proposal validates the existing frontend consumer and models an additive, bounded text/math descriptor list. Block text must concatenate to the exact already approved plain-text answer. Unsupported additions fall back to that literal; no HTML/Markdown/math rendering, network, application import or build changes. Provenance is not semantic claim verification. For non-verified results the fixture does not emit blocks; backend withheld payloads must already omit answer text. This is not an end-to-end stream, poll, history or HITL test. Names are fixture-only, not a production schema decision.

The optional locator fixture checks exact document, chunk and version in the server-checked citation order against a separately supplied invented manifest. Missing, mismatched or ambiguous bindings drop only the extension; the old checked answer, citations and blocks are unchanged. This does not resolve links, authorize, verify chunk contents or semantic claims, or replace the citation detector.
