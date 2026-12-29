// R6 fixture only. Output is inert text descriptors, never markup or a renderer.
const MAX_BLOCKS = 32;
const MAX_TEXT = 8192;

export function projectCheckedBlocks(payload) {
  if (payload?.evidence_status !== "VERIFIED_PROVENANCE" ||
      payload?.answer_render_mode !== "checked_plaintext_v2" ||
      typeof payload.answer !== "string") {
    return { answer: "", blocks: [], semanticSupport: "unknown" };
  }
  const literal = payload.answer;
  const fallback = { answer: literal, blocks: [], semanticSupport: "unknown" };
  const ext = payload.answer_blocks;
  if (ext?.version !== "study-blocks-fixture-v1" || literal.length > MAX_TEXT ||
      !Array.isArray(ext.blocks) || !ext.blocks.length || ext.blocks.length > MAX_BLOCKS) {
    return fallback;
  }
  const blocks = [];
  let length = 0;
  for (const block of ext.blocks) {
    if (!block || !["text", "math_literal"].includes(block.kind) ||
        typeof block.text !== "string" || !block.text ||
        Object.keys(block).length !== 2 || (length += block.text.length) > MAX_TEXT) {
      return fallback;
    }
    blocks.push({ kind: block.kind, text: block.text });
  }
  return blocks.map(b => b.text).join("") === literal ? { ...fallback, blocks } : fallback;
}
