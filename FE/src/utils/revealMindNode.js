import { isRootOnly, setRootOnly } from "./mindElixirRootOnly";

// V93-F3: select a node on a Mind Elixir instance, opening its collapsed ancestors first. A node
// inside a collapsed branch has no element (findEle throws) until those are open, so selecting
// it directly silently did nothing. Same expandNode(el, true) + findEle sequence mind-elixir uses.
// "Chỉ chủ đề trung tâm" (root only) hides every branch without collapsing it, so it is left first
// (agy review of #231). The bus gets an "expandNode" so MindElixirView re-derives its depth preset.
// Returns true when the node was selected.
export function revealMindNode(mind, id) {
  if (!mind) return false;
  let changed = false;
  if (id !== mind.nodeData?.id && isRootOnly(mind)) { setRootOnly(mind, false); changed = true; }
  const find = (nodeId) => { try { return mind.findEle?.(nodeId) || null; } catch { return null; } };
  const ancestors = [];
  const walk = (node, trail) => {
    if (!node) return false;
    if (node.id === id) { ancestors.push(...trail); return true; }
    return (node.children || []).some((child) => walk(child, [...trail, node]));
  };
  walk(mind.nodeData, []);
  for (const node of ancestors) {
    if (node.expanded !== false) continue;
    const el = find(node.id);
    if (!el) return false;
    mind.expandNode?.(el, true);
  }
  if (changed) mind.bus?.fire?.("expandNode");
  const tpc = find(id);
  if (!tpc) return false;
  mind.selectNode(tpc);
  mind.scrollIntoView?.(tpc, true);
  return true;
}
