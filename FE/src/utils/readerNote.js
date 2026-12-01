// V93-F2 (N7): hand a Reader passage to Notes with its real source. Client-side only.
import { readerDocumentLabel } from "./readerModel";

/** "<document> · Mục <n>: <section> · đoạn <i>" (or "đoạn <i>–<j>"), from loaded Reader data. */
export function readerNoteSource({ document, section, first, last }) {
  const parts = [readerDocumentLabel(document)];
  if (section) parts.push(`Mục ${Number(section.order_index || 0) + 1}: ${section.title || "Mục không tên"}`);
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
  const first = chunkOf(range.startContainer) || chunkOf(range.endContainer);
  const last = chunkOf(range.endContainer) || first;
  if (!first) return null;
  return { text, firstChunkId: first.getAttribute("data-reader-chunk"), lastChunkId: last.getAttribute("data-reader-chunk") };
}
