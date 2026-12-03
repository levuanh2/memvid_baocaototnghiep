// V93-F2 (N7): hand a Reader passage to Notes with its real source. Client-side only.
import { readerDocumentLabel } from "./readerModel";

/** "<document> · Mục <n>: <section> · đoạn <i>" (or "đoạn <i>–<j>"), from loaded Reader data. */
const sectionLabel = (s) => `Mục ${Number(s.order_index || 0) + 1}: ${s.title || "Mục không tên"}`;

// A passage running into another section names both (#230 review P2), never only the first.
export function readerNoteSource({ document, section, lastSection = null, first, last }) {
  const parts = [readerDocumentLabel(document)];
  if (section && lastSection && String(lastSection.section_id ?? lastSection.title) !== String(section.section_id ?? section.title)
    && sectionLabel(lastSection) !== sectionLabel(section)) parts.push(`${sectionLabel(section)} – ${sectionLabel(lastSection)}`);
  else if (section || lastSection) parts.push(sectionLabel(section || lastSection));
  const a = Number(first?.chunk_index ?? 0) + 1;
  const b = Number(last?.chunk_index ?? first?.chunk_index ?? 0) + 1;
  parts.push(a === b ? `đoạn ${a}` : `đoạn ${Math.min(a, b)}–${Math.max(a, b)}`);
  return parts.join(" · ");
}

/** The text added to a note: the passage in quotes, the source on its own line. */
export function readerNoteBlock({ text, source }) {
  return `“${text}”\n— ${source}`;
}

const chunkOf = (node) => {
  const el = node?.nodeType === 1 ? node : node?.parentElement;
  return el?.closest?.("[data-reader-chunk]") || null;
};

/** The current selection when it lies inside `root`: its text and first/last paragraph ids. */
export function selectionInReader(root, selection) {
  if (!root || !selection || selection.isCollapsed || !selection.rangeCount) return null;
  const range = selection.getRangeAt(0);
  if (!root.contains(range.commonAncestorContainer)) return null;
  const text = selection.toString().replace(/\s+/g, " ").trim();
  if (!text) return null;
  // Both ends must be inside paragraphs: text from a heading or the file notice is not part of any
  // paragraph and would be cited as one (#230 review P3).
  const first = chunkOf(range.startContainer);
  const last = chunkOf(range.endContainer);
  if (!first || !last) return null;
  return { text, firstChunkId: first.getAttribute("data-reader-chunk"), lastChunkId: last.getAttribute("data-reader-chunk") };
}
