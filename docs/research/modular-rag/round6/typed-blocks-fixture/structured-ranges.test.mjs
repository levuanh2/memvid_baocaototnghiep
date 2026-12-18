import assert from "node:assert/strict";
import test from "node:test";
import { projectCheckedStructuredRanges as project } from "./structured-ranges.mjs";
import { projectCheckedBlocks } from "./blocks.mjs";

const VERSION = "study-structured-ranges-fixture-v1";
function checked(answer, ranges) {
  return {
    answer, evidence_status: "VERIFIED_PROVENANCE", answer_render_mode: "checked_plaintext_v2",
    answer_structured_ranges: { version: VERSION, ranges }
  };
}
const heading = "Mục dữ liệu";
const code = "print('🧪 <literal>')\r\nprint('x')";
const items = ["- giữ **nguyên**", "2. dữ liệu"];
const rows = [["Nhãn", "Giá trị"], ["A", "12"], ["B", ""]];
const listText = items.join("\n");
const tableText = rows.map(row => row.join("\t")).join("\n");
const answer = ["🧪 Mở đầu", heading, code, listText, tableText, "Kết α"].join("\n");
const ranges = [
  { kind: "heading", start: answer.indexOf(heading), level: 2, text: heading },
  { kind: "code", start: answer.indexOf(code), text: code },
  { kind: "list", start: answer.indexOf(listText), items },
  { kind: "table", start: answer.indexOf(tableText), rows },
];
const fallback = answer => ({ answer, ranges: [], semanticSupport: "unknown" });

test("all four supplied descriptors preserve checked bytes, separators and untouched prose", () => {
  const out = project(checked(answer, ranges));
  assert.deepEqual(out.ranges.map(r => [r.kind, r.text]),
    [["heading", heading], ["code", code], ["list", listText], ["table", tableText]]);
  assert.equal(out.ranges[0].level, 2);
  assert.deepEqual(out.ranges[2].items, items);
  assert.deepEqual(out.ranges[3].rows, rows);
  assert.notEqual(out.ranges[2].items, items);
  assert.notEqual(out.ranges[3].rows[0], rows[0]);
  assert.equal(out.semanticSupport, "unknown");
  let reconstructed = "";
  let cursor = 0;
  for (const r of out.ranges) {
    assert.equal(r.end - r.start, r.text.length);
    reconstructed += out.answer.slice(cursor, r.start) + r.text;
    cursor = r.end;
  }
  reconstructed += out.answer.slice(cursor);
  assert.deepEqual(Buffer.from(reconstructed, "utf8"), Buffer.from(answer, "utf8"));
});

test("wrong content, position, order, overlap or normalization rejects the whole addition", () => {
  for (const changed of [
    [ranges[1], ranges[0]],
    [ranges[0], ranges[0]],
    [ranges[0], { ...ranges[1], start: ranges[1].start - 1 }],
    [ranges[0], { ...ranges[1], text: code.replace("\r\n", "\n") }],
    [ranges[0], { ...ranges[3], rows: rows.toReversed() }],
    [{ ...ranges[0], text: heading.normalize("NFD") }],
    [{ ...ranges[0], start: "11" }],
  ]) assert.deepEqual(project(checked(answer, changed)), fallback(answer));
});

test("unsafe split boundaries reject otherwise code-unit-matching spans", () => {
  for (const [str, start, text] of [["🧪a", 0, "\ud83e"], ["🧪a", 1, "\uddea"], ["a\r\nb", 1, "\r"], ["a\r\nb", 2, "\nb"]]) {
    assert.deepEqual(project(checked(str, [{ kind: "code", start, text }])), fallback(str));
  }
});

test("unsupported shapes and absent extensions retain the exact checked literal", () => {
  const valid = checked(answer, ranges);
  for (const ext of [undefined, { ...valid.answer_structured_ranges, version: "future" }, { version: VERSION, ranges: [] }]) {
    assert.deepEqual(project({ ...valid, answer_structured_ranges: ext }), fallback(answer));
  }
  for (const invalid of [
    { ...ranges[1], metadata: "extra" },
    { ...ranges[0], level: 7 },
    { ...ranges[0], level: "2" },
    { ...ranges[1], kind: "unknown" },
    { ...ranges[2], items: [items.join("\n")] },
    { ...ranges[3], rows: [["a"], ["b", "c"]] },
    { ...ranges[3], rows: [["a\tb", "c"]] },
  ]) assert.deepEqual(project(checked(answer, [invalid])), fallback(answer));
});

test("positive caps and oversized annotations fail without reclassifying checked prose", () => {
  const atCap = "x".repeat(8192);
  assert.equal(project(checked(atCap, [{ kind: "code", start: 0, text: atCap }])).ranges.length, 1);
  const over = atCap + "x";
  assert.deepEqual(project(checked(over, [{ kind: "code", start: 0, text: over }])), fallback(over));
  for (const n of [32, 33]) {
    const str = "x".repeat(n);
    const adjacent = Array.from(str, (text, start) => ({ kind: "code", text, start }));
    assert.equal(project(checked(str, adjacent)).ranges.length, n === 32 ? 32 : 0);
  }
  const tooManyItems = Array(33).fill("item");
  const list = tooManyItems.join("\n");
  assert.deepEqual(project(checked(list, [{ kind: "list", start: 0, items: tooManyItems }])), fallback(list));
});

test("withheld publication does not project the literal or ranges", () => {
  for (const evidence_status of ["INVALID_SCOPE", "STALE_EVIDENCE", "UNVERIFIED", undefined]) {
    assert.deepEqual(project({ ...checked(answer, ranges), evidence_status }), fallback(""));
  }
  assert.deepEqual(project({ ...checked(answer, ranges), answer_render_mode: "unchecked" }), fallback(""));
});

test("the optional addition never edits legacy blocks or citation payloads", () => {
  const payload = {
    ...checked(answer, ranges),
    answer_blocks: { version: "study-blocks-fixture-v1", blocks: [{ kind: "text", text: answer }] },
    answer_citations: [{ stem: "fixture", chunk_id: "invented" }],
  };
  const snapshot = structuredClone(payload);
  const baseline = projectCheckedBlocks(payload);
  project(payload);
  project({ ...payload, answer_structured_ranges: { version: VERSION, ranges: [{ ...ranges[0], start: 0 }] } });
  assert.deepEqual(payload, snapshot);
  assert.deepEqual(projectCheckedBlocks(payload), baseline);
});
