// R6 fixture only: verify inert typed annotations on already checked literal text.
// No parsing, renderer, link resolution, I/O, or serving integration.
const VERSION = "study-structured-ranges-fixture-v1";
const MAX_TEXT = 8192;
const MAX_RANGES = 32;
const MAX_ITEMS = 32;
const MAX_ROWS = 32;
const MAX_COLUMNS = 12;
const MAX_CELL = 256;

function exactRecord(record, fields) {
  if (record === null || typeof record !== "object") return false;
  const proto = Object.getPrototypeOf(record);
  const entries = Object.getOwnPropertyDescriptors(record);
  return (proto === Object.prototype || proto === null) &&
    Reflect.ownKeys(entries).length === fields.length &&
    fields.every(field => Object.hasOwn(entries, field) && Object.hasOwn(entries[field], "value"));
}

// Fixture inputs are JSON data. Do not coerce array items, or accept extra keys.
function denseList(list, max) {
  if (!Array.isArray(list) || Object.getPrototypeOf(list) !== Array.prototype || list.length === 0 || list.length > max ||
      Reflect.ownKeys(list).length !== list.length + 1) return false;
  for (let i = 0; i < list.length; i += 1) {
    const d = Object.getOwnPropertyDescriptor(list, i);
    if (!d || !Object.hasOwn(d, "value")) return false;
  }
  return true;
}

function literal(value, max = MAX_TEXT) {
  return typeof value === "string" && value.length > 0 && value.length <= max;
}
function inline(value, max) {
  return literal(value, max) && !value.includes("\r") && !value.includes("\n") && !value.includes("\t");
}

function describe(range) {
  const kind = range && Object.getOwnPropertyDescriptor(range, "kind")?.value;
  switch (kind) {
    case "code":
      if (!exactRecord(range, ["kind", "start", "text"]) || !literal(range.text)) return null;
      return { kind, text: range.text };
    case "heading":
      if (!exactRecord(range, ["kind", "start", "text", "level"]) || !inline(range.text, MAX_CELL) ||
          !Number.isInteger(range.level) || range.level < 1 || range.level > 6) return null;
      return { kind, level: range.level, text: range.text };
    case "list":
      if (!exactRecord(range, ["kind", "start", "items"]) || !denseList(range.items, MAX_ITEMS) ||
          !range.items.every(item => inline(item, MAX_CELL))) return null;
      // Any original bullet or list marker belongs to the item literal, not to a formatter.
      return { kind, items: [...range.items], text: range.items.join("\n") };
    case "table": {
      if (!exactRecord(range, ["kind", "start", "rows"]) || !denseList(range.rows, MAX_ROWS) ||
          !range.rows.every(row => denseList(row, MAX_COLUMNS) &&
            row.every(cell => cell === "" || inline(cell, MAX_CELL)))) return null;
      const width = range.rows[0].length;
      if (!range.rows.every(row => row.length === width)) return null;
      const rows = range.rows.map(row => [...row]);
      return { kind, rows, text: rows.map(row => row.join("\t")).join("\n") };
    }
    default:
      return null;
  }
}

// Offsets count UTF-16 code units, but may not bisect a valid surrogate pair
// or CRLF line ending. This avoids splitting the encoding or line-break token.
function intactBoundary(source, at) {
  if (at === 0 || at === source.length) return true;
  const before = source.charCodeAt(at - 1);
  const after = source.charCodeAt(at);
  return !(before >= 0xd800 && before <= 0xdbff && after >= 0xdc00 && after <= 0xdfff) &&
    !(before === 13 && after === 10);
}

/**
 * Project annotations only if every structured literal matches the referenced
 * span exactly. Unannotated gaps stay in the unchanged answer. The existing
 * blocks and citation extensions are neither consumed nor replaced.
 */
export function projectCheckedStructuredRanges(payload) {
  if (payload?.evidence_status !== "VERIFIED_PROVENANCE" ||
      payload?.answer_render_mode !== "checked_plaintext_v2" ||
      typeof payload.answer !== "string") {
    return { answer: "", ranges: [], semanticSupport: "unknown" };
  }
  const answer = payload.answer;
  const fallback = { answer, ranges: [], semanticSupport: "unknown" };
  const ext = payload.answer_structured_ranges;
  if (answer.length > MAX_TEXT || !exactRecord(ext, ["version", "ranges"]) ||
      ext.version !== VERSION || !denseList(ext.ranges, MAX_RANGES)) return fallback;

  const ranges = [];
  let cursor = 0;
  for (const range of ext.ranges) {
    const part = describe(range);
    if (part === null || part.text.length === 0 || part.text.length > answer.length ||
        !Number.isSafeInteger(range.start) || range.start < cursor || range.start >= answer.length) {
      return fallback;
    }
    const start = range.start;
    const end = start + part.text.length;
    if (end > answer.length || !intactBoundary(answer, start) || !intactBoundary(answer, end) ||
        answer.slice(start, end) !== part.text) return fallback;
    ranges.push({ ...part, start, end });
    cursor = end;
  }
  return { ...fallback, ranges };
}
