import assert from "node:assert/strict";
import test from "node:test";
import { checkedAnswerCitations, pickQueryDisplayText } from "../../../../../FE/src/utils/queryText.js";
import { projectCheckedCitationLocatorsV2 } from "./citation-locators-v2.mjs";

// Hand-authored offline JSON vector for the consumer. Producer serialization is tested separately.
const payload = JSON.parse(`{
  "evidence_status": "VERIFIED_PROVENANCE",
  "answer_render_mode": "checked_plaintext_v2",
  "answer": "Bản nháp kiểm tra.",
  "answer_citations": [{"stem":"đề-cương","chunk_id":"5"},{"stem":"bản-nháp","chunk_id":"08"}],
  "answer_citation_locators": {
    "version":"study-citation-locators-fixture-v2",
    "locators":[
      {"documentId":"fixture-doc","chunkId":"chunk:opaque-a","documentVersion":"rev1"},
      {"documentId":"fixture-doc","chunkId":"chunk:opaque-b","documentVersion":"rev1"}
    ]
  }
}`);
const manifest = {
  version: "study-checked-manifest-fixture-v2",
  rows: [
    { stem: "bản-nháp", displayChunkId: "08", documentId: "fixture-doc", chunkId: "chunk:opaque-b", documentVersion: "rev1" },
    { stem: "đề-cương", displayChunkId: "5", documentId: "fixture-doc", chunkId: "chunk:opaque-a", documentVersion: "rev1" },
  ],
};

function check(p, m, expected) {
  const before = structuredClone({ p, m });
  const checkedCitations = checkedAnswerCitations(p);
  const legacy = structuredClone(checkedCitations);
  const answer = pickQueryDisplayText({ payload: p });
  assert.deepEqual(projectCheckedCitationLocatorsV2(p, { checkedCitations, manifest: m }),
    { locators: expected, semanticSupport: "unknown" });
  assert.deepEqual({ p, m }, before);
  assert.deepEqual(checkedCitations, legacy);
  assert.equal(pickQueryDisplayText({ payload: p }), answer);
}

test("joins independently ordered manifest rows to the exact checked display tuples", () => {
  assert.deepEqual(checkedAnswerCitations(payload), [
    { stem: "đề-cương", chunkId: "5" }, { stem: "bản-nháp", chunkId: "08" },
  ]);
  check(payload, manifest, payload.answer_citation_locators.locators);
});

for (const [name, change] of [
  ["missing manifest row", (p, m) => m.rows.pop()],
  ["duplicate checked tuple in manifest", (p, m) => m.rows.push({ ...m.rows[0], chunkId: "other" })],
  ["duplicate physical chunk in manifest", (p, m) => m.rows.push({ ...m.rows[0], stem: "other" })],
  ["inconsistent version in manifest", (p, m) => { m.rows[0].documentVersion = "rev2"; }],
  ["stale locator", p => { p.answer_citation_locators.locators[1].documentVersion = "rev0"; }],
  ["out-of-order locators", p => p.answer_citation_locators.locators.reverse()],
  ["duplicate locator", p => { p.answer_citation_locators.locators[1] = p.answer_citation_locators.locators[0]; }],
  ["missing envelope", p => { delete p.answer_citation_locators; }],
  ["unknown manifest version", (p, m) => { m.version = "other"; }],
  ["unknown envelope version", p => { p.answer_citation_locators.version = "other"; }],
  ["source unit on locator", p => { p.answer_citation_locators.locators[0].sourceUnit = "unused"; }],
  ["extra manifest field", (p, m) => { m.rows[0].sourceUnit = "unused"; }],
  ["display ID with 13 digits", (p, m) => { m.rows[0].displayChunkId = "1234567890123"; }],
  ["nonexact display ID", (p, m) => { m.rows[0].displayChunkId = "8"; }],
]) {
  test(name, () => {
    const p = structuredClone(payload);
    const m = structuredClone(manifest);
    change(p, m);
    check(p, m, []);
  });
}

test("counts Unicode code points for stems and physical identifiers", () => {
  for (const size of [256, 257]) {
    const p = structuredClone(payload);
    const m = structuredClone(manifest);
    const value = "📖".repeat(size);
    p.answer_citations[0].stem = m.rows[1].stem = value;
    p.answer_citation_locators.locators[0].chunkId = m.rows[1].chunkId = value;
    check(p, m, size === 256 ? p.answer_citation_locators.locators : []);
  }
});

test("accepts the 32-locator and 256-row limits and rejects either overflow", () => {
  const rows = Array.from({ length: 257 }, (_, i) => ({
    stem: "phiếu", displayChunkId: String(i), documentId: "fixture-doc",
    chunkId: "opaque:" + i, documentVersion: "rev1",
  }));
  for (const [count, rowCount] of [[32, 256], [33, 256], [32, 257]]) {
    const selected = rows.slice(0, count);
    const locators = selected.map(({ documentId, chunkId, documentVersion }) => ({ documentId, chunkId, documentVersion }));
    const p = { ...payload, answer_citations: selected.map(({ stem, displayChunkId }) => ({ stem, chunk_id: displayChunkId })),
      answer_citation_locators: { ...payload.answer_citation_locators, locators } };
    check(p, { ...manifest, rows: rows.slice(0, rowCount) }, count === 32 && rowCount === 256 ? locators : []);
  }
});
