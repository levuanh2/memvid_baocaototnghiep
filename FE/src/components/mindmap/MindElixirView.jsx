// Viewer mind-elixir — thay ReactFlow/ELK.
//
// Workspace architecture (approved audit) — this component is now Toolbar +
// Canvas ONLY. It no longer owns a fullscreen overlay, the Knowledge Inspector,
// or any node-selection state: WorkspaceContainer mounts this as the "MindMap"
// tab's content, calls `useMindMapController()` ONCE, and hands this component
// only the pieces it still legitimately owns (the mind-elixir instance
// lifecycle) via the `controller` prop. Inspector reads the SAME controller
// from a sibling slot — one controller, one Inspector, never duplicated.
import { useEffect, useRef, useState, useCallback } from "react";
import MindElixir from "mind-elixir";
// BẮT BUỘC: toàn bộ layout của mind-elixir (me-nodes flex, me-tpc block, gaps)
// nằm trong CSS này — thiếu nó mọi node rơi về display:inline và sơ đồ vỡ hoàn toàn.
import "mind-elixir/style";
import { THEME } from "./mindElixirTheme";
import { recordToMindElixir, mindElixirToRecord } from "../../utils/mindElixirAdapter";
import { attachExpandDecorator } from "../../utils/mindElixirExpandDecorator";
import { attachBranchSelectionMode } from "../../utils/mindmapBranchSelectionMode";
import { resolveExportScope } from "../../utils/mindmapExportScope";
import { nextScale, formatZoom, viewportKeyAction, ZOOM_STEP } from "../../utils/mindmapViewport";
import { validateMindMapRender } from "../../utils/mindmapRenderLifecycle";
import { clearRootOnly, isRootOnly, reapplyRootOnly, setRootOnly } from "../../utils/mindElixirRootOnly";
import { updateMindmap } from "../../utils/api";
import { toast } from "../ui/Toaster";
import { Icon } from "../ui/Icon";
import ExportStudioDialog from "./ExportStudioDialog";
import AppearanceEditorDrawer from "./AppearanceEditorDrawer";
import { resolveCanvasAppearance } from "../../utils/mindMapAppearanceV2";
import { applyLiveCanvasAppearance } from "../../utils/mindMapAppearanceLiveApply";
import Spinner from "../ui/Spinner";
import OperationUsage from "../Layout/OperationUsage";
import ConceptList from "./ConceptList";
import { liveConceptNodes } from "../../utils/conceptList";
import "./mindmap.css";

// Round 2: moved to mindElixirTheme.js (importing it FROM here inside
// mindmapImageExport.js — needed for the offscreen multi-branch export
// instance — would create MindElixirView -> ExportStudioDialog ->
// mindmapImageExport -> MindElixirView, a cycle). Re-exported (not just
// re-imported) so `theme.test.js`'s existing `import { THEME } from
// "./MindElixirView"` keeps working unchanged.
export { THEME };

// Mind Elixir throws (instead of returning null) when an id belongs to the
// previous map or a currently collapsed branch. Render-time derived UI must
// treat that transient condition as "not selected", especially during A↔B
// switches before the controller's id-keyed effect clears React selection.
// Initial placement is one shot per map id. Phones (viewport, not canvas
// width, so a narrow desktop pane is not mistaken for a phone) frame the root
// and first level; desktop keeps the whole-tree scaleFit.
const MOBILE_FIT_BREAKPOINT = 768;
const MOBILE_FIT_PADDING = 24;
// Below this a 390px canvas shows unreadable labels (plain scaleFit reached
// ~0.27 on the fixture); first-level nodes may then need a pan.
const MOBILE_MIN_SCALE = 0.5;

function getTopicBounds(mind, ids) {
  const rects = ids
    .map((id) => findTopicSafely(mind, id)?.getBoundingClientRect?.())
    .filter((rect) => rect && rect.width > 0 && rect.height > 0);
  if (!rects.length) return null;
  const left = Math.min(...rects.map((rect) => rect.left));
  const top = Math.min(...rects.map((rect) => rect.top));
  const right = Math.max(...rects.map((rect) => rect.right));
  const bottom = Math.max(...rects.map((rect) => rect.bottom));
  return { left, top, right, bottom, width: right - left, height: bottom - top };
}

function fitMobileFirstLevel(mind, el) {
  mind.scaleFit?.();
  const root = mind.nodeData;
  const ids = [root?.id, ...(root?.children || []).map((child) => child.id)].filter(Boolean);
  let bounds = getTopicBounds(mind, ids);
  const viewport = mind.container?.getBoundingClientRect?.() || el.getBoundingClientRect?.();
  if (!bounds || !viewport?.width || !viewport?.height) return;

  // scaleFit frames the entire deep tree and can make touch controls overlap.
  // Zoom back to the largest scale that still contains the requested first
  // two levels, anchored on that group's centre rather than on the full tree.
  const currentScale = mind.scaleVal || 1;
  const availableWidth = Math.max(1, viewport.width - MOBILE_FIT_PADDING * 2);
  const availableHeight = Math.max(1, viewport.height - MOBILE_FIT_PADDING * 2);
  const nextScale = Math.max(MOBILE_MIN_SCALE, Math.min(
    1,
    currentScale * Math.min(availableWidth / bounds.width, availableHeight / bounds.height)
  ));
  if (nextScale > currentScale) {
    mind.scale?.(nextScale, {
      x: bounds.left + bounds.width / 2,
      y: bounds.top + bounds.height / 2,
    });
    bounds = getTopicBounds(mind, ids) || bounds;
  }

  mind.move?.(
    viewport.left + viewport.width / 2 - (bounds.left + bounds.width / 2),
    viewport.top + viewport.height / 2 - (bounds.top + bounds.height / 2)
  );
}
// Connector repair budget. Counted only while the container has real size; see startFitPoll.
const VISIBLE_REPAIR_TIMEOUT_MS = 10000;

function findTopicSafely(mind, id) {
  if (!mind || !id) return null;
  try { return mind.findEle?.(id) || null; }
  catch { return null; }
}

// Derives which of the 5 depth presets (0/1/2/3/"all", or "custom") the live
// tree currently matches, purely from real `node.expanded`/`isRootOnly`
// state — never the button last clicked. Pure function of `mind`, so it's
// cheap to call fresh on every render instead of caching it in state.
function matchDepthPreset(mind) {
  if (!mind?.nodeData) return "custom";
  if (isRootOnly(mind)) return 0;
  const byDepth = new Map();
  const walk = (node, depth) => {
    if (!node?.children?.length) return;
    const bucket = byDepth.get(depth) || { collapsed: 0, expanded: 0 };
    if (node.expanded === false) bucket.collapsed += 1; else bucket.expanded += 1;
    byDepth.set(depth, bucket);
    node.children.forEach((child) => walk(child, depth + 1));
  };
  walk(mind.nodeData, 0);
  let shallowestCollapsed = null;
  byDepth.forEach((bucket, depth) => {
    if (bucket.collapsed > 0 && (shallowestCollapsed === null || depth < shallowestCollapsed)) shallowestCollapsed = depth;
  });
  if (shallowestCollapsed === null) return "all";
  if (![1, 2, 3].includes(shallowestCollapsed)) return "custom";
  return byDepth.get(shallowestCollapsed).expanded > 0 ? "custom" : shallowestCollapsed;
}

