import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";
import { projectCheckedBlocks } from "./blocks.mjs";

const frontend = new URL(process.env.R6_QUERY_TEXT || "./queryText.mjs", import.meta.url);
const source = await readFile(frontend ?? new URL("./queryText.mjs", import.meta.url), "utf8");
const { pickQueryDisplayText, checkedAnswerCitations } =
  await import("data:text/javascript;base64," + Buffer.from(source).toString("base64"));

const answer = "Công thức: x² + y². **Chữ nguyên dạng**";
const blocks = [
  { kind: "text", text: "Công thức: " },
  { kind: "math_literal", text: "x² + y²" },
  { kind: "text", text: ". **Chữ nguyên dạng**" }
];
const payload = {
  answer, evidence_status: "VERIFIED_PROVENANCE", answer_render_mode: "checked_plaintext_v2",
  answer_blocks: { version: "study-blocks-fixture-v1", blocks },
  answer_citations: [{ stem: "geometry", chunk_id: "7" }]
};
test("legacy consumer still renders exact checked literal and typed citations", () => {
  assert.equal(pickQueryDisplayText({ payload, answer: "legacy" }, "partial"), answer);
  assert.deepEqual(checkedAnswerCitations(payload), [{ stem: "geometry", chunkId: "7" }]);
});
test("matching math and text descriptors are inert and never assert semantic support", () => {
  assert.deepEqual(projectCheckedBlocks(payload), { answer, blocks, semanticSupport: "unknown" });
});
test("missing or unknown extension retains only the old checked literal", () => {
  for (const answer_blocks of [undefined, { version: "future", blocks }, { version: "study-blocks-fixture-v1", blocks: [] }]) {
    assert.deepEqual(projectCheckedBlocks({ ...payload, answer_blocks }), { answer, blocks: [], semanticSupport: "unknown" });
  }
});
test("invalid shape, extra attributes, or changed meaning do not project any block", () => {
  for (const invalid of [
    [{ kind: "unknown", text: answer }],
    [{ kind: "text", text: answer, rendered: true }],
    [{ kind: "text", text: "Một câu khác" }],
    Array.from({ length: 33 }, () => ({ kind: "text", text: "x" })),
  ]) {
    assert.deepEqual(projectCheckedBlocks({ ...payload, answer_blocks: { ...payload.answer_blocks, blocks: invalid } }),
      { answer, blocks: [], semanticSupport: "unknown" });
  }
});
test("withheld or unknown state does not expose blocks, citations, or a provisional stream", () => {
  for (const evidence_status of ["INVALID_SCOPE", "STALE_EVIDENCE", "UNVERIFIED", "unknown"]) {
    const { answer: _, ...withheld } = { ...payload, evidence_status };
    assert.deepEqual(projectCheckedBlocks(withheld), { answer: "", blocks: [], semanticSupport: "unknown" });
    assert.deepEqual(checkedAnswerCitations(withheld), []);
    assert.equal(pickQueryDisplayText({ payload: withheld, answer: "legacy" }, "partial"), "");
  }
});
