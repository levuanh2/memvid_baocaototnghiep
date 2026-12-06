// Workspace architecture — selection controller extracted OUT of MindElixirView
// (approved audit, point 5). Owns node selection, history, pins, and graph
// relations as PURE state/callbacks — no DOM, no mind-elixir instance creation
// (that stays in MindElixirView, which is DOM-bound by nature). Called ONCE by
// whoever owns both the canvas and the Inspector (WorkspaceContainer/MainLayout),
// so both consume the SAME state instead of two copies of it.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { revealMindNode } from "../utils/revealMindNode";
import { buildGraphIndex, relationsFor, headingPath, findNodeByChunk as findNodeByChunkInIndex, allNodeSummaries } from "../utils/mindmapGraph";
import { useStudyContext } from "../study/useStudyContext";

export function useMindMapController(data) {
  // Frontend V4 (Research Session / Context Preservation) — this controller
  // already has its OWN selection+history+breadcrumb (below), but it never
  // told the APP-WIDE Study Context about a canvas click. StudyMapView's own
  // node click already does (`selectNode(id, {source:"mindmap"})`) — two
  // structurally parallel interactions (click a node in MindMap vs StudyMap)
  // had different context-integration behavior: browsing StudyMap updated
  // the global breadcrumb/session, browsing MindMap didn't. One line closes
  // it, using the existing Phase-4 Study Context wholesale — no new state,
  // no new component.
  const { selectNode: selectNodeInContext } = useStudyContext();
  // The mind-elixir INSTANCE and its sidecar are DOM-bound and created by
  // MindElixirView's own init effect; the controller only needs a place to
  // read them from when `jumpTo`/`goBack`/`goForward` fire. `registerMindInstance`
  // is what MindElixirView calls right after `mind.init(...)`.
  const mindRef = useRef(null);
  const sidecarRef = useRef(new Map());

  const graphIndexRef = useRef({ byId: new Map(), childrenOf: new Map() });
  const historyRef = useRef({ stack: [], index: -1 });
  const [historyVersion, setHistoryVersion] = useState(0);
  const [pinned, setPinned] = useState(() => new Set());
  const [selected, setSelected] = useState(null);
  // H3A — "what the user last actually picked, for export purposes" is a
  // DIFFERENT lifetime than `selected` (which the node-detail panel also
  // owns): closing the panel clears `selected` so the same node can be
  // re-tapped, but that dismissal alone must not make Export Studio forget
  // which branch was picked (see .playbook's "Export Studio silently
  // reverted..." entry). `clearSelectedNode({ preserveExportIntent: true })`
  // is the panel's own close path; every other caller (leaving the mindmap
  // workspace, switching maps) uses the default and resets both together —
  // those ARE strong "start fresh" signals.
  const [lastSelectedForExport, setLastSelectedForExport] = useState(null);

  // New document (or first load) → the graph and the session both restart.
  // Deliberately does NOT reset when the SAME document's mindmap record just
  // gets a new object identity (e.g. after Save) — only `data?.id` changing
  // means a genuinely different mindmap (workspace switching requirement 6).
  useEffect(() => {
    graphIndexRef.current = buildGraphIndex(data);
    historyRef.current = { stack: [], index: -1 };
    setHistoryVersion(0);
    setPinned(new Set());
    setSelected(null);
    setLastSelectedForExport(null);
    // A new object for the same saved map must not reset navigation state.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data?.id]);

  const pushHistory = useCallback((id) => {
    const h = historyRef.current;
    if (h.stack[h.index] === id) return;
    h.stack = h.stack.slice(0, h.index + 1).concat(id);
    h.index = h.stack.length - 1;
    setHistoryVersion((v) => v + 1);
  }, []);

  // MindElixirView calls this once per mind-elixir init, right after building
  // the sidecar — gives the controller what it needs to drive selectNode/
  // findEle/scrollIntoView without owning the instance itself.
  const registerMindInstance = useCallback((mind, sidecar) => {
    mindRef.current = mind;
    sidecarRef.current = sidecar;
  }, []);

  // MindElixirView's own "selectNodes" bus listener calls this with the raw
  // mind-elixir node list — the ONE place a canvas click (or a programmatic
  // jumpTo, which drives the same bus event) turns into controller state.
  const onNodeSelected = useCallback((nodes) => {
    const n = nodes?.[0];
    if (!n) return;
    const side = sidecarRef.current.get(n.id);
    setSelected({
      id: n.id, title: n.topic, note: side?.note || "", chunkRefs: side?.chunkRefs || [],
      number: side?.number || "", level: side?.level || 0, enrichment: side?.enrichment || [],
      // M2.5 (Provenance Adoption) — same undefined-not-[] discipline as the
      // sidecar/normalizer it comes from; not defaulted to `[]` like the
      // fields above, since "unresolved" and "resolved to zero" are
      // different, real states a consumer (KnowledgeInspector) must be able
      // to tell apart.
      sourceStems: side?.sourceStems,
    });
    setLastSelectedForExport(n.id);
    pushHistory(n.id);
    selectNodeInContext(n.id, { source: "mindmap", label: n.topic });
  }, [pushHistory, selectNodeInContext]);

  // Clears the contextual node on BOTH sides: the React selection (drives the
  // node-detail overlay and branch actions) and the canvas selection. The
  // canvas instance stays mounted across modes, so leaving it selected would
  // let the same node re-select silently and keep stale highlight. Root-only
  // presentation also relies on this to drop a hidden node.
  //
  // `preserveExportIntent` (H3A): the node-detail panel's OWN close button/
  // backdrop/Escape calls this to hide itself, never to say "forget which
  // branch I picked" — pass true there. Every other caller (leaving the
  // mindmap workspace for Chat/Summary, a depth preset hiding the node)
  // leaves it false, clearing `lastSelectedForExport` too.
  const clearSelectedNode = useCallback(({ preserveExportIntent = false } = {}) => {
    setSelected(null);
    mindRef.current?.clearSelection?.();
    if (!preserveExportIntent) setLastSelectedForExport(null);
  }, []);

  // V93-F3: opens collapsed ancestors first (revealMindNode); before, a node inside a collapsed
  // branch had no element and jumpTo silently did nothing.
  const jumpTo = useCallback((id) => { revealMindNode(mindRef.current, id); }, []);

  // Feature Pack A (Research Timeline) — a timeline entry's "Jump" must be
  // real or absent, never a dead click (per review). `sidecarRef` is built
  // fresh by MindElixirView for whichever mindmap is CURRENTLY loaded, so a
  // node id present there is genuinely jumpable right now; anything else
  // (a stale id after regeneration, or an id logged while the same
  // `source:"mindmap"` tag was used by StudyMapView's own — separate —
  // canvas) correctly reports false instead of silently no-op'ing.
  const canJumpTo = useCallback((id) => sidecarRef.current.has(id), []);

  // Feature Pack B (Cross Navigation) — Chat -> MindMap node. Delegates to
  // the pure `findNodeByChunk` in mindmapGraph.js (unit-tested there, same
  // module `relationsFor`/`headingPath` already live in), over the SAME
  // `graphIndexRef` this controller already builds — no second data
  // structure, no sidecar dependency.
  const findNodeByChunk = useCallback(
    (chunkId) => findNodeByChunkInIndex(graphIndexRef.current, chunkId), []);

  const goBack = useCallback(() => {
    const h = historyRef.current;
    if (h.index <= 0) return;
    h.index -= 1; // BEFORE jumpTo so pushHistory's dedupe no-ops on replay
    jumpTo(h.stack[h.index]);
    setHistoryVersion((v) => v + 1);
  }, [jumpTo]);
  const goForward = useCallback(() => {
    const h = historyRef.current;
    if (h.index >= h.stack.length - 1) return;
    h.index += 1;
    jumpTo(h.stack[h.index]);
    setHistoryVersion((v) => v + 1);
  }, [jumpTo]);

  const togglePin = useCallback(() => {
    setPinned((prev) => {
      const id = selected?.id;
      if (!id) return prev;
      const next = new Set(prev);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  }, [selected?.id]);

  // Feature Pack D (Personal Knowledge Graph) — the FULL node set of the
  // currently loaded mindmap, not just the selected node's neighborhood.
  // `graphIndexRef` only changes identity when `data?.id` does (see the
  // effect above), so that's the correct dependency here — unlike
  // `relations`/`breadcrumb` below, this doesn't need to recompute on every
  // selection change.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const allNodes = useMemo(() => allNodeSummaries(graphIndexRef.current), [data?.id]);

  const relations = useMemo(() => relationsFor(graphIndexRef.current, selected?.id), [selected?.id]);
  const breadcrumb = useMemo(() => headingPath(graphIndexRef.current, selected?.id), [selected?.id]);
  const recentItems = useMemo(() => {
    const h = historyRef.current;
    const seen = new Set([selected?.id]);
    const out = [];
    for (let i = h.index - 1; i >= 0 && out.length < 8; i--) {
      const id = h.stack[i];
      if (seen.has(id)) continue;
      seen.add(id);
      const n = graphIndexRef.current.byId.get(id);
      if (n) out.push({ id: n.id, title: n.title, number: n.number });
    }
    return out;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [historyVersion, selected?.id]);
  const pinnedItems = useMemo(() => (
    Array.from(pinned)
      .map((id) => graphIndexRef.current.byId.get(id))
      .filter(Boolean)
      .map((n) => ({ id: n.id, title: n.title, number: n.number }))
  ), [pinned]);
  const canBack = historyRef.current.index > 0;
  const canForward = historyRef.current.index < historyRef.current.stack.length - 1;
  const isPinned = Boolean(selected?.id && pinned.has(selected.id));

  return {
    // consumed by MindElixirView (canvas):
    registerMindInstance, onNodeSelected, clearSelectedNode, sidecarRef,
    // consumed by KnowledgeInspector (and MindElixirView, for its own toolbar bits if needed):
    selected, lastSelectedForExport, relations, breadcrumb, jumpTo, canJumpTo, findNodeByChunk, goBack, goForward, togglePin,
    // Feature Pack D — consumed by KnowledgeDashboard.jsx:
    allNodes,
    nav: { canBack, canForward, onBack: goBack, onForward: goForward, recent: recentItems, pinned: pinnedItems, isPinned, onTogglePin: togglePin },
  };
}