// `data`: the mindmap record + generation-status fields SidebarRight already
// computes (generating/progress/onCancel/onSaved/onDirtyChange) — UNCHANGED
// shape from before this refactor, just no longer wrapped in a portal.
// `controller`: the ONE `useMindMapController()` instance, owned by whoever
// renders both this component and KnowledgeInspector (WorkspaceContainer).
export default function MindElixirView({ data, onRegenerate, regenerating, controller }) {
  const containerRef = useRef(null);
  const mindRef = useRef(null);
  const canvasWrapRef = useRef(null);
  const pendingFitRef = useRef(false);
  const pollActiveRef = useRef(false);
  const renderPollStopRef = useRef(null);
  // The depth preset the user last explicitly clicked (0/1/2/3/"all"), or
  // `null` when no explicit choice is in force (initial load, after a
  // manual caret/branch toggle, or right after switching maps). Takes
  // priority over `matchDepthPreset`'s structural inference below: a shallow
  // tree where "Hiện 3 tầng nhánh" and "Mở toàn bộ" produce an IDENTICAL
  // visible set must still show the button the user actually clicked, not
  // whichever one the tree shape happens to also match (found live on a
  // real 3-level-deep production map — matchDepthPreset alone silently
  // relabeled an explicit depth-3 click as "all"). Cleared (not left stale)
  // on any mutation that isn't a depth-preset click, so it never survives
  // past the explicit action it recorded.
  const explicitDepthPresetRef = useRef(null);
  const [showRelations, setShowRelations] = useState(true);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  // V93-F3 (N9/P7): the linear concept list, a panel over the canvas (works without it).
  const [conceptListOpen, setConceptListOpen] = useState(false);
  const [, setCanvasEditTick] = useState(0);
  const conceptToggleRef = useRef(null);
  const conceptPanelRef = useRef(null);
  const conceptWasOpen = useRef(false);
  // agy review of #231: focus enters the list when it opens and returns to the toggle on close.
  useEffect(() => {
    if (conceptListOpen) {
      const panel = conceptPanelRef.current;
      (panel?.querySelector('[role="treeitem"][tabindex="0"]') || panel?.querySelector("button"))?.focus();
    }
    else if (conceptWasOpen.current) conceptToggleRef.current?.focus();
    conceptWasOpen.current = conceptListOpen;
  }, [conceptListOpen]);
  const [zoom, setZoom] = useState(1);              // readout — nguồn sự thật là bus "scale"
  // Lỗi Lưu/Xuất PNG. Trước đây CHỈ có toast — toast tự tắt sau vài giây, mà lỗi lưu thì
  // map vẫn đang dirty: user quay đi quay lại là mất luôn lý do hỏng, tưởng đã lưu xong.
  // Banner ở lại tới khi tự đóng hoặc tới lần thao tác sau.
  const [errorMsg, setErrorMsg] = useState(null);
  const [renderState, setRenderState] = useState("idle");
  const [renderError, setRenderError] = useState(null);
  const [contextOverflowOpen, setContextOverflowOpen] = useState(false);
  const [mapSelectorOpen, setMapSelectorOpen] = useState(false);
  // Keep the library open while the create route is still being decided, then
  // close it once that settles (SidebarRight owns the create intent).
  const wasCreatePending = useRef(false);
  useEffect(() => {
    if (wasCreatePending.current && !data.createPending) setMapSelectorOpen(false);
    wasCreatePending.current = Boolean(data.createPending);
  }, [data.createPending]);

  // Escape or any pointer press outside the overflow menu dismisses it. Without
  // this the open menu stays on top of the canvas and the next topic tap lands on
  // one of its items instead of the topic (mobile first-click defect).
  useEffect(() => {
    if (!contextOverflowOpen) return undefined;
    const onKey = (e) => { if (e.key === "Escape") setContextOverflowOpen(false); };
    const onPointer = (e) => { if (!e.target.closest?.(".mm-toolbar-menu-wrap")) setContextOverflowOpen(false); };
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onPointer, true);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onPointer, true);
    };
  }, [contextOverflowOpen]);
  // Round 8 redesign: expand/collapse state lives on mind-elixir's own live
  // nodeData tree (`node.expanded`), not React state — mirroring it into a
  // separate state value would risk drifting from the real render. This
  // setter is a pure "please re-render, something in that tree changed"
  // bump; the value itself is never read — everything derived from it below
  // (selectedExpanded, selectedHasChildren) re-reads the live tree fresh on
  // every render regardless of what triggered it.
  const [, setExpandTick] = useState(0);

  // Export Studio (Round: Export Studio + expand/collapse redesign).
  const [exportOpen, setExportOpen] = useState(false);
  // PR C2 — Appearance V2. `appearance` is this map's own saved canvas
  // appearance, seeded fresh from `data.appearance` on every true mount
  // (data.id change — see the mount effect below), then updated locally by
  // the editor's "Áp dụng" without ever touching `data` itself, so a PATCH
  // success never re-triggers the mount effect's recordToMindElixir/
  // refresh() path (that effect's deps are [data?.id, startFitPoll] only).
  const [appearanceOpen, setAppearanceOpen] = useState(false);
  const [appearance, setAppearance] = useState(data?.appearance);
  // PR C2 cold-load race fix — see the dedicated appearance-apply effect
  // below (deps [data?.id, data?.appearance, canvasReadyId, renderState])
  // for why this exists: `canvasReadyId` only becomes `data?.id` AFTER the mount effect
  // has actually built/refreshed the mind-elixir instance for that id, so
  // the appearance effect never touches a not-yet-ready or already-stale
  // instance. `appearanceAppliedRef` makes that effect idempotent and
  // restore-before-reapply (never two overlapping applications, never a
  // leaked connector <style> tag across a map switch or a StrictMode
  // double-invoke) — see .playbook/known-issues.md for the full race.
  const [canvasReadyId, setCanvasReadyId] = useState(null);
  const appearanceAppliedRef = useRef({ mapId: null, signature: null, mind: null, restore: null, resolved: null });
  const [selectionModeActive, setSelectionModeActive] = useState(false);
  const [selectedBranchIds, setSelectedBranchIds] = useState(() => new Set());
  const selectionActiveRef = useRef(false);
  const previousSelectionActiveRef = useRef(false);
  const selectedBranchIdsRef = useRef(selectedBranchIds);
  const branchSelectionHandleRef = useRef(null);
  // Auto-parent context: which ancestor(s) selecting the current explicit
  // picks would pull in (three-set model — see ExportStudioDialog), lifted
  // up here (not local to the dialog) so the canvas markers drawn during
  // Export Selection Mode can show a 2nd-tier "auto-included" tick live,
  // before the user ever opens the dialog, and so suppressing one survives
  // leaving/re-entering selection mode. The dialog receives these as
  // controlled props.
  const [autoParentContext, setAutoParentContext] = useState(true);
  const [suppressedAutoContextIds, setSuppressedAutoContextIds] = useState([]);
  const autoParentContextRef = useRef(autoParentContext);
  const suppressedAutoContextIdsRef = useRef(suppressedAutoContextIds);
  // `contextIds` already excludes anything suppressed (that's what
  // suppression means) — showing the "suppressed, click to restore" state
  // needs the PRE-suppression ancestor set too, so a suppressed id doesn't
  // just silently stop being auto-anything on the canvas.
  const autoContextIdsRef = useRef(new Set());
  const minimalContextIdsRef = useRef(new Set());
  const recomputeAutoContext = () => {
    const mind = mindRef.current;
    if (!mind?.nodeData || selectedBranchIdsRef.current.size === 0) {
      autoContextIdsRef.current = new Set();
      minimalContextIdsRef.current = new Set();
      return;
    }
    try {
      const resolved = resolveExportScope({
        nodeData: mind.nodeData, scopeType: "selected_branches",
        selectedBranchRootIds: [...selectedBranchIdsRef.current], includeDescendants: false,
        contextMode: autoParentContextRef.current ? "minimal" : "none",
        suppressedContextIds: suppressedAutoContextIdsRef.current,
      });
      autoContextIdsRef.current = resolved.contextIds;
      minimalContextIdsRef.current = resolved.minimalContextIds;
    } catch {
      autoContextIdsRef.current = new Set();
      minimalContextIdsRef.current = new Set();
    }
  };

  const degraded = Boolean(data?.generator?.degraded);
  const missing = data?.generator?.missing || [];
  const schemaVersion = Number(data?.schema_version);
  const missingRelations = !Object.prototype.hasOwnProperty.call(data || {}, "relations");
  // "enrichment" is a V2-only per-node field (LLM-added supplementary text).
  // V3 guided nodes never have it (they use note/chunk_refs/node_type
  // instead) -- gating this check to schema_version < 3 fixes every valid,
  // complete V3 map being permanently mislabeled "Sơ đồ cũ · Nâng cấp" below
  // regardless of actual quality (2026-09-24, found via a real production
  // record with real hierarchy/relations still showing the "old map" badge).
  const missingEnrichment = schemaVersion < 3 && Array.isArray(data?.nodes)
    && data.nodes.some((node) => !Object.prototype.hasOwnProperty.call(node || {}, "enrichment"));
  const generatorMissing = Array.isArray(data?.generator?.missing) ? data.generator.missing : [];
  const upgradeRequired = schemaVersion < 2 || missingRelations || missingEnrichment
    || generatorMissing.includes("enrich") || generatorMissing.includes("relations");
  // "Tạo lại" đang chạy nền (SidebarRight bơm generating/progress/onCancel vào
  // data) — banner + nút Huỷ ngay trong toolbar.
  const generating = Boolean(data?.generating);

  // `mind.init()` and `mind.refresh()` (called right below, in the mount
  // effect) both run mind-elixir's own internal layout()->linkDiv()
  // synchronously and unconditionally -- with no container-size check. When
  // this effect runs while the Mind Map pane is still CSS-hidden
  // (WorkspaceContainer keeps every pane mounted, only toggling a `hidden`
  // class -- e.g. right after a page reload lands on Chat), that internal
  // layout computes connector geometry from zero-sized node boxes,
  // producing literal "NaN" in every `.lines path`'s `d` attribute.
  // Reproduced live: reload -> Chat active -> hidden Mind Map pane had 60
  // real nodes / 7 total paths, all 7 "NaN", canvas 0x0 -- sitting in the
  // DOM for however long the user stayed on another tab. `fitIfReady`
  // below already repairs this correctly once the pane becomes visible
  // (confirmed live, NaN->0 within ~0.18-1.6s, no visible broken frame
  // since the pane is `display:none` the whole time) -- that mechanism is
  // untouched here. This only stops the invalid markup from persisting in
  // the meantime: neutralizes it to an empty (harmless, valid) `d` in the
  // SAME tick it's created, instead of leaving "NaN" sitting there
  // indefinitely for anything that reads the DOM while hidden (a screen
  // reader, "Xuất PNG", devtools). A no-op when the pane is already visible
  // (real geometry never produces NaN in the first place).
  const sanitizeHiddenNaNPaths = (el) => {
    if (!el || (el.clientWidth > 0 && el.clientHeight > 0)) return;
    el.querySelectorAll(".lines path, .subLines path").forEach((p) => {
      if ((p.getAttribute("d") || "").includes("NaN")) p.setAttribute("d", "");
    });
  };

  // Returns true once the repair is VERIFIED to have actually worked, false
  // if the caller (the polling loop below) should keep retrying.
  const fitIfReady = useCallback(() => {
    const el = containerRef.current;
    const mind = mindRef.current;
    if (!mind || !el || el.clientWidth <= 0 || el.clientHeight <= 0) return false;
    // 2026-09-24: `scaleFit()` only computes a zoom/pan transform from the
    // node elements' EXISTING offsetWidth/offsetHeight -- it never calls
    // `layout()`/`linkDiv()`, so it cannot repair the broken NaN root-level
    // `.lines` connector paths that `mind.init()` produces when it first ran
    // against this same 0x0 container (verified against mind-elixir's own
    // source: `scaleFit` and `linkDiv` are two separate, unrelated
    // functions). `layout()` recomputes every node's real position from
    // `this.nodeData` (safe, no args, no data loss); `linkDiv()` redraws the
    // connector paths from those positions -- same pair mind-elixir's own
    // `refresh()` runs.
    //
    // NOT gated by pendingFitRef: the first caller to report a positive
    // width/height is not reliably the container's SETTLED size -- it can
    // run mid CSS-transition (the right panel's own
    // `transition-transform duration-200`, tab-switch animations), so a
    // one-shot repair could still run against a transitional, still-wrong
    // size and never get a second chance. layout()+linkDiv() are cheap and
    // idempotent -- mind-elixir already reruns them on every theme toggle --
    // so rerunning them on every qualifying call is safe.
    setRenderState("laying_out");
    if (isRootOnly(mind)) reapplyRootOnly(mind);
    else mind.layout?.();
    setRenderState("linking");
    if (!isRootOnly(mind)) mind.linkDiv?.();
    // 2026-09-24: `el.clientWidth > 0` alone is NOT a reliable readiness
    // signal -- reproduced live: the container reported a real width on the
    // very first poll frame, layout()+linkDiv() ran, and the `.lines` paths
    // were STILL `NaN` (something layout() itself measures internally --
    // e.g. the root topic element's own offsetWidth/offsetHeight, per
    // mind-elixir's source -- was not yet settled even though the outer
    // container's width already was). Verify the actual rendered output
    // instead of trusting the proxy: if any root-level connector path still
    // contains "NaN", the repair did not really take -- report not-ready so
    // the poll keeps retrying on a later frame instead of giving up early.
    setRenderState("validating");
    const validation = validateMindMapRender(el);
    if (!validation.ok) return false;
    if (pendingFitRef.current) {
      pendingFitRef.current = false;
      // Desktop keeps the plain whole-tree fit (unchanged from before W5-3).
      if (typeof window !== "undefined" && window.innerWidth < MOBILE_FIT_BREAKPOINT) fitMobileFirstLevel(mind, el);
      else mind.scaleFit?.();
    }
    setRenderError(null);
    setRenderState("ready");
    return true;
  }, []);

  // 2026-09-24: starts a single polling loop that keeps calling
  // fitIfReady() -- cheap when not ready (an early-return on clientWidth)
  // -- until it reports success, WHETHER OR NOT the pane is visible yet.
  // This replaced three earlier designs, all tried live and confirmed
  // broken:
  //
  // - A 60-frame (~1s) capped rAF poll: too short. WorkspaceContainer
  //   mounts a pane's content as soon as it HAS data, not when it becomes
  //   the active tab, so the container can stay hidden for however long
  //   the user takes to click into Mind Map -- an unbounded, user-paced
  //   interval, not a brief settling delay.
  // - An IntersectionObserver restarting an uncapped rAF poll on every
  //   "became visible" report: fires REPEATEDLY during the right panel's
  //   own CSS transition, and cancelling + restarting the poll on every
  //   firing kept resetting it before it landed a frame where geometry
  //   was actually correct.
  // - A single continuous, uncapped rAF poll (no observer at all): still
  //   confirmed broken live, and root-caused precisely this time --
  //   `document.visibilityState` was `"hidden"` for the Cloud Browser tab
  //   used for verification (confirmed directly: a bare rAF loop's own
  //   counter stayed at exactly 0 after 5+ real seconds). Chrome fully
  //   SUSPENDS requestAnimationFrame callbacks for a tab it considers
  //   backgrounded -- not throttles, suspends -- so an rAF-driven poll
  //   never ran even once in that environment, while a manual synchronous
  //   `mind.layout(); mind.linkDiv()` call (unaffected by rAF suspension)
  //   fixed it instantly every single time, in every round. `setTimeout`
  //   is throttled in a hidden tab (backed off to ~1s between calls after
  //   a few seconds) but, unlike rAF, is never fully suspended -- it still
  //   reliably fires. Switching to it fixes the exact failure mode that
  //   produced five straight "still broken live" results, and is at least
  //   as good for a real, foreground, visible tab (rAF and a ~16ms
  //   setTimeout both settle within a frame or two there).
  //
  // pollActiveRef guards against a second concurrent poll (e.g. an
  // unrelated re-render) rather than against any specific external
  // trigger.
  //
  // The repair budget (VISIBLE_REPAIR_TIMEOUT_MS) counts only time the
  // container actually has real size. The budget starts on the first tick
  // that sees a sized container and is cleared whenever the container drops
  // back to 0x0, so hidden time never consumes it. A deadline counted from
  // mount expired while the pane was still hidden and left the error banner
  // up after the pane became visible, because nothing restarted the poll.
  // Returns a cleanup function so callers can cancel it (unmount).
  const startFitPoll = useCallback(() => {
    if (pollActiveRef.current) return () => {};
    pollActiveRef.current = true;
    let cancelled = false;
    let timer = null;
    let visibleDeadline = null;
    const stop = () => { cancelled = true; pollActiveRef.current = false; if (timer) clearTimeout(timer); if (renderPollStopRef.current === stop) renderPollStopRef.current = null; };
    const poll = () => {
      if (cancelled) return;
      const el = containerRef.current;
      if (!el || el.clientWidth <= 0 || el.clientHeight <= 0) {
        visibleDeadline = null;
        timer = setTimeout(poll, 16);
        return;
      }
      const now = typeof performance !== "undefined" ? performance.now() : Date.now();
      if (visibleDeadline === null) visibleDeadline = now + VISIBLE_REPAIR_TIMEOUT_MS;
      if (fitIfReady()) { stop(); return; }
      if (now >= visibleDeadline) {
        pollActiveRef.current = false;
        renderPollStopRef.current = null;
        setRenderError("Không thể dựng connector trong thời gian cho phép.");
        setRenderState("error");
        return;
      }
      timer = setTimeout(poll, 16);
    };
    timer = setTimeout(poll, 16);
    renderPollStopRef.current = stop;
    return stop;
  }, [fitIfReady]);

  const retryRender = useCallback(() => {
    renderPollStopRef.current?.();
    setRenderError(null);
    setRenderState("waiting_for_size");
    pendingFitRef.current = true;
    renderPollStopRef.current = startFitPoll();
  }, [startFitPoll]);

  // Create once per mounted viewer. Switching saved maps refreshes this same
  // public Mind Elixir instance instead of rebuilding the canvas.
  useEffect(() => {
    if (!containerRef.current || !data) return;
    // Branch picks are scoped to one saved map. Keep them sticky while the
    // user closes/reopens Export Studio on that map, but never carry their
    // ids into the next in-place `mind.refresh()`.
    setSelectionModeActive(false);
    setSelectedBranchIds(new Set());
    setAutoParentContext(true);
    setSuppressedAutoContextIds([]);
    // New map identity (true mount or an A->B switch): no explicit depth
    // choice carries over. Initial load has no explicit action to prefer,
    // so this intentionally falls back to matchDepthPreset's structural read.
    explicitDepthPresetRef.current = null;
    renderPollStopRef.current?.();
    setRenderState("mounting");
    setRenderError(null);
    setDirty(false);
    setSaving(false);
    setZoom(1);
    setErrorMsg(null);
    const { mindData, sidecar } = recordToMindElixir(data);
    let mind = mindRef.current;
    if (!mind) {
      mind = new MindElixir({
        el: containerRef.current,
        direction: MindElixir.SIDE,
        compact: true,
        editable: true,
        contextMenu: true,
        toolBar: false,
        keypress: true,
        allowUndo: true,
        mouseSelectionButton: 2,
        theme: THEME,
      });
      mind.init(mindData);
      mindRef.current = mind;

      mind.bus.addListener("scale", (v) => setZoom(v));
      mind.bus.addListener("selectNodes", (nodes) => {
        controller.onNodeSelected(nodes);
      });
      mind.bus.addListener("operation", () => {
        setDirty(true);
        setCanvasEditTick((v) => v + 1); // V93-F3: the open concept list follows unsaved canvas edits
        reapplyRootOnly(mind);
      });
      // Clicking a per-node caret calls mind-elixir's own `expandNode`,
      // which fires this bus event (dist/MindElixir.js) — but NOT for
      // `expandNodeAll` (verified: no bus.fire in that function). The
      // floating toolbar's own single-branch toggle below calls
      // expandNodeAll directly and bumps expandTick itself right after,
      // so this listener only needs to cover the caret's path.
      mind.bus.addListener("expandNode", () => {
        // A per-node caret click is a manual mutation, not a preset click —
        // any explicit preset choice in force no longer describes the tree.
        explicitDepthPresetRef.current = null;
        setExpandTick((v) => v + 1);
      });
    } else {
      clearRootOnly(mind);
      mind.refresh?.(mindData);
      mind.clearHistory?.();
    }
    sanitizeHiddenNaNPaths(containerRef.current);
    controller.registerMindInstance(mind, sidecar);
    // PR C2 — seed the editor's local draft state here; the actual LIVE_SAFE
    // apply to the canvas happens in the dedicated effect below, gated on
    // `canvasReadyId === data?.id` so it only ever runs against an instance
    // that has genuinely finished init()/refresh() for THIS map (cold-load
    // race fix — see .playbook/known-issues.md).
    setAppearance(data?.appearance);
    setCanvasReadyId(data?.id);
    setZoom(mind.scaleVal || 1);
    // Round 8: selectedHasChildren/selectedExpanded below are derived at
    // render time from `mindRef.current` — a REF, which doesn't itself
    // trigger a re-render when it's newly populated here. `setZoom` right
    // above usually forces one anyway (mount effect runs before first
    // paint, so `zoom` state is still its initial `1` and `mind.scaleVal`
    // is also 1 -- Object.is(1,1) makes THAT particular setState a no-op
    // bail-out), so it can't be relied on. This one exists purely to
    // guarantee at least one real re-render happens once mindRef is ready,
    // so a node selected before this component finished mounting (or a
    // fresh map switch) doesn't leave the contextual branch toggle
    // permanently absent.
    setExpandTick((v) => v + 1);
    pendingFitRef.current = true;
    // 2026-09-24: a short bounded poll (~1s) is NOT long enough here --
    // reproduced live: WorkspaceContainer mounts every pane's content as
    // soon as it HAS data (not when it becomes the active tab), toggling
    // visibility with a CSS `hidden` (display:none) class on an ancestor.
    // If the map arrives while the user is still on the Chat tab, this
    // effect runs -- and the poll below -- while that ancestor is still
    // hidden, `containerRef.current.clientWidth` stays 0 for as long as the
    // user takes to click into the Mind Map tab (an UNBOUNDED, user-paced
    // interval, not a settling delay), and a 1-second poll exhausts and
    // gives up long before that click ever happens (confirmed live:
    // clientWidth/height were still exactly 0 five real seconds after
    // mount). `startFitPoll` (declared below `fitIfReady`) has no such cap
    // -- it keeps retrying, cheaply, until the pane genuinely becomes
    // visible, however long that takes.
    setRenderState("waiting_for_size");
    renderPollStopRef.current = startFitPoll();
    return () => renderPollStopRef.current?.();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data?.id, startFitPoll]);

  // PR C2 cold-load race fix. The mount effect above keys ONLY on
  // [data?.id, startFitPoll] (deliberately — a local "Áp dụng" PATCH success
  // must never re-trigger recordToMindElixir/refresh()). Applying appearance
  // directly inside that effect inherited the same blind spot: if `data`
  // for the CURRENT id is first seen with `appearance` still absent/stale
  // (e.g. the record that made `hasMindmap` true arrived before a later
  // update to the same object populated `appearance`), the canvas was stuck
  // on default forever — the mount effect would never run again for that
  // id, so the correct appearance never got a second chance to apply.
  // Reproduced live: a freshly opened tab's first load showed the map with
  // zero saved-appearance styling while the server record already had it;
  // reloading again (same tab, no further state) then showed it correctly.
  //
  // Fix: a separate effect, keyed on the actual data that determines what
  // SHOULD be on screen — `data?.id`, `data?.appearance`, and
  // `canvasReadyId` (set by the mount effect only once init()/refresh() has
  // actually run for this id). It re-fires whenever any of those change,
  // not just on id change, so a late-arriving/updated appearance for the
  // SAME id gets applied instead of silently stranded.
  //
  // `canvasReadyId !== data?.id` is the "instance not ready yet for this
  // map" guard — covers both "mind.init() for id B hasn't committed yet"
  // (switching maps) and "this is the very first render, mindRef.current is
  // still null" (cold load) in one check, with no setTimeout/polling: the
  // mount effect flips it the moment the instance is actually ready, and
  // this effect reacts to that like any other dependency.
  //
  // `appearanceAppliedRef` makes the apply idempotent per (mapId, resolved
  // signature, mind instance) and restore-before-reapply: every run undoes
  // exactly what the PREVIOUS run of this effect applied (via the cleanup
  // function, which React always runs before the next effect body — never
  // concurrently) before applying the new one. This is what stops a
  // connector <style data-mm-appearance-connector> tag — appended once per
  // `applyLiveCanvasAppearance` call, never deduped by that function itself
  // — from accumulating across a map switch, a same-map re-render, or a
  // React StrictMode dev double-invoke (mount → cleanup → mount): the
  // cleanup from the first invoke restores cleanly before the second invoke
  // re-applies, so the end state is identical to a single invoke.
  useEffect(() => {
    const mind = mindRef.current;
    if (!mind || canvasReadyId !== data?.id) return undefined;
    // Real-browser-only race, found via Playwright against the fixture
    // harness at mobile width (390px): the one-shot mobile `scaleFit()` can
    // rewrite topic inline styles while computing its final transform,
    // wiping an appearance applied before that pass even though nothing in
    // THIS component's React tree reran or cleaned up. jsdom never catches
    // this because it doesn't lay anything out for real.
    // Gating on `renderState === "ready"` — the SAME settled signal
    // `fitIfReady` itself defines, already proven for exactly this class of
    // "mind-elixir hasn't finished its own internal layout yet" problem —
    // means this effect's apply always runs strictly after every
    // mind-elixir-internal pass for this mount, narrow viewport included.
    if (renderState !== "ready") return undefined;
    const resolved = resolveCanvasAppearance({ savedAppearance: data?.appearance });
    const signature = JSON.stringify(resolved);
    const prevApplied = appearanceAppliedRef.current;
    if (prevApplied.mind === mind && prevApplied.mapId === data.id && prevApplied.signature === signature) {
      return undefined; // already exactly this — no-op, not a fresh restore+reapply
    }
    prevApplied.restore?.();
    const restore = applyLiveCanvasAppearance({ mind, resolved });
    appearanceAppliedRef.current = { mapId: data.id, signature, mind, restore, resolved };
    return () => {
      restore();
      if (appearanceAppliedRef.current.restore === restore) {
        appearanceAppliedRef.current = { mapId: null, signature: null, mind: null, restore: null, resolved: null };
      }
    };
  }, [data?.id, data?.appearance, canvasReadyId, renderState]);

  // Round 8 — per-node branch caret a11y (see mindElixirExpandDecorator.js
  // for why this has to be a MutationObserver rather than a one-shot pass:
  // mind-elixir replaces, not mutates, <me-epd> on every internal
  // re-render). The container div itself is created once and persists
  // across map switches (this component's whole "create once, refresh in
  // place" architecture — see the mount effect above), so one observer for
  // the component's lifetime is correct; it doesn't need to re-attach when
  // `data.id` changes.
  useEffect(() => attachExpandDecorator(containerRef.current), []);

  // Export Selection Mode — same "attach once, container persists across
  // map switches" lifecycle as the expand decorator above. `isActiveRef`/
  // `isSelectedFn` read refs kept in sync by the two effects right below,
  // not the raw state values directly: the decorator's own callbacks run
  // from real DOM events (imperative, outside React's render cycle), so
  // they need the CURRENT value at call time, not whatever was captured in
  // this effect's closure when it ran once on mount.
  useEffect(() => {
    const handle = attachBranchSelectionMode(containerRef.current, {
      isActiveRef: selectionActiveRef,
      isSelectedFn: (id) => selectedBranchIdsRef.current.has(id),
      isAutoContextFn: (id) => !selectedBranchIdsRef.current.has(id) && autoContextIdsRef.current.has(id),
      isAutoSuppressedFn: (id) => (
        !selectedBranchIdsRef.current.has(id)
        && minimalContextIdsRef.current.has(id)
        && suppressedAutoContextIdsRef.current.includes(id)
      ),
      onToggle: (id) => setSelectedBranchIds((prev) => {
        const next = new Set(prev);
        if (next.has(id)) next.delete(id); else next.add(id);
        return next;
      }),
      onToggleAutoContext: (id) => setSuppressedAutoContextIds((prev) => (
        prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
      )),
    });
    branchSelectionHandleRef.current = handle;
    return handle.detach;
  }, []);
  useEffect(() => {
    selectionActiveRef.current = selectionModeActive;
    branchSelectionHandleRef.current?.resync();
    if (selectionModeActive && !previousSelectionActiveRef.current) {
      queueMicrotask(() => containerRef.current?.querySelector("me-export-check")?.focus());
    }
    previousSelectionActiveRef.current = selectionModeActive;
  }, [selectionModeActive]);
  useEffect(() => {
    selectedBranchIdsRef.current = selectedBranchIds;
    recomputeAutoContext();
    branchSelectionHandleRef.current?.resync();
  }, [selectedBranchIds]);
  useEffect(() => {
    autoParentContextRef.current = autoParentContext;
    suppressedAutoContextIdsRef.current = suppressedAutoContextIds;
    recomputeAutoContext();
    branchSelectionHandleRef.current?.resync();
  }, [autoParentContext, suppressedAutoContextIds]);

  useEffect(() => () => {
    pendingFitRef.current = false;
    renderPollStopRef.current?.();
    mindRef.current?.destroy?.();
    mindRef.current = null;
    containerRef.current && (containerRef.current.innerHTML = "");
  }, []);

  // Sprint I fix (P0-1): mind-elixir merges `THEME.cssVar` with its OWN
  // internal light/dark default palette at `changeTheme()` time based on
  // `this.theme.type` (dist/MindElixir.js ~line 2041) — a ONE-TIME merge done
  // at `mind.init()`, not a live CSS cascade. useTheme.js just toggles
  // `html.dark` with no context/event other components can subscribe to, so
  // toggling dark mode after mount never re-ran that merge — node fills froze
  // at whichever theme was active on first render. A MutationObserver on
  // `<html>`'s class (self-contained here, no app-wide state/context change)
  // re-invokes the library's own public `changeTheme()` so it re-resolves
  // against the CURRENT `html.dark` state.
  //
  // Final QA fix: `changeTheme()` ALONE only updates node fill/text colors —
  // it does not recompute connector paths. On a real multi-branch document
  // (verified live on a real generated graph, not just the small harness
  // dataset earlier passes were checked against), the subLines connectors
  // went stale/NaN after a theme toggle — visible as missing or malformed
  // curves, console errors ("<path> attribute d: Expected number, "M NaN
  // 0..."). mind-elixir's own `refresh()` calls `changeTheme()` THEN
  // `layout()` THEN `linkDiv()` in sequence (dist/MindElixir.js, the
  // function assigned to `refresh`) — that's the real contract; a bare
  // `changeTheme()` call was always incomplete. Not calling `refresh()`
  // itself: it also reassigns `this.nodeData` from its argument and calls
  // `toCenter()`, which would wipe the current tree unless passed a fully
  // reconstructed data object and would recenter the view out from under
  // the user's current pan/zoom — `layout()` + `linkDiv()` alone give the
  // same connector-geometry fix without either side effect.
  useEffect(() => {
    const html = document.documentElement;
    const observer = new MutationObserver(() => {
      const mind = mindRef.current;
      const el = containerRef.current;
      if (!mind || !el) return;
      renderPollStopRef.current?.();
      pendingFitRef.current = false;
      mind.changeTheme?.(THEME);
      if (el.clientWidth <= 0 || el.clientHeight <= 0) {
        setRenderState("waiting_for_size");
        renderPollStopRef.current = startFitPoll();
        return;
      }
      setRenderState("laying_out");
      if (isRootOnly(mind)) reapplyRootOnly(mind);
      else mind.layout?.();
      setRenderState("linking");
      if (!isRootOnly(mind)) mind.linkDiv?.();
      setRenderState("validating");
      if (validateMindMapRender(el).ok) setRenderState("ready");
      else renderPollStopRef.current = startFitPoll();
      // `changeTheme()` above rewrites every node's fill/text color from
      // mind-elixir's own light/dark palette — the exact same properties
      // the dedicated appearance effect (below) sets. Whichever ran most
      // recently wins; without this, a theme toggle on a map with a saved
      // appearance silently reverts it to the native theme colors until
      // something else happens to re-trigger that other effect. Reapply
      // the SAME resolved appearance this instance already has (tracked in
      // appearanceAppliedRef by the appearance effect) on top of the fresh
      // theme, restoring its own previous connector <style> tag first so a
      // toggle never leaves two behind.
      const applied = appearanceAppliedRef.current;
      if (applied.mind === mind && applied.resolved) {
        applied.restore?.();
        const restore = applyLiveCanvasAppearance({ mind, resolved: applied.resolved });
        appearanceAppliedRef.current = { ...applied, restore };
      }
    });
    observer.observe(html, { attributes: true, attributeFilter: ["class"] });
    return () => observer.disconnect();
  }, [startFitPoll]);

  // Final QA fix (2nd bug, same family): WorkspaceContainer mounts every
  // pane's content as soon as it HAS data, toggling only CSS `hidden`
  // (display:none) to switch tabs — mind-elixir's own effect above doesn't
  // know about that: if the mindmap arrives while the user is still on the
  // Chat tab, `mind.init()` (and its internal first layout()/linkDiv()) runs
  // against a 0x0 container (display:none collapses every descendant's
  // offsetWidth/offsetHeight to 0), producing the exact same NaN subLines
  // paths as the dark-mode bug above.
  //
  // 2026-09-24: this used to be a ResizeObserver, then an
  // IntersectionObserver, both meant to catch the hidden -> visible
  // transition and (re)start the repair poll at that moment. Both were
  // tried live and confirmed broken -- see the long comment on
  // `startFitPoll` above for exactly how. No observer-based "catch the
  // transition" effect exists here anymore: `startFitPoll()` (called once,
  // in the mount effect below) already runs continuously until real
  // geometry exists, regardless of when the pane becomes visible, which
  // makes a separate visibility-detection effect redundant -- one moving
  // part sidesteps needing to correctly time an external signal at all.

  // Background-pan fix: dragging the empty canvas is supposed to move the
  // viewport (constructor sets `mouseSelectionButton: 2` specifically to
  // free the LEFT button for panning, right button for box-select). It
  // never did — confirmed live: `.map-canvas`'s `translate3d(...)` was
  // byte-identical before/after a left-button drag from empty space.
  // Root cause is inside mind-elixir 5.13.0 itself (dist/MindElixir.js,
  // the pointerdown handler `u`): `if (editable && target.className ===
  // "map-container" && button === 0 && pointerType === "mouse") { ptState =
  // BoxSelect; return }` fires UNCONDITIONALLY on left-button-down over the
  // bare canvas, ignoring `mouseSelectionButton` entirely, and returns
  // before the pan-button logic below it (which DOES respect the config)
  // ever runs. `BoxSelect` then has no `pointermove` case in the library's
  // own switch, so it's a silent dead end — no pan, no visible selection
  // box either. Can't patch node_modules. Mind-elixir does expose a public,
  // typed `move(dx, dy, smooth?)` (used internally for wheel-panning, see
  // dist/MindElixir.js `e.move(-deltaX, -deltaY)`) that reads/writes the
  // live `.map-canvas` transform mind-elixir itself later re-parses from
  // the DOM — safe to drive from outside. Attached to the WRAPPER
  // (`canvasWrapRef`, parent of the node mind-elixir binds to) so it fires
  // independently of — not fighting — mind-elixir's own inert BoxSelect
  // branch. Gated to `<me-tpc>` misses (mind-elixir topics are the custom
  // element `<me-tpc>`, not a `.me-tpc` class) so node drag/reparent still
  // goes through mind-elixir's own Drag state untouched.
  useEffect(() => {
    const wrap = canvasWrapRef.current;
    if (!wrap) return;
    let pan = null;
    const onDown = (e) => {
      // Round 2 real-browser find: without ".mm-selection-bar" here,
      // setPointerCapture(wrap) below hijacks the CLICK that follows a
      // pointerdown on the bar's own buttons — Chromium redirects the
      // synthesized click's target to the captured element (`wrap`)
      // instead of the button, so "Tiếp tục"/"Xóa chọn"/"Hủy" silently do
      // nothing. jsdom doesn't model pointer-capture click redirection, so
      // this was invisible to every jsdom-based test; only caught by
      // driving a real Chromium instance (see e2e-fixture's multi-branch
      // export spec).
      // Same class of bug, same fix, for `me-export-check` (hotfix round):
      // pointerdown/mousedown correctly hit the checkbox (confirmed once
      // mindmap.css's own missing `pointer-events: auto` on it was fixed),
      // but without it excluded HERE too, this same setPointerCapture(wrap)
      // still fires on that pointerdown and hijacks mouseup/click to `wrap`
      // a moment later — the checkbox's own click listener never runs.
      // Real evidence (Playwright event-target log): pointerdown/mousedown
      // target ME-EXPORT-CHECK, then mouseup/click both retarget to the
      // canvas wrap div. The CSS fix alone was necessary but not
      // sufficient; this exclusion is the other half.
      if (e.button !== 0 || e.target.closest("me-tpc, me-epd, me-export-check, .mm-floating-toolbar, .mm-legend, .mm-fullscreen-corner, .mm-selection-bar, .mm-concept-panel")) return;
      pan = { x: e.clientX, y: e.clientY, id: e.pointerId };
      wrap.setPointerCapture?.(e.pointerId);
    };
    const onMove = (e) => {
      if (!pan || e.pointerId !== pan.id) return;
      // No button held: the pointerup was lost (released outside the window, or a browser that
      // drops it off-viewport). End the pan instead of letting a plain hover drag the canvas.
      if (e.pointerType === "mouse" && e.buttons === 0) { onUp(e); return; }
      const dx = e.clientX - pan.x;
      const dy = e.clientY - pan.y;
      pan.x = e.clientX;
      pan.y = e.clientY;
      mindRef.current?.move?.(dx, dy);
    };
    const onUp = (e) => {
      if (!pan || e.pointerId !== pan.id) return;
      wrap.releasePointerCapture?.(e.pointerId);
      pan = null;
    };
    wrap.addEventListener("pointerdown", onDown);
    wrap.addEventListener("pointermove", onMove);
    wrap.addEventListener("pointerup", onUp);
    wrap.addEventListener("pointercancel", onUp);
    return () => {
      wrap.removeEventListener("pointerdown", onDown);
      wrap.removeEventListener("pointermove", onMove);
      wrap.removeEventListener("pointerup", onUp);
      wrap.removeEventListener("pointercancel", onUp);
    };
  }, []);

  // PR#8: thread dirty lên SidebarRight (data.onDirtyChange) — parent cần biết
  // để confirm TRƯỚC khi "Tạo lại" thay thế bản đang sửa (fix thật của known-issue
  // "Tạo lại xong ghi đè chỉnh sửa chưa lưu"). Unmount → báo false (hết phiên sửa).
  useEffect(() => {
    data?.onDirtyChange?.(dirty);
  }, [dirty]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => { data?.onDirtyChange?.(false); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Task 8: explicit Save → PUT /mindmaps/<id>. Only reachable when the button
  // is rendered (data.id real + not "preview" + not generating — see JSX
  // below), so `data.id` is safe to PUT here.
  const handleSave = async () => {
    const mind = mindRef.current;
    // `saving` in the guard: the button's disabled attr alone isn't a guarantee
    // against double invocation (e.g. a queued second click before re-render).
    if (!mind || !dirty || saving) return;
    setSaving(true);
    setErrorMsg(null);   // thử lại → bỏ lỗi lần trước, đừng để banner cũ gây hiểu nhầm
    try {
      const record = mindElixirToRecord(mind.getData(), controller.sidecarRef.current, data);
      const saved = await updateMindmap(data.id, record);
      setDirty(false);
      toast("Đã lưu sơ đồ", { type: "success" });
      data.onSaved?.(saved); // SidebarRight bơm callback để cập nhật list + showModalMap
    } catch (err) {
      // Banner (không phải toast): map còn dirty, lý do hỏng phải ở lại trước mắt user.
      setErrorMsg(`Không lưu được: ${err.message}`);
    } finally {
      setSaving(false);
    }
  };

  // Đọc trần/sàn từ CHÍNH instance (mind-elixir 5.13 set `this.scaleMin = 0.2`,
  // `this.scaleMax = 1.4` trong constructor) thay vì hardcode: guard trong `scale()` của
  // thư viện là REJECT chứ không phải clamp —
  //   `if (e < this.scaleMin && e < this.scaleVal || e > this.scaleMax && e > this.scaleVal) return`
  // — nên clamp cũ 0.4–2 vượt trần thật 1.4: nút "Phóng to" im lặng chết ở 1.4 mà không
  // báo gì. Kẹp theo số của instance thì scale() luôn nhận và readout luôn khớp map.
  const zoomBy = useCallback((delta) => {
    const mind = mindRef.current;
    if (!mind) return;
    mind.scale(nextScale(mind.scaleVal, delta, { min: mind.scaleMin, max: mind.scaleMax }));
  }, []);

  // scaleFit() tự căn theo bounding box của nodes (dist: `Ce(this, !0)` — tham số `true`
  // ÉP nhánh căn-theo-nodes bất kể option `alignment`), nên KHÔNG cần truyền
  // `alignment: "nodes"` vào constructor và không đụng gì tới `toCenter()` mặc định.
  // Nó chỉ thu nhỏ, không phóng to quá 100% (`1 / Math.max(1, ...)`).
  // `?.()` phòng version drift: thiếu method thì no-op, không ném trong onClick.
  const fitView = useCallback(() => { mindRef.current?.scaleFit?.(); }, []);

  // toCenter() GIỮ NGUYÊN scaleVal (dist: `pn` vẽ lại transform với `scale(${this.scaleVal})`)
  // → "về khung nhìn gốc" phải gọi CẢ HAI, scale trước rồi mới căn giữa.
  const resetView = useCallback(() => {
    const mind = mindRef.current;
    if (!mind) return;
    mind.scale(1);
    mind.toCenter();
  }, []);

  // Click vào readout = chỉ trả thu phóng về 100%, giữ nguyên vị trí đang xem.
  const resetZoom = useCallback(() => { mindRef.current?.scale(1); }, []);

  // Expand/Collapse (round 8) — Feasibility check before writing any of this
  // (see docs/VISUAL_IDENTITY_WORKSPACE_REDESIGN.md): mind-elixir 5.13's own
  // TYPED public prototype (node_modules/mind-elixir/dist/types/index.d.ts)
  // exposes `expandNodeAll(el: Topic, isExpand?: boolean)`, and its actual
  // implementation (dist/MindElixir.js) captures the target node's screen
  // position, toggles `expanded` on it AND every descendant, re-renders,
  // then calls `this.move()` to put that SAME node back at the SAME screen
  // position — a real, built-in viewport-preserving mechanism, not
  // something bolted on here. Scale/zoom is never touched by it either.
  // `findEle(id)` is the same public lookup `useMindMapController.jumpTo`
  // already uses elsewhere in this codebase — no private DOM querying, no
  // internals poked, no instance rebuild.
  //
  // Deliberately NOT implemented this round: a Layout/orientation control
  // (initLeft/initRight/initSide). Those are equally public and typed, but
  // their own implementation unconditionally ends in `toCenter()` — it
  // recenters the pan position every time (zoom is preserved, verified in
  // the same dist file, but center is not) as an intrinsic part of what a
  // direction change even means, not a side effect avoidable by calling the
  // API differently. That conflicts with this round's explicit "preserve
  // viewport center" bar, and there is no public way to change direction
  // without it — so it's deferred rather than shipped as a control that
  // silently violates that bar. See the epic-closing report for the exact
  // API/version citation.
  //
  // Round 8 REDESIGN (2026-09-28 — Export Studio round): the toolbar used to
  // show two always-present buttons ("Mở rộng"/"Thu gọn") whose LABELS
  // changed based on selection, both still doing the same "selected branch
  // or whole map" scoping. New spec: exactly ONE contextual action, shown
  // only when a node with children is selected — global "expand/collapse
  // everything" and depth presets move to the overflow menu permanently,
  // independent of whatever's currently selected. Two separate helpers
  // below, matching that split; neither invents a new toggle mechanism —
  // both still call mind-elixir's own public `expandNodeAll` (see the
  // feasibility note above this block, unchanged and still accurate for
  // both call sites) or `layout()+linkDiv()` for the depth case, the same
  // side-effect-free re-render pair `fitIfReady` already established.
  //
  // Derived fresh on every render (not memoized): mind-elixir's node tree
  // can change (a caret click, this toolbar's own button) without React
  // knowing on its own — `expandTick`'s only job is forcing a re-render so
  // these reads happen again, not carrying any value itself.
  const selectedId = controller?.selected?.id;
  // H3A — Export Studio reads `lastSelectedForExport` (owned by
  // useMindMapController), not the live, clearable `selected`: closing the
  // node-detail panel clears `selected` via `clearSelectedNode({
  // preserveExportIntent: true })` so the panel itself can be re-opened for
  // the same node, but that alone must not make Export Studio forget which
  // branch was picked. Leaving the mindmap workspace or switching maps
  // clears BOTH (see useMindMapController.js), so a stale pick never
  // survives either of those stronger "start fresh" signals.
  const exportSelectedNodeId = selectedId || controller?.lastSelectedForExport || null;
  const selectedTopicEl = findTopicSafely(mindRef.current, selectedId);
  const selectedNodeObj = selectedTopicEl?.nodeObj;
  const selectedHasChildren = Boolean(selectedNodeObj?.children?.length);
  const selectedExpanded = selectedNodeObj?.expanded !== false;
  const activeDepthPreset = explicitDepthPresetRef.current !== null
    ? explicitDepthPresetRef.current
    : matchDepthPreset(mindRef.current);

  const toggleSelectedBranch = useCallback(() => {
    const mind = mindRef.current;
    const id = controller?.selected?.id;
    if (!mind || !id) return;
    const topic = findTopicSafely(mind, id);
    const nodeObj = topic?.nodeObj;
    if (!topic || !nodeObj?.children?.length) return;
    mind.expandNodeAll(topic, nodeObj.expanded === false);
    // Manual branch-level toggle, not a depth-preset click — same reasoning
    // as the per-node caret listener above.
    explicitDepthPresetRef.current = null;
    setExpandTick((v) => v + 1); // expandNodeAll fires no bus event of its own
  }, [controller]);

  // Target UX (PR D): exactly 5 depth presets — 0 (root only), 1, 2, 3, "all"
  // — applied through ONE handler, never branching on the Vietnamese button
  // label. Depth 0 is special: Mind Elixir 5.13's root renderer ignores
  // `root.expanded` entirely (.playbook "Root collapse is a renderer
  // contract", 2026-10-04) — `expandNodeAll(root, false)` would leave every
  // first-level branch visible. `setRootOnly` is the only proven-safe way to
  // actually hide them (see mindElixirRootOnly.js). Depths 1-3/"all" reuse
  // the existing cutoff strategy: expand everything via the public
  // `expandNodeAll` API, then collapse each cutoff node the same way —
  // mutating `nodeData` directly and calling layout()/linkDiv() ourselves can
  // leave stale descendant wrappers in this Mind Elixir build (same comment,
  // now generalized across all 4 non-root levels).
  const applyDepthLevel = useCallback((level) => {
    const mind = mindRef.current;
    if (!mind?.nodeData) return;
    const rootBefore = findTopicSafely(mind, mind.nodeData.id)?.getBoundingClientRect?.();
    const rootCenterBefore = rootBefore
      ? { x: rootBefore.left + rootBefore.width / 2, y: rootBefore.top + rootBefore.height / 2 }
      : null;
    if (level === 0) {
      setRootOnly(mind, true);
    } else {
      setRootOnly(mind, false);
      const rootTopic = mind.findEle?.(mind.nodeData.id);
      if (!rootTopic) return;
      mind.expandNodeAll?.(rootTopic, true);
      if (level !== "all") {
        const cutoffIds = [];
        const collect = (node, currentDepth) => {
          if (!node?.children?.length) return;
          if (currentDepth >= level) {
            cutoffIds.push(node.id);
            return;
          }
          node.children.forEach((child) => collect(child, currentDepth + 1));
        };
        collect(mind.nodeData, 0);
        cutoffIds.forEach((id) => {
          const topic = mind.findEle?.(id);
          if (topic) mind.expandNodeAll?.(topic, false);
        });
      }
    }
    // A preset can perform several refreshes. Mind Elixir preserves the
    // expanded node's top-left corner after each one, but a refreshed root
    // can have slightly different fractional font/padding metrics. Re-anchor
    // the root's centre once, after the complete preset, so those sub-pixel
    // differences do not accumulate into visible viewport drift.
    const rootAfter = findTopicSafely(mind, mind.nodeData.id)?.getBoundingClientRect?.();
    if (rootCenterBefore && rootAfter) {
      const dx = rootCenterBefore.x - (rootAfter.left + rootAfter.width / 2);
      const dy = rootCenterBefore.y - (rootAfter.top + rootAfter.height / 2);
      // Only a real offset is corrected. A floating-point residue (0.0001px with the bundled
      // fonts, PR #214) rewrote the canvas transform although nothing visibly moved.
      if (Math.abs(dx) >= 0.01 || Math.abs(dy) >= 0.01) mind.move?.(dx, dy);
    }
    // setRootOnly/expandNodeAll each call mind.refresh() internally, which
    // rewrites every topic's DOM wholesale and wipes any inline style
    // Appearance V2 wrote earlier (confirmed: borderRadius goes from
    // "10px" to "" after any depth change) — the exact class of problem
    // the dark/light MutationObserver above already handles for a theme
    // toggle. Reapply the SAME resolved appearance this instance already
    // has, the same way that observer does, so a depth change never
    // silently reverts a saved appearance to the native look.
    const applied = appearanceAppliedRef.current;
    if (applied.mind === mind && applied.resolved) {
      applied.restore?.();
      const restore = applyLiveCanvasAppearance({ mind, resolved: applied.resolved });
      appearanceAppliedRef.current = { ...applied, restore };
    }
    // Read the freshest selection from `controller` (closed over fresh via
    // the dep array below, never stale) and check the REAL post-apply DOM —
    // covers depth 0 too, since root-only truly removes child DOM nodes.
    const curSelectedId = controller?.selected?.id;
    if (curSelectedId && !findTopicSafely(mind, curSelectedId)) {
      // H3A — a depth preset HIDING the node is not the same as it being
      // deleted; the node still exists in the data and export is
      // deliberately collapse/view-independent by design (see
      // mindmapImageExport.js's own header comment), so Export Studio must
      // not forget the pick just because a preset made it invisible.
      controller?.clearSelectedNode?.({ preserveExportIntent: true });
    }
    // Record the explicit choice itself, not a re-derivation from the tree
    // it just produced — see explicitDepthPresetRef's own comment for why.
    explicitDepthPresetRef.current = level;
    setExpandTick((v) => v + 1);
  }, [controller]);

  // Fullscreen (IA pass round 5) — native Fullscreen API on the canvas
  // wrapper only, no mind-elixir instance state touched. `fullscreenchange`
  // also fires for Esc/browser-chrome exits, so isFullscreen tracks the
  // real DOM state rather than just this button's own clicks.
  const toggleFullscreen = useCallback(() => {
    if (document.fullscreenElement) document.exitFullscreen?.();
    else canvasWrapRef.current?.requestFullscreen?.();
  }, []);
  useEffect(() => {
    const onChange = () => setIsFullscreen(document.fullscreenElement === canvasWrapRef.current);
    document.addEventListener("fullscreenchange", onChange);
    return () => document.removeEventListener("fullscreenchange", onChange);
  }, []);

  // Workspace architecture — there's no more "close" (a workspace tab has
  // nothing to dismiss to); only zoom/view shortcuts remain here. Regenerate's
  // own dirty-confirm (SidebarRight's `confirmRegenerateIfDirty`) still guards
  // the one real data-loss risk, unchanged.
  useEffect(() => {
    const onKey = (e) => {
      // Đang gõ tên node thì editor của mind-elixir đã stopPropagation() mọi keydown
      // (verified dist) nên listener window này vốn không nhận được — guard vẫn giữ để
      // chặn các ô nhập khác và không phụ thuộc chi tiết nội bộ thư viện.
      const ae = document.activeElement;
      const isEditing = Boolean(
        ae && (ae.isContentEditable || ae.closest?.("me-tpc") || /^(INPUT|TEXTAREA|SELECT)$/.test(ae.tagName))
      );
      const action = viewportKeyAction(e, { isEditing });
      if (!action) return;   // gồm cả Ctrl/Cmd +/-/0 — nhường keymap sẵn có của mind-elixir
      e.preventDefault();
      if (action === "in") zoomBy(ZOOM_STEP);
      else if (action === "out") zoomBy(-ZOOM_STEP);
      else if (action === "reset") resetView();
      else if (action === "fit") fitView();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [zoomBy, resetView, fitView]);

  return (
    <div className="h-full w-full flex flex-col overflow-hidden" style={{ background: "var(--bg-base)" }}>
      {/* Toolbar — Sprint Omega: was a bordered row holding both page-identity
          (title) AND every canvas control (zoom/fit/reset/center/relations/
          export) in one flat line — the single busiest chrome strip in the
          map. Canvas controls moved to a floating cluster anchored inside
          the canvas itself (below); this row now holds only what's genuinely
          page-identity: kicker, title, dirty flag, Lưu. Quieter by
          subtraction, not by re-styling what stays. */}
      <div className="hidden flex flex-wrap items-center gap-2 px-3 py-2 border-b flex-shrink-0"
        style={{ borderColor: "var(--border-color)", background: "var(--bg-sidebar)" }}>
        <div className="min-w-0">
          <div className="font-mono text-metadata uppercase" style={{ color: "var(--text-secondary)" }}>
            Sơ đồ tư duy
          </div>
          <div className="font-display text-body font-semibold truncate text-text-primary">
            {data?.title || "Sơ đồ tư duy"}
          </div>
        </div>
        {dirty && <span className="text-caption px-1.5 rounded" style={{ color: "var(--warn)" }}>● chưa lưu</span>}
        {/* V4.1 W3-2 (D16): this row is display:none; its "Lưu" copy was removed.
            Save lives in the toolbar overflow "Lưu sơ đồ". */}
      </div>
      {/* Error banner — Lưu/Xuất PNG hỏng. role="alert" để screen reader đọc ngay, không
          phải chờ user mò tới. Đứng trên banner generating/degraded vì đây là thứ user
          vừa bấm và đang chờ kết quả. */}
      {errorMsg && (
        <div role="alert" className="px-3 py-1.5 text-small flex items-center gap-2 border-b flex-shrink-0"
          style={{ color: "var(--err)", borderColor: "var(--border-color)", background: "var(--bg-elevated)" }}>
          <Icon name="TriangleAlert" size={14} />
          <span className="min-w-0 flex-1">{errorMsg}</span>
          <button onClick={() => setErrorMsg(null)} aria-label="Đóng thông báo lỗi"
            className="p-0.5 rounded hover:bg-[var(--bg-hover)]">
            <Icon name="X" size={13} />
          </button>
        </div>
      )}
      <div className="artifact-toolbar mm-context-row"
        data-inspector-open={controller.selected?.id ? "true" : undefined}>
        <div className="mm-map-selector">
          <button type="button" className="mm-map-selector__trigger" aria-haspopup="listbox"
            aria-expanded={mapSelectorOpen} aria-label="Mở thư viện sơ đồ"
            onClick={() => setMapSelectorOpen((v) => !v)}>
            <Icon name="Network" size={16} />
            <span className="mm-map-selector__label">
              <strong>{data?.title || "Sơ đồ tư duy"}</strong>
              <small>{Array.isArray(data?.mindMaps) ? `${data.mindMaps.length} sơ đồ` : "Sơ đồ hiện tại"}</small>
            </span>
            <Icon name="ChevronDown" size={15} />
          </button>
          {mapSelectorOpen && (
            <div className="mm-map-selector__menu" role="listbox" aria-label="Chọn sơ đồ">
              {(data.mindMaps || []).map((map) => (
                <button type="button" role="option" aria-selected={map.id === data.id} key={map.id}
                  className={`mm-map-selector__item ${map.id === data.id ? "is-active" : ""}`}
                  onClick={() => { setMapSelectorOpen(false); data.onSelectMap?.(map); }}>
                  <span>{map.title || "Sơ đồ tư duy"}</span>
                  <small>{map.id === data.id ? "Đang mở" : `${map.sources?.length || 0} tài liệu`}</small>
                </button>
              ))}
              <button type="button" className="mm-map-selector__new" aria-busy={data.createPending || undefined}
                onClick={() => { const parked = data.onCreateNew?.(); if (!parked) setMapSelectorOpen(false); }}
                disabled={data.creating || data.createPending}>
                {data.createPending
                  ? <><Spinner size={14} /> Đang kiểm tra tính năng…</>
                  : <><Icon name="Plus" size={14} /> Tạo sơ đồ mới</>}
              </button>
            </div>
          )}
        </div>
        <span className={`mm-quality-status ${upgradeRequired || degraded ? "is-warning" : ""}`}>
          <Icon name={upgradeRequired || degraded ? "TriangleAlert" : "BadgeCheck"} size={14} />
          {upgradeRequired ? "Sơ đồ cũ · Nâng cấp" : degraded ? "Thiếu liên kết" : "Đã kiểm tra"}
        </span>
        <button type="button" className="mm-context-link" onClick={onRegenerate} disabled={regenerating || generating}>Tạo lại</button>
        <span className={`mm-saved-status ${dirty ? "is-dirty" : ""}`}>
          <Icon name={dirty ? "Pencil" : "Check"} size={14} /> {dirty ? "Chưa lưu" : "Đã lưu"}
        </span>
        {/* Section 3 — a real header-level entry point (not buried in the
            overflow menu, and not the floating zoom toolbar, which stays
            purely pan/zoom). Text hides at narrow widths via the same
            .mm-context-row responsive rule mm-quality-status/mm-saved-status
            already use — aria-label/title stay regardless. */}
        <OperationUsage usage={data?.__usage || data?.usage} className="mm-operation-usage" />
        <button type="button" className="mm-appearance-trigger" onClick={() => setAppearanceOpen(true)}
          aria-label="Giao diện" title="Giao diện">
          <Icon name="Sliders" size={14} /> <span>Giao diện</span>
        </button>
        <button type="button" className="mm-export-trigger" onClick={() => setExportOpen(true)}
          aria-label="Xuất sơ đồ" title="Xuất sơ đồ">
          <Icon name="Download" size={14} /> <span>Xuất</span>
        </button>
        <div className="mm-toolbar-menu-wrap">
          <button type="button" className="mm-overflow-trigger" aria-expanded={contextOverflowOpen} aria-haspopup="menu"
            onClick={() => setContextOverflowOpen((v) => !v)} aria-label="Thêm tùy chọn" title="Thêm tùy chọn"><Icon name="MoreVertical" size={18} /></button>
          {contextOverflowOpen && (
            <div className="mm-toolbar-menu" role="menu">
              <div className="mm-toolbar-menu__group" role="group" aria-label="Hiển thị">
                <div className="mm-toolbar-menu__heading">Hiển thị</div>
                <button role="menuitem" title="Đặt lại khung nhìn: về 100% và căn giữa" onClick={() => { setContextOverflowOpen(false); resetView(); }}><Icon name="RotateCcw" size={14} /> Đặt lại khung nhìn</button>
                <button role="menuitem" title="Căn giữa: đưa nút gốc vào giữa khung, giữ mức thu phóng" onClick={() => { setContextOverflowOpen(false); mindRef.current?.toCenter(); }}><Icon name="Maximize" size={14} /> Căn giữa</button>
                <button role="menuitem" onClick={() => { setContextOverflowOpen(false); setShowRelations((v) => !v); }} aria-pressed={showRelations}><Icon name="Spline" size={14} /> {showRelations ? "Ẩn quan hệ" : "Hiện quan hệ"}</button>
              </div>
              <div className="mm-toolbar-menu__group" role="group" aria-label="Cấu trúc">
                <div className="mm-toolbar-menu__heading">Cấu trúc</div>
                <button role="menuitem" aria-pressed={activeDepthPreset === 0} onClick={() => { setContextOverflowOpen(false); applyDepthLevel(0); }}><Icon name="ChevronsDownUp" size={14} /> Chỉ chủ đề trung tâm</button>
                <button role="menuitem" aria-pressed={activeDepthPreset === 1} onClick={() => { setContextOverflowOpen(false); applyDepthLevel(1); }}><Icon name="Rows3" size={14} /> Hiện 1 tầng nhánh</button>
                <button role="menuitem" aria-pressed={activeDepthPreset === 2} onClick={() => { setContextOverflowOpen(false); applyDepthLevel(2); }}><Icon name="Rows3" size={14} /> Hiện 2 tầng nhánh</button>
                <button role="menuitem" aria-pressed={activeDepthPreset === 3} onClick={() => { setContextOverflowOpen(false); applyDepthLevel(3); }}><Icon name="Rows3" size={14} /> Hiện 3 tầng nhánh</button>
                <button role="menuitem" aria-pressed={activeDepthPreset === "all"} onClick={() => { setContextOverflowOpen(false); applyDepthLevel("all"); }}><Icon name="ChevronsUpDown" size={14} /> Mở toàn bộ</button>
              </div>
              <div className="mm-toolbar-menu__group" role="group" aria-label="Tác vụ khác">
                <div className="mm-toolbar-menu__heading">Tác vụ khác</div>
                {data?.id && data.id !== "preview" && !data.generating && (
                  <button role="menuitem" onClick={() => { setContextOverflowOpen(false); handleSave(); }} disabled={!dirty || saving}><Icon name="Save" size={14} /> Lưu sơ đồ</button>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
      {/* Generating banner — nút Huỷ ngay trong toolbar. `jobLabel` (real
          pipeline stage, e.g. "Dựng khung xương…") is preferred over the
          generic fallback -- covers both "Tạo lại" and a fresh guided
          generation (see modalMapData's `generating` in SidebarRight.jsx). */}
      {generating && (
        <div className="px-3 py-1.5 text-small flex items-center gap-2 border-b"
          style={{ color: "var(--text-secondary)", borderColor: "var(--border-color)", background: "var(--bg-elevated)" }}>
          <Spinner size={12} />
          <span>
            {data?.jobLabel || "Đang tạo sơ đồ…"}{typeof data?.progress === "number" ? ` (${data.progress}%)` : ""}
            {/* Honest mitigation: when the regenerate finishes, SidebarRight swaps
                the record → this viewer re-inits and dirty edits are discarded.
                Full prevention needs dirty-state plumbing to the parent (tracked
                as a known issue) — for now, at least say so. */}
            {dirty ? " — thay đổi chưa lưu sẽ bị thay thế khi bản mới sẵn sàng." : ""}
          </span>
          {typeof data?.onCancel === "function" && (
            <button onClick={data.onCancel} className="underline" style={{ color: "var(--accent)" }}>
              Huỷ
            </button>
          )}
        </div>
      )}
      {/* Failed banner — P2 fix: a failed generation used to have no
          persistent visible surface at all (only a toast that disappears).
          Never shown while a new attempt is already running. */}
      {!generating && data?.jobError && (
        <div className="px-3 py-1.5 text-small flex items-center gap-2 border-b"
          style={{ color: "var(--warn)", borderColor: "var(--border-color)", background: "var(--bg-elevated)" }}>
          <Icon name="TriangleAlert" size={13} />
          <span className="flex-1">{data.jobError}</span>
          {typeof data.onRetryJob === "function" && (
            <button onClick={data.onRetryJob} className="underline" style={{ color: "var(--accent)" }}>
              Thử lại
            </button>
          )}
        </div>
      )}
      {/* Degraded banner giữ từ v2 — ẩn nút Tạo lại khi đang generate (tránh double-trigger) */}
      {degraded && (
        <div className="hidden px-3 py-1.5 text-small flex items-center gap-2 border-b"
          style={{ color: "var(--warn)", borderColor: "var(--border-color)", background: "var(--bg-elevated)" }}>
          <span>Sơ đồ tư duy chưa đầy đủ{missing.length ? ` (thiếu: ${missing.join(", ")})` : ""}.</span>
          {!generating && (
            <button onClick={onRegenerate} disabled={regenerating} className="underline">
              {regenerating ? "Đang tạo lại…" : "Tạo lại"}
            </button>
          )}
        </div>
      )}
      {/* Canvas + legend — legend là sibling (cleanup xoá innerHTML của container
          nên không được đặt con React bên trong div ref) */}
      <div ref={canvasWrapRef} className={`relative flex-1 min-h-0 overflow-hidden mm-canvas-wrap${selectionModeActive ? " mm-selection-active" : ""}`} data-mindmap-render-state={renderState}>
        {renderState !== "ready" && (
          <div className={`mm-render-overlay ${renderState === "error" ? "is-error" : ""}`} data-testid="mindmap-render-overlay" role={renderState === "error" ? "alert" : "status"} aria-live="polite">
            <div className="mm-render-overlay__card">
              {renderState === "error" ? (
                <>
                  <Icon name="TriangleAlert" size={18} />
                  <span>{renderError || "Không thể dựng sơ đồ."}</span>
                  <button type="button" data-action="retry-mindmap-render" onClick={retryRender}>Thử lại</button>
                  <button type="button" data-action="open-concept-list" onClick={() => setConceptListOpen(true)}>Xem danh sách khái niệm</button>
                </>
              ) : (
                <><Spinner size={14} /><span>Đang dựng sơ đồ…</span></>
              )}
            </div>
          </div>
        )}
        {/* Ref target owns h/w-full (normal flow) — mind-elixir sets el.style.position
            = "relative" inline (verified dist), which defeats `absolute inset-0` (inline
            beats class) and collapses the container to content height, breaking scaleFit
            and leaving dead pan area. w/h-full fills the sized wrapper instead. */}
        <div ref={containerRef} className={`h-full w-full min-h-0 me-container${showRelations ? "" : " me-hide-arrows"}`} />
        <div className="mm-legend" aria-hidden="true">
          <span><span className="swatch" style={{ background: "var(--text-primary)" }} />chủ đề</span>
          <span><span className="swatch" style={{ background: "var(--bg-card)", border: "1px solid var(--border-strong)" }} />mục</span>
          <span><span className="font-mono" style={{ color: "var(--accent)" }}>※</span> có trích đoạn</span>
          <span><span className="dash" />quan hệ</span>
          <span className="mm-legend-hint">kéo node → chuyển nhánh · kéo nền → di chuyển</span>
        </div>
        {/* Sprint Omega — floating canvas controls, opposite corner from the
            legend (bottom-right vs. bottom-left) so neither ever overlaps the
            other. Same buttons, same handlers, same aria-labels, same window
            keydown shortcuts (unchanged above) as when this lived in the top
            toolbar row — only the position and container chrome changed.
            `mm-floating-toolbar` sets its own `pointer-events: auto` so its
            buttons stay clickable while the transparent canvas area under and
            around it keeps receiving pan/drag/click exactly as before; the
            cluster's own small footprint (bottom-right corner only) means it
            can never sit over a node near the map's center or along its main
            branches. Keyboard users are unaffected — Tab order and
            `:focus-visible` are unchanged, only DOM position moved. */}
        <div className="mm-floating-toolbar" role="toolbar" aria-label="Điều khiển sơ đồ">
          <button onClick={() => zoomBy(-ZOOM_STEP)} aria-label="Thu nhỏ" title="Thu nhỏ (−)"
            className="icon-btn w-8 h-8">
            <Icon name="ZoomOut" size={15} />
          </button>
          <button onClick={resetZoom} aria-label="Đặt lại thu phóng" title="Đặt lại thu phóng (100%)"
            className="icon-btn h-8 px-2 font-mono text-caption tabular-nums min-w-[42px]">
            {formatZoom(zoom)}
          </button>
          <button onClick={() => zoomBy(+ZOOM_STEP)} aria-label="Phóng to" title="Phóng to (+)"
            className="icon-btn w-8 h-8">
            <Icon name="ZoomIn" size={15} />
          </button>
          <div className="mm-floating-toolbar__sep" aria-hidden="true" />
          <button onClick={fitView} aria-label="Vừa khung" title="Vừa khung: thu/phóng để thấy toàn bộ sơ đồ (F)" className="icon-btn w-8 h-8">
            <Icon name="Scan" size={14} />
          </button>
          <button type="button" ref={conceptToggleRef} onClick={() => setConceptListOpen((v) => !v)} aria-pressed={conceptListOpen}
            aria-controls="mm-concept-panel" aria-label="Danh sách khái niệm" title="Danh sách khái niệm: đọc sơ đồ theo thứ tự, dùng được bằng bàn phím" className="icon-btn w-8 h-8">
            <Icon name="AlignJustify" size={14} />
          </button>
          {/* Round 8 REDESIGN — one contextual branch toggle, shown only
              when a node WITH CHILDREN is selected (never for a leaf, never
              with nothing selected — global expand/collapse now lives
              permanently in the overflow menu, see applyDepthLevel).
              The separator moves inside this block too, so nothing selected
              means no dangling divider with an empty slot after it.
              Round 11 (mockup parity) positioning note (still true): sits
              right after zoom+fit, matching the reference image's sequence. */}
          {selectedHasChildren && (
            <>
              <div className="mm-floating-toolbar__sep" aria-hidden="true" />
              <button onClick={toggleSelectedBranch}
                aria-label={selectedExpanded ? "Thu nhánh" : "Mở nhánh"}
                title={selectedExpanded ? "Thu nhánh" : "Mở nhánh"}
                aria-expanded={selectedExpanded}
                className="icon-btn w-8 h-8">
                <Icon name={selectedExpanded ? "ChevronsDownUp" : "ChevronsUpDown"} size={15} />
              </button>
              <div className="mm-floating-toolbar__sep" aria-hidden="true" />
            </>
          )}
        </div>

        {/* Round 10 (mockup parity) — fullscreen moved OUT of the main
            toolbar into its own standalone bottom-right corner control,
            matching the reference image's separate fullscreen button
            (distinct from the toolbar's fit icon). Same native Fullscreen
            API pattern mind-elixir's own built-in toolbar uses internally
            (verified in node_modules/mind-elixir/dist/MindElixir.js:
            `e.el.requestFullscreen()`/`document.exitFullscreen()`) —
            mind-elixir's own toolbar is off (`toolBar: false`) so it
            doesn't double up with this one. Toggles on the map's own
            wrapper (`.mm-canvas-wrap`), not the container ref mind-elixir
            owns (untouched), so this is presentation-only, no library
            state. */}
        <button onClick={toggleFullscreen} aria-pressed={isFullscreen}
          aria-label={isFullscreen ? "Thoát toàn màn hình" : "Toàn màn hình"}
          title={isFullscreen ? "Thoát toàn màn hình" : "Toàn màn hình"}
          className="mm-fullscreen-corner icon-btn w-8 h-8"
          style={{ background: "color-mix(in srgb, var(--bg-card) 92%, transparent)", border: "1px solid var(--border-color)", boxShadow: "var(--shadow-card)" }}>
          <Icon name="Expand" size={14} />
        </button>

        {/* Export Selection Mode — overlaid on the canvas itself (not the
            floating zoom toolbar, which stays pan/zoom-only), matching
            exact-node contract: "N node đã tick · Xóa chọn · Tiếp tục
            · Bỏ chọn và quay lại". Node-detail-drawer suppression and the checkbox
            affordance live in mindmapBranchSelectionMode.js, driven by
            `selectionActiveRef` — this bar is just its visible chrome. */}
        {selectionModeActive && (
          <div className="mm-selection-bar" role="group" aria-label="Chọn node để xuất">
            {selectedBranchIds.size === 0 ? (
              <><span className="mm-selection-bar__hint">Chọn các node muốn xuất</span><span className="mm-selection-bar__hint">Tick node cha không tự chọn node con.</span></>
            ) : (
              <>
                <span className="mm-selection-bar__badge" role="status" aria-live="polite" aria-atomic="true">{selectedBranchIds.size} node đã tick</span>
                <button type="button" onClick={() => setSelectedBranchIds(new Set())}>Xóa chọn</button>
              </>
            )}
            <button type="button" className="mm-selection-bar__primary" disabled={!selectedBranchIds.size}
              onClick={() => { setSelectionModeActive(false); setExportOpen(true); }}>Tiếp tục</button>
            <button type="button" onClick={() => { setSelectionModeActive(false); setSelectedBranchIds(new Set()); setExportOpen(true); }}>Bỏ chọn và quay lại</button>
          </div>
        )}
        {conceptListOpen && (
          <aside id="mm-concept-panel" ref={conceptPanelRef} className="mm-concept-panel" aria-labelledby="mm-concept-panel-title"
            onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); setConceptListOpen(false); } }}>
            <div className="mm-concept-panel__head">
              <h2 id="mm-concept-panel-title">Danh sách khái niệm</h2>
              <button type="button" className="icon-btn w-8 h-8" aria-label="Đóng danh sách khái niệm" onClick={() => setConceptListOpen(false)}>
                <Icon name="X" size={14} />
              </button>
            </div>
            <p className="mm-concept-panel__hint">Chọn một khái niệm để chọn nút đó trên sơ đồ.</p>
            <ConceptList nodes={liveConceptNodes(mindRef.current, data)} selectedId={controller?.selected?.id ?? null} onSelect={(id) => controller?.jumpTo?.(id)} />
          </aside>
        )}
      </div>

      <ExportStudioDialog
        open={exportOpen && !selectionModeActive}
        onClose={() => setExportOpen(false)}
        mind={mindRef.current}
        record={data}
        mapId={data?.id}
        canvasReadyId={canvasReadyId}
        title={data?.title}
        selectedNodeId={exportSelectedNodeId}
        selectedBranchIds={selectedBranchIds}
        autoParentContext={autoParentContext}
        onAutoParentContextChange={setAutoParentContext}
        suppressedAutoContextIds={suppressedAutoContextIds}
        onSuppressedAutoContextIdsChange={setSuppressedAutoContextIds}
        onRequestBranchSelection={() => { setExportOpen(false); setSelectionModeActive(true); }}
        savedAppearance={appearance}
        onAppearanceSaved={setAppearance}
      />

      {/* PR C2 — `key={data?.id}` so switching maps always remounts the
          editor fresh: a draft/history from map A can never leak into map
          B's own editor session (A -> B -> A each starts clean from that
          map's own saved appearance, read fresh via the `savedAppearance`
          prop below). */}
      <AppearanceEditorDrawer
        key={data?.id}
        open={appearanceOpen}
        onClose={() => setAppearanceOpen(false)}
        mind={mindRef.current}
        mapId={data?.id}
        savedAppearance={appearance}
        onSaved={setAppearance}
      />
    </div>
  );
}
