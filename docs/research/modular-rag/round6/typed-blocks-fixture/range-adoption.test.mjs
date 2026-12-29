import test from "node:test";
import assert from "node:assert/strict";
import { projectCheckedStructuredRanges } from "./structured-ranges.mjs";
import { prepareCheckedAnswerRanges } from "./range-adoption.mjs";

const answer = "Tie\u0302\u0301ng Việt\n\nDòng tiếp theo";
const heading = "Tie\u0302\u0301ng Việt";
const status = "🔎 Đang dùng bản kiểm tra\n\n";
const make = (start, text, ...tail) => ({
  evidence_status: "VERIFIED_PROVENANCE",
  answer_render_mode: "checked_plaintext_v2",
  answer,
  answer_structured_ranges: {
    version: "study-structured-ranges-fixture-v1",
    ranges: [{ kind: "heading", level: 2, start, text }, ...tail],
  },
});

test("drops all annotations when a matching span starts or ends inside decomposed Vietnamese", () => {
  const next = { kind: "code", start: answer.indexOf("Dòng"), text: "Dòng" };
  // The existing inert projection accepts both exact UTF-16 substrings.
  for (const payload of [make(3, "\u0302\u0301ng", next), make(0, "Tie", next)]) {
    assert.equal(projectCheckedStructuredRanges(payload).ranges.length, 2);
    assert.deepEqual(prepareCheckedAnswerRanges(payload, status), {
      answer, status, ranges: [], semanticSupport: "unknown",
    });
  }
});

test("preserves the complete original accent and raw-answer offsets with a separate status prefix", () => {
  const payload = make(0, heading, { kind: "code", start: answer.indexOf("Dòng"), text: "Dòng" });
  const result = prepareCheckedAnswerRanges(payload, status);
  assert.equal(result.status, status);
  assert.equal(result.answer, answer);
  assert.deepEqual(Buffer.from(result.answer), Buffer.from(answer));
  assert.equal(result.semanticSupport, "unknown");
  assert.equal(result.ranges.length, 2);
  assert.equal(result.ranges[0].text, heading);
  for (const { start, end, text } of result.ranges) {
    assert.equal(result.answer.slice(start, end), text);
    assert.notEqual((status + result.answer).slice(start, end), text);
  }
});

test("accepts both boundaries of the single complete decomposed grapheme", () => {
  const result = prepareCheckedAnswerRanges(make(2, "e\u0302\u0301"), status);
  assert.equal(result.answer, answer);
  assert.deepEqual(result.ranges, [
    { kind: "heading", level: 2, text: "e\u0302\u0301", start: 2, end: 5 },
  ]);
});

test("falls back to the original checked literal without Intl.Segmenter", () => {
  const descriptor = Object.getOwnPropertyDescriptor(Intl, "Segmenter");
  Object.defineProperty(Intl, "Segmenter", { configurable: true, value: undefined });
  try {
    assert.deepEqual(prepareCheckedAnswerRanges(make(0, heading), status), {
      answer, status, ranges: [], semanticSupport: "unknown",
    });
  } finally {
    Object.defineProperty(Intl, "Segmenter", descriptor);
  }
});

test("withheld publication has no answer, status, or ranges", () => {
  assert.deepEqual(prepareCheckedAnswerRanges({
    ...make(0, heading), evidence_status: "WITHHELD",
  }, status), {
    answer: "", status: "", ranges: [], semanticSupport: "unknown",
  });
});
