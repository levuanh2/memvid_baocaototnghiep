// Export Studio fixture harness app (Round 2, section 2) — DEV-ONLY, never
// imported by the shipped app. Renders MindElixirView directly against a
// deterministic local fixture, with NO backend/API call and NO auth:
// `data`/`controller` are built entirely in this file, matching exactly
// what MindElixirView.jsx itself reads from them
// (registerMindInstance/onNodeSelected/selected/sidecarRef — grepped
// directly from the component, not guessed) and nothing else.
//
// This exists because the prior round's attempt to fixture-QA against the
// real production API hit a CORS/connectivity wall from a local dev
// origin — a deterministic, backend-free harness sidesteps that
// entirely, per this round's explicit requirement.
//
// Split out of fixtureHarness.jsx (which just mounts this) to mirror
// main.jsx/App.jsx's own split — a root entry file with no component
// definitions of its own keeps Vite's react-refresh plugin happy.
import { useCallback, useMemo, useRef, useState } from "react";
import MindElixirView from "../components/mindmap/MindElixirView";
import { revealMindNode } from "../utils/revealMindNode";
import { FIXTURE_MAP_A, FIXTURE_MAP_B, FIXTURE_SCOPE_A, FIXTURE_SCOPE_B, FIXTURE_COLLAPSED_NODE_IDS, FIXTURE_EXPORT_V3, FIXTURE_EXPORT_V3_COLLAPSED, FIXTURE_DEPTH, FIXTURE_SHALLOW3, FIXTURE_POST_PR77, FIXTURE_EXACT_V3 } from "./mindmapFixtures";

const MAPS = [FIXTURE_MAP_A, FIXTURE_MAP_B, FIXTURE_SCOPE_A, FIXTURE_SCOPE_B, FIXTURE_EXPORT_V3, FIXTURE_DEPTH, FIXTURE_SHALLOW3, FIXTURE_POST_PR77, FIXTURE_EXACT_V3];
const COLLAPSED_BY_MAP = { ...FIXTURE_COLLAPSED_NODE_IDS, ...FIXTURE_EXPORT_V3_COLLAPSED };
const SEARCH = new URLSearchParams(typeof window !== "undefined" ? window.location.search : "");
const TOOLBAR_OVERLAY_PROOF = SEARCH.get("toolbarOverlay") === "1";
const INITIAL_MAP_ID = SEARCH.get("map") === "export-v3" ? FIXTURE_EXPORT_V3.id
  : SEARCH.get("map") === "post-pr77" ? FIXTURE_POST_PR77.id
  : SEARCH.get("map") === "exact-v3" ? FIXTURE_EXACT_V3.id
  : SEARCH.get("map") === "depth" ? FIXTURE_DEPTH.id
  : SEARCH.get("map") === "shallow3" ? FIXTURE_SHALLOW3.id
  : SEARCH.get("map") === "scope-a" ? FIXTURE_SCOPE_A.id
  : FIXTURE_MAP_A.id;
// cold-load appearance race fix (PR follow-up to #63) — `?initialAppearance=study`
// bakes a saved appearance onto FIXTURE_MAP_A's record from the FIRST render,
// the same way a real cold page load would (server record already has it,
// never built up client-side), so Playwright can assert what's actually on
// screen the instant the page paints rather than only after round-tripping
// through the toolbar editor + a mocked PATCH.
const INITIAL_APPEARANCE_PRESET = SEARCH.get("initialAppearance");
const INITIAL_APPEARANCE = INITIAL_APPEARANCE_PRESET
  ? { version: 2, preset: INITIAL_APPEARANCE_PRESET, overrides: { canvas: {}, connector: {}, node: { root: {}, branch: {}, leaf: {} } } }
  : undefined;

