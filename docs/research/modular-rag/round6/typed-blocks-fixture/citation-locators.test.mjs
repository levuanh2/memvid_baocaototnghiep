import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";
import { projectCheckedBlocks } from "./blocks.mjs";
import { projectCheckedCitationLocators } from "./citation-locators.mjs";

const frontend = new URL(process.env.R6_QUERY_TEXT || "./queryText.mjs", import.meta.url);
const source = await readFile(frontend, "utf8");
const { pickQueryDisplayText, checkedAnswerCitations } =
  await import("data:text/javascript;base64," + Buffer.from(source).toString("base64"));

const answer = "Công thức: x² + y². **Nguyên dạng**";
const blocks = [{ kind: "text", text: "Công thức: " }, { kind: "math_literal", text: "x² + y²" },
  { kind: "text", text: ". **Nguyên dạng**" }];
const first = { documentId: "doc-1", chunkId: "7", documentVersion: "rev-A" };
const second = { documentId: "doc-2", chunkId: "7", documentVersion: "rev-B" };
const ext = { version: "study-citation-locators-fixture-v1", locators: [first, second] };
const manifest = { version: "study-checked-manifest-fixture-v1",
  rows: [{ stem: "geometry", ...first }, { stem: "algebra", ...second }] };
const payload = {
  evidence_status: "VERIFIED_PROVENANCE", answer_render_mode: "checked_plaintext_v2", answer,
  answer_blocks: { version: "study-blocks-fixture-v1", blocks },
  answer_citations: [{ stem: "geometry", chunk_id: "7" }, { stem: "algebra", chunk_id: "7" }],
  answer_citation_locators: ext
};
const legacy = [{ stem: "geometry", chunkId: "7" }, { stem: "algebra", chunkId: "7" }];
const fallback = { locators: [], semanticSupport: "unknown" };
const project = (p = payload, m = manifest) =>
  projectCheckedCitationLocators(p, { checkedCitations: checkedAnswerCitations(p), manifest: m });
const withLocators = locators => ({ ...payload, answer_citation_locators: { ...ext, locators } });

function assertUnchanged(p) {
  assert.equal(pickQueryDisplayText({ payload: p, answer: "legacy" }, "partial"), answer);
  assert.deepEqual(checkedAnswerCitations(p), legacy);
  assert.deepEqual(projectCheckedBlocks(p), { answer, blocks, semanticSupport: "unknown" });
}

test("binds exact triples in checked citation order even when chunk IDs collide across documents", () => {
  const p = structuredClone(payload);
  const m = structuredClone(manifest);
  const out = project(p, { ...m, rows: [...m.rows].reverse() });
  assert.deepEqual(out, { locators: [first, second], semanticSupport: "unknown" });
  assert.notStrictEqual(out.locators[0], p.answer_citation_locators.locators[0]);
  assert.deepEqual(p, payload);
  assert.deepEqual(m, manifest);
  assertUnchanged(p);
});

test("wrong document, chunk, or revision discards the whole addition without changing legacy data", () => {
  for (const bad of [
    { ...second, documentId: "doc-1" }, { ...second, chunkId: "8" },
    { ...second, documentVersion: "rev-A" }, { ...second, documentVersion: "rev-b" }
  ]) {
    const p = withLocators([first, bad]);
    assert.deepEqual(project(p), fallback);
    assertUnchanged(p);
  }
});

test("cannot add, drop, reorder, duplicate or reassign server citations", () => {
  for (const row of [[first], [second, first], [first, first], [first, second, first]]) {
    assert.deepEqual(project(withLocators(row)), fallback);
  }
  const p = { ...payload, answer_citations: [{ stem: "other", chunk_id: "7" }, payload.answer_citations[1]] };
  assert.deepEqual(project(p), fallback);
  assert.deepEqual(checkedAnswerCitations(p), [{ stem: "other", chunkId: "7" }, legacy[1]]);
});

test("unknown versions, open shapes and wrong identifier types are not interpreted", () => {
  for (const value of [
    undefined, { ...ext, version: "future" }, { ...ext, metadata: true }, { ...ext, locators: [] },
    { ...ext, locators: [first, { ...second, href: "inert-nonlocator" }] },
    { ...ext, locators: [first, { ...second, chunkId: 7 }] },
    { ...ext, locators: [first, { ...second, documentVersion: "rev-B " }] },
    { ...ext, locators: [first, { ...second, documentId: "x".repeat(257) }] }
  ]) {
    const p = { ...payload, answer_citation_locators: value };
    assert.deepEqual(project(p), fallback);
    assertUnchanged(p);
  }
});

test("requires separately supplied checked manifest; malformed and ambiguous mappings fall back", () => {
  assert.deepEqual(projectCheckedCitationLocators({ ...payload, manifest }, { checkedCitations: legacy }), fallback);
  for (const m of [
    null, { ...manifest, version: "future" }, { ...manifest, rows: [manifest.rows[0]] },
    { ...manifest, rows: [...manifest.rows, manifest.rows[0]] },
    { ...manifest, rows: [...manifest.rows, { ...manifest.rows[0], stem: "alias" }] },
    { ...manifest, rows: [...manifest.rows, { ...manifest.rows[0], chunkId: "8", documentVersion: "different" }] },
    { ...manifest, rows: [...manifest.rows, { ...manifest.rows[0], documentId: "doc-3" }] },
    { ...manifest, rows: [...manifest.rows, ...Array.from({ length: 255 }, (_, n) => ({
      stem: "extra", documentId: "extra-doc", documentVersion: "first-rev", chunkId: String(n)
    }))] },
  ]) assert.deepEqual(project(payload, m), fallback);
});

test("withheld or unsupported publication leaves no projected locator", () => {
  for (const p of [
    { ...payload, evidence_status: "INVALID_SCOPE" }, { ...payload, evidence_status: "STALE_EVIDENCE" },
    { ...payload, evidence_status: "unknown" }, { ...payload, answer_render_mode: "unknown" },
    { ...payload, answer: "" }, { ...payload, answer: undefined }
  ]) {
    assert.deepEqual(project(p), fallback);
    assert.deepEqual(projectCheckedCitationLocators(p, { checkedCitations: legacy, manifest }), fallback);
  }
});

test("scope is bounded; an otherwise complete 33-citation list falls back", () => {
  const rows = Array.from({ length: 33 }, (_, n) => ({
    stem: "one", documentId: "doc-1", chunkId: String(n), documentVersion: "rev-A"
  }));
  const p = { ...payload, answer_citations: rows.map(({ stem, chunkId }) => ({ stem, chunk_id: chunkId })),
    answer_citation_locators: { ...ext, locators: rows.map(({ stem: _, ...locator }) => locator) } };
  assert.equal(checkedAnswerCitations(p).length, 33);
  assert.deepEqual(project(p, { ...manifest, rows }), fallback);
});
