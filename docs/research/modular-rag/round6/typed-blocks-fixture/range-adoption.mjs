// Offline adoption fixture only: prepare inert ranges, never parse or render.
import { projectCheckedStructuredRanges } from "./structured-ranges.mjs";

function hasWholeGraphemes(answer, ranges) {
  try {
    const boundaries = new Set([answer.length]);
    const segmenter = new Intl.Segmenter(undefined, { granularity: "grapheme" });
    for (const { index } of segmenter.segment(answer)) boundaries.add(index);
    return ranges.every(({ start, end }) => boundaries.has(start) && boundaries.has(end));
  } catch {
    // Without grapheme support the checked literal is still usable, but ranges are not.
    return false;
  }
}

/**
 * Status prose is independent from the raw checked answer. Offsets always refer
 * to answer, never to any future display string with a prefix. Status is inert;
 * this fixture makes no rendering, publication, or ownership decision.
 */
export function prepareCheckedAnswerRanges(payload, statusText) {
  const projection = projectCheckedStructuredRanges(payload);
  const status = projection.answer !== "" && typeof statusText === "string" ? statusText : "";
  const ranges = projection.ranges;
  if (ranges.length && !hasWholeGraphemes(projection.answer, ranges)) {
    return { ...projection, status, ranges: [] };
  }
  return { ...projection, status };
}