function useFixtureController() {
  const mindRef = useRef(null);
  const sidecarRef = useRef(new Map());
  const [selected, setSelected] = useState(null);

  const registerMindInstance = useCallback((mind, sidecar) => {
    mindRef.current = mind;
    sidecarRef.current = sidecar;
    // DEV fixture inspection hook: artifact-level Playwright gates need to
    // drive Mind Elixir's real scale API (and assert scaleVal), which cannot
    // be inferred reliably from a CSS transform or a rounded toolbar label.
    // This module is never imported by the production entry point.
    window.__STUDYMAP_FIXTURE__ = { mind, sidecar };
    // Collapse the fixture's designated branches once, right after this
    // specific mind-elixir instance/sidecar pair is (re)registered (covers
    // both first mount and a later map switch/refresh) -- matches the
    // "collapsed and expanded branches" fixture requirement without
    // needing the record format to carry an `expanded` field (it can't --
    // confirmed in mindElixirAdapter.js, which never sets one). Root node
    // id is always `${mapId}-root` (see mindmapFixtures.js's buildMap).
    const rootId = mind?.nodeData?.id || "";
    const mapId = rootId.endsWith("-root") ? rootId.slice(0, -"-root".length) : rootId;
    // Collapse deepest ids first: fixture ids are hierarchical prefix
    // chains (e.g. "...m2-s0" is a child of "...m2"), so sorting by id
    // length descending collapses children before their ancestors.
    // Collapsing a parent first removes its children from the DOM,
    // making a later findEle() for a child throw ("maybe it's collapsed")
    // instead of finding a real element.
    const ids = [...(COLLAPSED_BY_MAP[mapId] || [])].sort((a, b) => b.length - a.length);
    ids.forEach((id) => {
      const topic = mind.findEle?.(id);
      if (topic) mind.expandNode(topic, false);
    });
  }, []);

  const onNodeSelected = useCallback((nodes) => {
    const n = nodes?.[0];
    if (!n) return;
    const side = sidecarRef.current.get(n.id);
    setSelected({ id: n.id, title: n.topic, note: side?.note || "", chunkRefs: side?.chunkRefs || [] });
  }, []);

  const clearSelectedNode = useCallback(() => setSelected(null), []);

  // V93-F3: the concept list selects through the same reveal-then-select as the app controller.
  const jumpTo = useCallback((id) => { revealMindNode(mindRef.current, id); }, []);
  return { registerMindInstance, onNodeSelected, clearSelectedNode, selected, sidecarRef, jumpTo };
}

export default function FixtureHarnessApp() {
  const controller = useFixtureController();
  const [activeMapId, setActiveMapId] = useState(INITIAL_MAP_ID);
  const [saveLog, setSaveLog] = useState([]);

  const activeRecord = useMemo(() => MAPS.find((m) => m.id === activeMapId), [activeMapId]);

  const data = useMemo(() => ({
    ...activeRecord,
    // Only the map the harness actually starts on gets the URL-driven
    // appearance baked in — switching to a different map must show that
    // map's own (default, no-op) appearance, exactly like a real backend
    // record would.
    appearance: activeMapId === INITIAL_MAP_ID ? INITIAL_APPEARANCE : activeRecord?.appearance,
    mindMaps: MAPS.map((m) => ({ id: m.id, title: m.title, sources: [] })),
    onSelectMap: (m) => setActiveMapId(m.id),
    onCreateNew: () => {},
    // No backend PUT -- record the attempt locally so a test can assert
    // "Save" was clicked without this harness making any network call.
    onSaved: () => setSaveLog((l) => [...l, { at: Date.now(), mapId: activeMapId }]),
    onDirtyChange: () => {},
  }), [activeRecord, activeMapId]);

  return (
    <div style={{ height: "100vh", width: "100vw", paddingTop: TOOLBAR_OVERLAY_PROOF ? 56 : 0 }} data-testid="fixture-harness-root"
      data-selected-node={controller.selected?.id || ""} data-save-log={JSON.stringify(saveLog)}>
      <div className={TOOLBAR_OVERLAY_PROOF ? "h-full md:ml-[252px] md:w-[calc(100%-252px)]" : "h-full w-full"}>
        <MindElixirView data={data} onRegenerate={() => {}} regenerating={false} controller={controller} />
      </div>
      {TOOLBAR_OVERLAY_PROOF && controller.selected?.id && (
        <>
          <div className="fixed inset-0 bg-black/40 z-30 backdrop-blur-sm hidden max-[767px]:block" data-testid="toolbar-occlusion-proof-backdrop" />
          <aside className="mindmap-tools-overlay fixed top-[56px] right-3 bottom-3 z-40 w-[340px] bg-surface-sidebar border border-border rounded-[12px] shadow-card-hover overflow-hidden max-[767px]:hidden">
            <div className="study-surface-header h-full" data-testid="toolbar-occlusion-proof-overlay">
              Knowledge Inspector fixture
            </div>
          </aside>
          <aside className="context-inspector-shell fixed inset-x-0 bottom-0 max-h-[82vh] z-40 bg-surface-sidebar border-t border-border rounded-t-2xl shadow-card-hover hidden max-[767px]:block">
            <div className="study-surface-header h-full" data-testid="toolbar-occlusion-proof-sheet">
              Knowledge Inspector fixture
            </div>
          </aside>
        </>
      )}
    </div>
  );
}
