// V93-F3 (N9/P7): the map's nodes as a linear list, in tree order, from the map record — the same
// nodes and parent/order data the PDF outline export reads. No canvas or layout needed.
import { stripMarkdown } from "./stripMarkdown";
import { liveRecordForExport } from "./mindElixirAdapter";

/** The canvas tree as record nodes (unsaved edits included, same as the export); else the record. */
export function liveConceptNodes(mind, record) {
  return mind?.nodeData ? liveRecordForExport(mind, record).nodes : record?.nodes;
}

/** Depth-first rows: { id, title, level (1 = root), posinset, setsize, hasChildren }. */
export function conceptRows(nodes) {
  const list = Array.isArray(nodes) ? nodes.filter((n) => n && n.id != null) : [];
  const childrenOf = new Map();
  const roots = [];
  const ids = new Set(list.map((n) => n.id));
  // A node whose parent is missing goes under the first root, as recordToMindElixir does.
  const firstRoot = list.find((n) => n.parent == null)?.id;
  list.forEach((node, index) => {
    const entry = { node, index };
    const parent = node.parent != null && !ids.has(node.parent) && firstRoot != null ? firstRoot : node.parent;
    if (parent == null) roots.push(entry);
    else {
      if (!childrenOf.has(parent)) childrenOf.set(parent, []);
      childrenOf.get(parent).push(entry);
    }
  });
  const byOrder = (a, b) => (Number(a.node.order ?? a.index) - Number(b.node.order ?? b.index)) || (a.index - b.index);
  const rows = [];
  const seen = new Set();
  const walk = (entries, level) => {
    const sorted = [...entries].sort(byOrder);
    sorted.forEach(({ node }, i) => {
      if (seen.has(node.id)) return;
      seen.add(node.id);
      const kids = childrenOf.get(node.id) || [];
      rows.push({
        id: node.id,
        title: stripMarkdown(String(node.title || "")).trim() || "Khái niệm không tên",
        level,
        posinset: i + 1,
        setsize: sorted.length,
        hasChildren: kids.length > 0,
      });
      walk(kids, level + 1);
    });
  };
  walk(roots, 1);
  return rows;
}
