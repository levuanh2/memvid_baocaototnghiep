import { useState, useCallback, useEffect, useRef, useMemo, useLayoutEffect } from "react";
import { Link, useNavigate } from "react-router-dom";
import SidebarLeft from "./SidebarLeft";
import ContextInspector from "./ContextInspector";
import WorkspaceContainer from "./WorkspaceContainer";
import { useMindMapController } from "../../hooks/useMindMapController";
import PanelSpine from "./PanelSpine";
import PanelDivider from "./PanelDivider";
import { usePanelLayout } from "../../hooks/usePanelLayout";
import { PANELS } from "../../hooks/panelLayout";
import { useTheme } from "../../hooks/useTheme";
import { useAuth } from "../../auth/useAuth";
import { flushPendingNotes } from "../../utils/notesPreview";
import { toast } from "../ui/Toaster";
import { Icon } from "../ui/Icon";
import Toaster from "../ui/Toaster";
import AccountMenu from "./AccountMenu";
import { useStudyContext } from "../../study/useStudyContext";
import { useTutorMemory } from "../../study/useTutorMemory";
import { globalShortcutAction, mindmapRelationAction, hasVisibleBlockingOverlay } from "../../utils/keyboardShortcuts";
import { OPEN_SHORTCUTS_EVENT } from "../../utils/shortcutsBus";
import ShortcutsOverlay from "../shortcuts/ShortcutsOverlay";
import StudyToolsMenu from "./StudyToolsMenu";
import { fetchMindmapNodeContext } from "../../utils/mindmapNodeContext";
import UsageChip from "./UsageChip";
import { AppNavBar } from "../study/AppNav";
import BrandMark from "../ui/BrandMark";
import { apiFetch, _appError } from "../../utils/api";
import { mergeSources, formatFileName } from "../../utils/sourceReconciliation";
import { nguonConDangXuLy } from "../../utils/nguonDangXuLy";
import { useAppHeight } from "../../hooks/useAppHeight";
import AppFrame from "../study/AppFrame";
import AppTopbar from "../study/AppTopbar";

// Round 11 (mockup parity, explicit user decision) — the Chat/Mind Map/
// Summary mode switch, moved here from the now-deleted LessonHeader.jsx
// (was its own `TABS` constant there). Same three entries, same order,
// same icons — this is a render-location move, not a redesign.
// V9.3 laptop header (owner option 2; tabs from 1600px by owner decision 2026-11-25). Below
// 1600px the mode tabs are the "Chế độ học" select, and the width it saves carries every text
// label on 1366-1599px laptops; from 1600px five labelled tabs need that room back until 1800px.
// Bands come from measured widths with a wide (Linux-like) font, see
// .playbook/lessons-learned.md "Laptop header" and the QA header-measure-*.json evidence.
// V7 (owner, 2026-12-07): the frame took the brand, library, theme and account out of this row,
// so the five tabs show from 1366px (was 1600px) and panel labels from 1600px (laptop-header
// measured the header too tight at 1280px and overflowing at 1440px with a wide fallback font).
const PANEL_BTN = "w-10 min-[1600px]:w-auto min-[1600px]:px-3";
const PANEL_LABEL = "hidden min-[1600px]:inline";
const LIBRARY_BTN = "w-10 min-[1366px]:w-auto min-[1366px]:px-3";
const LIBRARY_LABEL = "hidden min-[1366px]:inline";

// V9.3 (owner decision after #212): below 1600px the five modes sit inside the "Chế độ học"
// select, so a one-time note under it names them. Browser-only; storage errors only mean the note
// may come back next visit.
const MODE_HINT_KEY = "studymap.hint.modes.v1";
// Owner decision (2026-11-25): it shows on at most 3 visits where it is on screen, then stops.
const MODE_HINT_VISITS_KEY = "studymap.hint.modes.v1.visits";
const MODE_HINT_MAX_VISITS = 3;
// The stored count is trusted only as a plain non-negative integer, capped at the maximum: a
// corrupted value ("abc", "-2", "1.5", "Infinity") counts as 0 and is rewritten on the next visit
// instead of keeping the note forever (V9.3 Task 6B). Each key is read on its own, so one blocked
// key does not hide the other.
const readModeHintVisits = () => {
  try {
    const raw = localStorage.getItem(MODE_HINT_VISITS_KEY);
    return /^\d+$/.test(raw ?? "") ? Math.min(Number(raw), MODE_HINT_MAX_VISITS) : 0;
  } catch { return 0; }
};
const modeHintSeen = () => {
  let dismissed = false;
  try { dismissed = localStorage.getItem(MODE_HINT_KEY) === "1"; } catch { /* treat as not seen */ }
  return dismissed || readModeHintVisits() >= MODE_HINT_MAX_VISITS;
};

const MODE_TABS = [
  { key: "chat", label: "Trò chuyện", icon: "MessageSquareText" },
  // Owner 2026-11-25: FileText, so it is not mistaken for the BookOpen library link next to it.
  { key: "reader", label: "Đọc nguồn", icon: "FileText" },
  { key: "mindmap", label: "Sơ đồ tư duy", icon: "Network" },
  { key: "summary", label: "Tóm tắt", icon: "ScrollText" },
  // V9.3 P5b: browser-only Notes Preview (works with no AI source selected).
  { key: "notes", label: "Ghi chú", icon: "Pencil" },
];

export default function MainLayout({
  selectedSources, setSelectedSources, initialAskAbout = null,
  // Feature Pack B (Cross Navigation) — read once as the INITIAL value only,
  // same contract as `initialAskAbout` above (Workspace.jsx already documents
  // why: "sau đó [state] làm chủ y như cũ", so a later click is never
  // fought by a stale URL). A page that lands with `tab=mindmap` but no
  // mindmap data loaded yet shows the same brief blank pane a fresh page
  // load already can (WorkspaceContainer only mounts the MindMap pane once
  // `hasMindmap` is true) — a pre-existing rough edge, not a new one.
  initialWorkspaceMode = "chat", initialRightView = "evidence",
  // Current `?tab=` (Workspace.jsx). Undefined in tests that mount MainLayout alone.
  requestedWorkspaceMode,
  // `location.key` of that URL: changes on every committed navigation, even one that keeps `?tab=`.
  requestedLocationKey,
  requestedNavigationType,
  // Nonce from Command Palette "Mở Gia sư AI" (router state), V4.1 W3-1.
  tutorRequest,
}) {
  useAppHeight();
  const [sources, setSources] = useState([]);
  // "loading" until `/list-indexed` has answered once, then "ready" or "error". An empty
  // `sources` means "no documents" only when this is "ready".
  const [sourcesState, setSourcesState] = useState("loading");
  const onSourcesSettled = useCallback((ok) => setSourcesState(ok ? "ready" : "error"), []);
  // Chat start screen: add one document to the selection (same list the source panel edits).
  const pickSource = useCallback((key) => setSelectedSources((prev) => (prev.includes(key) ? prev : [...prev, key])), [setSelectedSources]);
  // W1-4: the centre empty states (Chat/Mind Map/Summary) have no file input
  // or upload POST logic of their own, by design -- reuse SidebarLeft's,
  // reached here via the registration callback it calls back with (see its
  // own `onUploadReady` comment). A ref, not state: this is a function
  // reference, never rendered. A pending intent bridges the desktop-collapsed
  // state where SidebarLeft is intentionally unmounted in favor of PanelSpine.
  const uploadTriggerRef = useRef(null);
  const pendingUploadIntentRef = useRef(false);
  const registerUploadTrigger = useCallback((fn) => {
    uploadTriggerRef.current = fn;
    if (fn && pendingUploadIntentRef.current) {
      pendingUploadIntentRef.current = false;
      fn();
    }
  }, []);
  const [leftOpen, setLeftOpen] = useState(false);   // chỉ dùng ở chế độ ngăn kéo (<768px)
  const [rightOpen, setRightOpen] = useState(false);
  const [viewportWidth, setViewportWidth] = useState(() => (
    typeof window === "undefined" ? 1440 : window.innerWidth
  ));
  // Từ 768px trở lên hai cột nới được và thu về gáy sách được; trạng thái nhớ qua phiên.
  const panel = usePanelLayout();
  const { drawer: panelDrawer, setCollapsedFor: setPanelCollapsed } = panel;
  useEffect(() => {
    const onResize = () => setViewportWidth(window.innerWidth);
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);
  const tabletSourceRail = !panelDrawer && viewportWidth < 1280;
  // V9.3 P4: on phones only one side panel is open at a time (docs/StudyMap-V9.3/06).
  // Every opener goes through these two, so neither can leave the other open.
  const openLeft = useCallback(() => {
    setLeftOpen(true);
    if (panelDrawer) setRightOpen(false);
  }, [panelDrawer]);
  const openRight = useCallback(() => {
    setRightOpen(true);
    if (panelDrawer) setLeftOpen(false);
  }, [panelDrawer]);
  // V9.3 P4 Focus Mode state (behaviour further below). The right column's collapse while
  // focused is PRESENTATION ONLY (Codex P1, #206): it never goes through usePanelLayout, which
  // persists every change, so leaving or reloading while focused cannot overwrite the learner's
  // saved layout. Every right-column open/close below goes through setRightCollapsed.
  const [focusMode, setFocusMode] = useState(false);
  const [modeHintOpen, setModeHintOpen] = useState(() => !modeHintSeen());
  // The note must never block the page: the first press anywhere but its own button sets it aside
  // for this visit only (not saved), and its body lets clicks through (CSS pointer-events).
  const [modeHintAway, setModeHintAway] = useState(false);
  useEffect(() => {
    if (!modeHintOpen || modeHintAway) return undefined;
    const away = (e) => { if (!e.target.closest?.(".workspace-mode-hint__ok")) setModeHintAway(true); };
    document.addEventListener("pointerdown", away, true);
    return () => document.removeEventListener("pointerdown", away, true);
  }, [modeHintOpen, modeHintAway]);
  const modeSelectRef = useRef(null);
  const dismissModeHint = useCallback((focusSelect = false) => {
    setModeHintOpen(false);
    try { localStorage.setItem(MODE_HINT_KEY, "1"); } catch { /* the note may return next visit */ }
    if (focusSelect) modeSelectRef.current?.focus();
  }, []);
  const [focusRightShown, setFocusRightShown] = useState(false);
  const focusModeRef = useRef(false);
  focusModeRef.current = focusMode;
  const rightCollapsed = focusMode ? !focusRightShown : panel.collapsed.right;
  const setRightCollapsed = useCallback((value) => {
    if (focusModeRef.current) setFocusRightShown(!value);
    else setPanelCollapsed("right", value);
  }, [setPanelCollapsed]);

  // SidebarLeft owns the `/list-indexed` fetch, but a collapsed desktop panel renders only its
  // spine, so nothing fetched: the spine showed no count and the chat offered "upload your first
  // document" to people with a full library. While the list is still unknown and the panel is
  // not mounted, ask once here. Expanding the panel mounts SidebarLeft, which fetches for itself.
  const leftPanelUnmounted = !tabletSourceRail && !panelDrawer && panel.collapsed.left;
  useEffect(() => {
    if (!leftPanelUnmounted || sourcesState !== "loading") return undefined;
    let cancelled = false;
    apiFetch("/list-indexed")
      .then(async (res) => { if (!res.ok) throw await _appError(res); return res.json(); })
      .then((data) => {
        if (cancelled) return;
        // Uploads still being processed are not in `/list-indexed`; without them a library whose
        // only document is mid-processing would read as empty here.
        const dangXuLy = nguonConDangXuLy().map((n) => ({
          source_id: n.sourceId, filename: n.filename || "Tài liệu đang xử lý",
          video_stem: null, status: "processing", progress: 0, can_query: false,
        }));
        setSources((prev) => (prev.length ? prev : [...dangXuLy, ...mergeSources([], data.sources || [], formatFileName)]));
        setSourcesState("ready");
      })
      .catch(() => { if (!cancelled) setSourcesState("error"); });
    return () => { cancelled = true; };
  }, [leftPanelUnmounted, sourcesState]);
  const { isDark, toggleTheme } = useTheme();
  const { user, logout } = useAuth();
  // `selectedDocument` (Study Context's single-document pointer) used to
  // feed the header's center eyebrow/breadcrumb and the LessonHeader title
  // — both removed in round 11 (the merged single-row header has no
  // eyebrow/title slot, matching the approved reference image). Only
  // `selectDocument` (the setter, used by the Mind Map jump-to-node flow
  // below) is still needed from this hook.
  const { selectDocument } = useStudyContext();
  const tutorMemory = useTutorMemory();
  const navigate = useNavigate();

  // ── Workspace architecture (approved audit) ──────────────────────────────
  // Chat/MindMap/Summary now share this ONE central region — `workspaceMode`
  // is pure client state, no navigation. SidebarRight keeps 100% of its own
  // generation/polling logic (untouched) and just FORWARDS its computed data
  // here via `onMindmapDataChange`/`onSummaryDataChange` instead of portaling
  // a modal — see SidebarRight.jsx's two small forwarding effects.
  const [workspaceMode, setWorkspaceMode] = useState(initialWorkspaceMode);
  // A navigation that stays on /app (Command Palette "Tóm tắt", Continue, Back/
  // Forward) keeps this component mounted, so the initial value alone misses a
  // new `?tab=`. XB-5: the effect further down writes the mode into `?tab=`, and
  // React Router commits that location in a transition, so it can arrive AFTER
  // the user picked another mode. Each write is identified by the history key it
  // created (`window.history.state.key`, which becomes `location.key`), never by
  // its tab value: a committed location whose key we wrote is our own echo and is
  // dropped once; any other location is a navigation (Command Palette, Continue,
  // Back/Forward) and wins, even when its tab equals a write still in flight.
  // Keys of writes React never committed (batched away) cannot come back: replace
  // gave their history entry a newer key. A POP (Back/Forward) is always the
  // user's navigation, even to an entry we wrote whose echo never committed (a
  // push made it a previous entry first): it applies and drops that key.
  const ownTabWriteKeysRef = useRef(new Set());
  useEffect(() => {
    if (!requestedWorkspaceMode) return;
    const ownEcho = ownTabWriteKeysRef.current.delete(requestedLocationKey);
    if (ownEcho && requestedNavigationType !== "POP") return;
    setWorkspaceMode(requestedWorkspaceMode);
  }, [requestedWorkspaceMode, requestedLocationKey, requestedNavigationType]);
  // Round 3 CI-blocking regression fix: this used to reuse the DESKTOP
  // persisted `panel.collapsed.left` preference to decide whether the
  // tablet overlay was open. Desktop defaults to collapsed=false (open) at
  // >=1280px (COMFORT_MIN) — a user who registers/lands at 1440px (or
  // simply never closed the panel) carries that same "open" value straight
  // into the tablet band on resize, with no explicit tablet action at all.
  // The overlay then floats over the MindMap toolbar uninvited — exactly
  // what broke e2e/mindmap-toolbar-occlusion.spec.js at 1024px in CI. Fully
  // separate, transient, local state: the tablet overlay is closed by
  // default and opens ONLY on an explicit click of the rail toggle. Width
  // still reads/writes the shared `panel.width.left` (desktop's own
  // collapse/open preference is never touched by any tablet interaction).
  const [tabletShelfOpen, setTabletShelfOpen] = useState(false);
  useEffect(() => {
    // Any transition into OR out of the tablet band, or any workspace-mode switch
    // while already in it, closes a left-open overlay — "switching modes
    // must not leave an unintended shelf overlay covering controls."
    setTabletShelfOpen(false);
  }, [tabletSourceRail, workspaceMode]);
  const triggerUpload = useCallback(() => {
    if (uploadTriggerRef.current) {
      uploadTriggerRef.current();
      return;
    }
    pendingUploadIntentRef.current = true;
    if (panelDrawer) openLeft();
    else if (tabletSourceRail) setTabletShelfOpen(true);
    else setPanelCollapsed("left", false);
  }, [panelDrawer, setPanelCollapsed, tabletSourceRail, openLeft]);
  const [mindmapData, setMindmapData] = useState(null);   // { data, onRegenerate, regenerating } | null
  const [summaryData, setSummaryData] = useState(null);   // summary record | null
  const [summaryContext, setSummaryContext] = useState(null);
  const [readerCitation, setReaderCitation] = useState(null);
  // Keep the active client-side pane in this history entry so a round trip to
  // the Study library returns to the same pane. This does not route between
  // Chat/Mind Map/Summary: WorkspaceContainer still owns all three panes and
  // keeps them simultaneously mounted; the query value is only a remount seed.
  useEffect(() => {
    if (window.location.pathname !== "/app") return;
    const params = new URLSearchParams(window.location.search);
    const current = params.get("tab") || "chat";
    if (current === workspaceMode) return;
    if (workspaceMode === "chat") params.delete("tab");
    else params.set("tab", workspaceMode);
    const search = params.toString();
    navigate(
      { pathname: window.location.pathname, search: search ? `?${search}` : "", hash: window.location.hash },
      { replace: true, state: window.history.state?.usr },
    );
    const key = window.history.state?.key;
    if (key) ownTabWriteKeysRef.current.add(key);
  }, [navigate, workspaceMode]);
  // Auto-switch to a newly-populated tab ONCE (null → non-null), not on every
  // later update (Save/regenerate) — those must not yank the user off Chat.
  const hadMindmapRef = useRef(false);
  const hadSummaryRef = useRef(false);
  useEffect(() => {
    // __restoredOnLoad (SidebarRight's auto-select-most-recent-map-on-load
    // fix): a library restore on mount must not also yank a Chat-first user
    // into Mind Map mode, only a freshly-finished generation should.
    if (mindmapData && !hadMindmapRef.current && !mindmapData?.data?.__restoredOnLoad) {
      setWorkspaceMode("mindmap");
    }
    hadMindmapRef.current = Boolean(mindmapData);
  }, [mindmapData]);
  useEffect(() => {
    if (summaryData && !hadSummaryRef.current) setWorkspaceMode("summary");
    hadSummaryRef.current = Boolean(summaryData);
  }, [summaryData]);
  const onSwitchToChat = useCallback(() => setWorkspaceMode("chat"), []);
  // Feature Pack B — the other direction of the same switch, for Chat's own
  // "Xem tóm tắt" button.
  const onSwitchToSummary = useCallback(() => setWorkspaceMode("summary"), []);
  const onOpenReaderCitation = useCallback((citation) => {
    setReaderCitation({ ...citation, nonce: Date.now() });
    setWorkspaceMode("reader");
  }, []);
  // V93-F2 (N7): a Reader passage for the signed-in user's note, staged in Notes (never saved on
  // arrival). Same mode switch as a citation, so the ?tab= echo rules (XB-5) apply unchanged.
  const userIdForNotes = user?.id ?? null;
  const [noteHandoff, setNoteHandoff] = useState(null);
  useEffect(() => { setNoteHandoff(null); }, [userIdForNotes]);
  const onReaderNote = useCallback((passage) => {
    if (!userIdForNotes) return;
    setNoteHandoff({ ...passage, userId: userIdForNotes, nonce: Date.now() });
    setWorkspaceMode("notes");
  }, [userIdForNotes]);
  const onNoteHandoffDone = useCallback(() => setNoteHandoff(null), []);
  const openTimeline = useCallback(() => {
    setRightView("timeline");
    if (panel.drawer) openRight(); else setRightCollapsed(false);
  }, [panel, openRight, setRightCollapsed]);

  // ONE controller, ONE Inspector, shared by MindElixirView (via WorkspaceContainer)
  // and the KnowledgeInspector rendered directly below — selection state
  // survives switching modes because it lives HERE, not inside MindElixirView.
  const mindMapController = useMindMapController(mindmapData?.data);
  // Feature Pack C (Keyboard-first Research Workspace) — the individual
  // callbacks below are each `useCallback`-stabilized INSIDE the hook, but
  // the object `useMindMapController` returns is a fresh literal every
  // render (pre-existing — see `onJumpToMindMapNode`'s own dependency on the
  // whole object just below). Destructuring the specific pieces this file's
  // new keyboard effects need keeps THOSE effects from re-subscribing on
  // every unrelated render, without touching the hook itself.
  const { goBack: mmGoBack, goForward: mmGoForward, jumpTo: mmJumpTo, selected: mmSelected, relations: mmRelations, clearSelectedNode: mmClearSelectedNode } = mindMapController;
  const [mindMapBackendContext, setMindMapBackendContext] = useState(null);
  useEffect(() => {
    const mapId = mindmapData?.data?.id;
    const nodeId = mmSelected?.id;
    if (!mapId || !nodeId) { setMindMapBackendContext(null); return undefined; }
    const controller = new AbortController();
    fetchMindmapNodeContext(mapId, nodeId, controller.signal)
      .then(setMindMapBackendContext)
      .catch((error) => { if (error.name !== "AbortError") setMindMapBackendContext(null); });
    return () => controller.abort();
  }, [mindmapData?.data?.id, mmSelected?.id]);
  // The one close path for the right panel (X, backdrop, Escape). Closing the
  // Mind Map node detail -- desktop overlay or mobile bottom sheet -- also clears
  // the contextual selection, so the same node can be tapped again and the closed
  // detail does not come back. Chat, Summary and the generic drawer keep their
  // existing close behaviour; Guided close never comes through here.
  const closeRightPanel = useCallback(() => {
    if (workspaceMode === "mindmap") {
      // H3A — this close is about hiding the detail panel (so the same
      // node can be re-tapped), never about telling Export Studio the
      // user's branch pick is forgotten.
      mmClearSelectedNode({ preserveExportIntent: true });
      setRightOpen(false);
      return;
    }
    if (panel.drawer) {
      setRightOpen(false);
      return;
    }
    setRightCollapsed(true);
  }, [workspaceMode, mmClearSelectedNode, panel, setRightCollapsed]);

  // Node/citation triggers open the same inspector used by Chat and Summary.
  // The controller remains mounted, so opening this surface never touches the
  // Mind Elixir instance or its viewport transform.
  useEffect(() => {
    if (!mmSelected?.id) return;
    if (panelDrawer) openRight();
    else setRightCollapsed(false);
  }, [mmSelected?.id, panelDrawer, setRightCollapsed, openRight]);

  // Feature Pack A (Research Timeline) — "Jump" to a mindmap-node entry must
  // switch the pane INTO view before scrolling it: MindElixirView stays
  // permanently mounted once it's had data (WorkspaceContainer toggles CSS
  // `hidden`, never unmounts it — see that file's own comment), but a
  // `display:none` pane has no layout box, so `scrollIntoView` needs one
  // paint after becoming visible before it can compute anything real.
  const onJumpToMindMapNode = useCallback((id) => {
    setWorkspaceMode("mindmap");
    requestAnimationFrame(() => mindMapController.jumpTo(id));
  }, [mindMapController]);

  // Task 3 "Open source" (Knowledge Inspector) — reuses the EXISTING Study
  // Context selector, same call SummaryPane already makes; "closing" now
  // means switching the Workspace back to Chat, not dismissing a modal.
  const onInspectorOpenSource = useCallback((stem, citation = null) => {
    if (!stem) return;
    selectDocument(stem, { source: "mindmap" });
    if (citation) {
      onOpenReaderCitation({ ...citation, stem });
      return;
    }
    setWorkspaceMode("chat");
  }, [onOpenReaderCitation, selectDocument]);
  const onInspectorAskAI = useCallback((request) => {
    const text = typeof request === "string" ? request : request?.text;
    if (!text) return;
    mindmapData?.data?.onAskDirect?.(text, {
      mapId: mindmapData?.data?.id,
      nodeId: request?.nodeId,
      citations: request?.citations || [],
    });
  }, [mindmapData]);

  const inspectorProps = useMemo(() => ({
    node: mindMapController.selected, relations: mindMapController.relations, breadcrumb: mindMapController.breadcrumb,
    generating: Boolean(mindmapData?.data?.generating),
    documentTitle: mindmapData?.data?.title || "",
    sources: Array.isArray(mindmapData?.data?.sources) ? mindmapData.data.sources : [],
    mapMeta: mindmapData?.data ? {
      sources: Array.isArray(mindmapData.data.sources) ? mindmapData.data.sources.length : 0,
      nodes: Array.isArray(mindmapData.data.nodes) ? mindmapData.data.nodes.length : 0,
      created: mindmapData.data.created_at ? new Date(mindmapData.data.created_at).toLocaleDateString() : "",
    } : null,
    backendContext: mindMapBackendContext,
    onNavigate: mindMapController.jumpTo, onAskAI: onInspectorAskAI, onOpenSource: onInspectorOpenSource,
    nav: mindMapController.nav,
  }), [mindMapController, mindmapData, mindMapBackendContext, onInspectorAskAI, onInspectorOpenSource]);
  // Đăng xuất thường giữ NGUYÊN hành vi cũ: về trang chủ, không thông báo gì.
  // Chỉ ca đăng xuất-vì-vừa-đổi-mật-khẩu mới đi tới `/login` kèm một MÃ thông báo —
  // người dùng cần thấy xác nhận rằng mật khẩu đã đổi, và cần đăng nhập lại ngay ở
  // đúng chỗ để làm việc đó.
  // V9.3 P5b: write pending browser notes before leaving. If the browser refuses, warn once
  // and stay; a second click leaves (session cleanup then drops the in-memory draft).
  const notesWarnedRef = useRef(false);
  const handleLogout = async (tuyChon) => {
    const flushed = flushPendingNotes();
    if (!flushed.ok && !tuyChon?.lyDo && !notesWarnedRef.current) {
      notesWarnedRef.current = true;
      toast("Chưa lưu được ghi chú trên trình duyệt này. Sao chép ghi chú trước khi đăng xuất, hoặc bấm Đăng xuất lần nữa để rời đi và bỏ bản nháp.", { type: "error", duration: 12000 });
      return;
    }
    await logout();
    const ma = tuyChon?.lyDo;
    if (ma) navigate(`/login?tb=${encodeURIComponent(ma)}`, { replace: true });
    else navigate("/");
  };

  // ── Signature state: evidence margin ⇄ citation chips ──
  // `evidence` = provenance of the latest answer ({ sources, chunks }).
  // `highlight` = the citation a user is pointing at, shared so a chip in the
  // answer and its source frame light up together (either direction).
  const [evidence, setEvidence] = useState(null);
  const [highlight, setHighlight] = useState(null); // { stem, chunkId } | null
  const onHighlight = useCallback((c) => setHighlight(c), []);

  // Task 16 — "Hỏi về đoạn này" (EvidenceDrawer, inside the mindmap overlay)
  // prefills + focuses the chat composer with the evidence snippet. `nonce`
  // forces ChatArea's effect to re-fire even if the same snippet is asked
  // about twice in a row (object identity, not just text, changes).
  //
  // Phase 4A.3: một Câu hỏi gợi ý bấm từ Thư viện học tập tới thẳng đây qua
  // `initialAskAbout` (Workspace.jsx đọc `?prompt=`) — dùng NGUYÊN VĂN câu hỏi đã
  // sinh sẵn từ Question Engine, KHÔNG bọc qua mẫu "Về đoạn này..." của
  // `onAskAbout` bên dưới (mẫu đó chỉ đúng cho một ĐOẠN trích dẫn, không đúng cho
  // một câu hỏi đã hoàn chỉnh).
  const [askAboutDraft, setAskAboutDraft] = useState(initialAskAbout); // { text, nonce } | null
  const onAskAbout = useCallback((snippet) => {
    const text = String(snippet || "").trim();
    if (!text) return;
    setAskAboutDraft({ text: `Về đoạn này: "${text}" — hãy giải thích thêm.`, nonce: Date.now() });
  }, []);

  // Phase 4C, Step 6 — "một bộ phát duy nhất": Gia sư AI gửi câu hỏi thẳng vào
  // chat qua CHÍNH `setAskAboutDraft` ở trên, không bọc mẫu "Về đoạn này...",
  // giống hệt cách `initialAskAbout` (Câu hỏi gợi ý, Phase 4A.3) đã seed state
  // này. Không tạo state chat thứ hai.
  const askDirect = useCallback((text, context = null) => {
    const t = String(text || "").trim();
    if (!t) return;
    setAskAboutDraft({ text: t, nonce: Date.now(), context });
  }, []);

  // Gia sư AI + Lề bằng chứng dùng chung MỘT cột (hard constraint: không thêm
  // cột thứ ba) — `rightView` chọn tab nào đang hiện trong nó.
  const [rightView, setRightView] = useState(initialRightView);   // "evidence" | "tutor" | "timeline"
  const [headerSurface, setHeaderSurface] = useState(null); // study-tools
  const studyToolsTriggerRef = useRef(null);
  // Both lists start as "loading", not "empty": the right panel owns the two fetches and is
  // always mounted (`rightSurfaceVisible`), but it can only report from an effect, i.e. after
  // the first commit. Starting from "not loading" drew the empty screen for that one commit.
  const [libraries, setLibraries] = useState({
    mindMaps: [], summaries: [], mindMapActions: null, summaryActions: null,
    mindMapInitialLoading: true, summaryInitialLoading: true,
  });
  const updateMindmapLibrary = useCallback((value) => setLibraries((prev) => ({
    ...prev,
    mindMaps: value.mindMaps || [],
    mindMapActions: value.actions || null,
    mindMapInitialLoading: Boolean(value.initialLoading),
    mindMapLoadError: value.loadError || null,
  })), []);
  const updateSummaryLibrary = useCallback((value) => setLibraries((prev) => ({
    ...prev,
    summaries: value.summaries || [],
    summaryActions: value.actions || null,
    summaryInitialLoading: Boolean(value.initialLoading),
    summaryLoadError: value.loadError || null,
  })), []);
  // Lệnh một-lần (nonce) để "Xem sơ đồ"/"Xem tóm tắt" ở Tutor chuyển đúng tab
  // Artifacts trong SidebarRight — KHÔNG điều hướng, KHÔNG route mới (tutorActions.js
  // giải thích lý do: Workspace không có `document_id` để gọi `duongDi`).
  const [artifactRequest, setArtifactRequest] = useState(null);
  const openTutor = useCallback(() => {
    setRightView("tutor");
    if (panel.drawer) openRight(); else setRightCollapsed(false);
  }, [panel, openRight, setRightCollapsed]);
  const handledTutorRequestRef = useRef(null);
  useEffect(() => {
    if (!tutorRequest || handledTutorRequestRef.current === tutorRequest) return;
    handledTutorRequestRef.current = tutorRequest;
    openTutor();
  }, [tutorRequest, openTutor]);
  // Snapshot of the right panel before an artifact request takes it over, so
  // closing the Guided dialog can put back exactly what was there (node detail,
  // another Inspector tab, or a collapsed panel) instead of blanking it.
  const panelBeforeArtifactRef = useRef(null);
  // `create`: the request comes from a "create" button (Mind Map empty state),
  // not from a "view" link (Tutor "Xem sơ đồ"); SidebarRight then runs the same
  // create route as the toolbar's "Tạo sơ đồ mới".
  const openArtifact = useCallback((tab, { create = false } = {}) => {
    if (!panelBeforeArtifactRef.current) {
      panelBeforeArtifactRef.current = { rightOpen, rightView, collapsed: rightCollapsed };
    }
    setRightView("evidence");
    setArtifactRequest({ tab, nonce: Date.now(), create });
    openRight();
    if (!panel.drawer) setRightCollapsed(false);
  }, [panel, rightOpen, rightView, openRight, rightCollapsed, setRightCollapsed]);

  const closeHeaderSurface = useCallback(() => setHeaderSurface(null), []);
  const openStudyTool = useCallback((view) => {
    setRightView(view);
    setHeaderSurface(null);
    // Codex P1 (#208): a desktop column is shown by rightCollapsed, not rightOpen. Overlays
    // (phone drawer, Mind Map) use rightOpen; the column goes through the focus-aware setter.
    if (panelDrawer || workspaceMode === "mindmap") openRight();
    else setRightCollapsed(false);
  }, [openRight, panelDrawer, workspaceMode, setRightCollapsed]);
  // Structural refactor (Learning Canvas lesson header + next-action strip) —
  // ONE real action per artifact type, shared by the header's mode-switch
  // tabs and ChatArea's next-action strip: switch to the pane if it
  // already has data (same as clicking a mode tab), otherwise
  // bounce to the Inspector's existing "Tạo sơ đồ"/"Tạo tóm tắt" generator
  // via the SAME openArtifact mechanism Tutor's "Xem sơ đồ"/"Xem tóm tắt"
  // links already use just above — no new generation logic, no mock.
  const onMindmapAction = useCallback(() => {
    if (mindmapData?.data) setWorkspaceMode("mindmap"); else openArtifact("mindmap", { create: true });
  }, [mindmapData, openArtifact]);
  const summaryCreate = libraries.summaryActions?.create;
  const onSummaryAction = useCallback(() => {
    if (summaryData) setWorkspaceMode("summary");
    // SidebarRight's generator (summaryActions.create). openArtifact alone never
    // starts a summary: nothing mounted consumes it since 99258df.
    else if (summaryCreate) summaryCreate();
    else openArtifact("summary");
  }, [summaryData, summaryCreate, openArtifact]);
  const summaryLibrary = useMemo(() => (libraries.summaryActions ? {
    items: libraries.summaries,
    select: libraries.summaryActions.select,
    create: libraries.summaryActions.create,
    creating: Boolean(libraries.summaryActions.creating),
    jobLabel: libraries.summaryActions.jobLabel,
    loading: Boolean(libraries.summaryInitialLoading),
    loadError: libraries.summaryLoadError || null,
    retryLoad: libraries.summaryActions.retryLoad,
  } : null), [libraries.summaries, libraries.summaryActions, libraries.summaryInitialLoading, libraries.summaryLoadError]);

  // Feature Pack B (Cross Navigation) — real dead end found: while on the
  // MindMap tab WITH a map loaded, the right column shows ONLY
  // KnowledgeInspector (see the `workspaceMode === "mindmap" && hasMindmap`
  // swap below); SidebarRight, and with it the Research Timeline tab, is
  // unreachable. Everywhere else `rightView = "timeline"` already works
  // (SidebarRight is what's showing — including MindMap mode with NO map
  // yet, round 5: SidebarRight shows its own generator there, not
  // KnowledgeInspector). This is the ONE case that needs an actual overlay —
  // a floating panel ON TOP of the Inspector, not a replacement for it.
  // Jumping to a question/evidence entry from the MindMap-mode overlay must
  // switch workspaceMode itself, or the jump has no visible effect (the
  // panel it lands in — Chat's composer, the Evidence tab — isn't the one on
  // screen). Closes the overlay too: once you've jumped away from MindMap,
  // there's nothing left for it to float over.


  // Step 10 — Ctrl+/ (hoặc Cmd+/) mở Gia sư AI từ bất cứ đâu trong Workspace.
  useEffect(() => {
    const onKey = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "/") { e.preventDefault(); openTutor(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [openTutor]);

  // Feature Pack C (Keyboard-first Research Workspace) — "?" and the global
  // Alt+ workspace shortcuts (mục 3 + 7). ShortcutsOverlay's open state lives
  // HERE, same reasoning as `timelineOverlayOpen` above: it's the one place
  // already reachable both from the header AND from CommandPalette.jsx (a
  // sibling component mounted outside this tree — see shortcutsBus.js for
  // why that needs a DOM event instead of a prop).
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  useEffect(() => {
    const onExternalOpen = () => setShortcutsOpen(true);
    window.addEventListener(OPEN_SHORTCUTS_EVENT, onExternalOpen);
    return () => window.removeEventListener(OPEN_SHORTCUTS_EVENT, onExternalOpen);
  }, []);
  useEffect(() => {
    const onKey = (e) => {
      const action = globalShortcutAction(e, { activeElement: document.activeElement });
      if (!action) return;
      // Global shortcuts must not reach THROUGH an open modal (ShortcutsOverlay
      // itself, Command Palette, the Summary modal, the MindMap-mode Timeline
      // overlay's `.me-container`-adjacent siblings...) — same selector
      // MainLayout's own right-drawer Escape effect already guards with below.
      // "help" is the ONE exception: it must still be able to TOGGLE its own
      // overlay closed while that overlay is the thing open, same self-toggle
      // exception CommandPalette's own Ctrl+K already has for its own modal.
      //
      // Round 9 fix: `.me-container` stays PERMANENTLY in the DOM once a Mind
      // Map has ever been shown (WorkspaceContainer keeps panes mounted, only
      // toggling the wrapper's `hidden` class, so ChatArea/mind-elixir never
      // remount on a mode switch) — a bare existence check therefore matched
      // it even while hidden, silently blocking every global shortcut
      // (Alt+C/M/S/T, history back/forward) forever after the first
      // generation. `hasVisibleBlockingOverlay` (keyboardShortcuts.js)
      // restricts the guard to an element that's actually on screen.
      const overlayCandidates = document.querySelectorAll('[aria-modal="true"], .me-container');
      if (action !== "help" && hasVisibleBlockingOverlay(overlayCandidates)) return;
      e.preventDefault();
      switch (action) {
        case "help": return setShortcutsOpen((v) => !v);
        case "nav-chat": return onSwitchToChat();
        // Alt+M mirrors the header's own mode tabs above (IA pass, round 5:
        // the Mind Map tab is now always enabled — see WorkspaceEmptyState
        // for what renders with no map yet, same as clicking the tab does).
        case "nav-mindmap": return setWorkspaceMode("mindmap");
        // Alt+S mirrors the EXISTING header "StudyMap" <Link to="/app/study">
        // above — same destination, no new route invented.
        case "nav-studymap": return navigate("/app/study");
        case "nav-timeline": return openTimeline();
        case "history-back": return mmGoBack();
        case "history-forward": return mmGoForward();
        default: return;
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onSwitchToChat, navigate, openTimeline, mmGoBack, mmGoForward]);

  // Feature Pack C — MindMap relation navigation (mục 4 + 5): center / parent /
  // child / sibling, bare c/u/d/[/]. Scoped to `workspaceMode === "mindmap"`
  // only, and skipped entirely while the mind-elixir canvas itself has focus
  // (`.me-container` — see keyboardShortcuts.js's `mindmapRelationAction` doc
  // comment for why: that canvas is `editable: true` and binds its OWN
  // Arrow/Enter/Tab/Delete keymap directly on the container; this effect
  // never claims any key mind-elixir's table already uses, so the two never
  // fight over the same press). `jumpTo` already both selects AND centers
  // (mind.selectNode + scrollIntoView, see useMindMapController.js), so
  // "center" and every relation jump share the one existing primitive.
  useEffect(() => {
    if (workspaceMode !== "mindmap") return;
    const onKey = (e) => {
      if (document.activeElement?.closest?.(".me-container")) return;
      // Same open-modal guard as the global effect above — belt-and-suspenders
      // alongside `mindmapRelationAction`'s own interactive-target check
      // (ShortcutsOverlay's close button already blocks it that way, since
      // Modal.jsx focuses that button on open; this also covers a modal open
      // while focus happens to sit on non-interactive text inside it).
      if (document.querySelector('[aria-modal="true"]')) return;
      const action = mindmapRelationAction(e, { activeElement: document.activeElement });
      if (!action || !mmSelected?.id) return;
      e.preventDefault();
      switch (action) {
        case "center": return mmJumpTo(mmSelected.id);
        case "parent": return mmRelations.parent && mmJumpTo(mmRelations.parent.id);
        case "child": return mmRelations.children[0] && mmJumpTo(mmRelations.children[0].id);
        case "prev-sibling": return mmRelations.prev && mmJumpTo(mmRelations.prev.id);
        case "next-sibling": return mmRelations.next && mmJumpTo(mmRelations.next.id);
        default: return;
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [workspaceMode, mmSelected, mmRelations, mmJumpTo]);

  // Step 10 — Escape đóng ngăn kéo lề phải (khổ hẹp). Bỏ qua khi một overlay
  // khác đang mở (modal tóm tắt/sơ đồ — `[aria-modal]`/`.me-container`) để
  // không tranh phím Escape với overlay đó, giống guard đã có ở
  // `chatFocus.js::shouldFocusOnSlash`.
  //
  // Round 3 QA closure — extended to the tablet rail's expanded-shelf
  // overlay (same floating/backdrop treatment as the drawer, so it earns
  // the same Escape contract). `tabletShelfOpen` itself is the local,
  // transient state declared above (not derived from desktop's persisted
  // panel.collapsed.left — see that declaration's own comment for why).
  useEffect(() => {
    const onKey = (e) => {
      if (e.key !== "Escape" || !((panelDrawer && (rightOpen || leftOpen)) || tabletShelfOpen)) return;
      // Defer to real modal dialogs only. `.me-container` is the Mind Map canvas
      // itself, present for the whole MindMap mode, so it must not block Escape.
      if (document.querySelector('[aria-modal="true"]')) return;
      if (tabletShelfOpen) setTabletShelfOpen(false);
      // V6: the phone source drawer had no keyboard way out (only its X and the backdrop).
      else if (panelDrawer && leftOpen) setLeftOpen(false);
      else closeRightPanel();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [panelDrawer, rightOpen, leftOpen, closeRightPanel, tabletShelfOpen]);

  // ── V9.3 P4 Focus Mode (docs/StudyMap-V9.3/06) ──
  // Hides the secondary UI (CSS on `data-focus`) and keeps the mode switch and its own exit
  // button. Nothing that holds state is unmounted: the source panel is hidden, not collapsed
  // (collapsing it on desktop unmounts SidebarLeft); the evidence column is collapsed but its
  // aside always stays mounted, so a citation opened while focused still shows. The layout
  // before (panel columns, phone drawers, tablet shelf) is snapshotted and put back on exit.
  const focusSnapshotRef = useRef(null);
  const enterFocus = useCallback(() => {
    // Only transient, unsaved state is snapshotted; the saved column layout is never written.
    focusSnapshotRef.current = { leftOpen, rightOpen, tabletShelfOpen };
    setLeftOpen(false);
    setRightOpen(false);
    setTabletShelfOpen(false);
    setHeaderSurface(null);
    setFocusRightShown(false);
    setFocusMode(true);
  }, [leftOpen, rightOpen, tabletShelfOpen]);
  const exitFocus = useCallback(() => {
    const saved = focusSnapshotRef.current;
    focusSnapshotRef.current = null;
    setFocusMode(false);
    setFocusRightShown(false);
    if (!saved) return;
    setLeftOpen(saved.leftOpen);
    setRightOpen(saved.rightOpen);
    setTabletShelfOpen(saved.tabletShelfOpen);
  }, []);
  useEffect(() => {
    if (!focusMode) return undefined;
    const onKey = (e) => {
      if (e.key !== "Escape") return;
      // A dialog keeps Escape (docs/StudyMap-V9.3/03); an open phone drawer is closed first by
      // the handler above, so one press never does both.
      if (document.querySelector('[aria-modal="true"]')) return;
      if ((panelDrawer && (rightOpen || leftOpen)) || tabletShelfOpen) return;
      exitFocus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [focusMode, exitFocus, panelDrawer, rightOpen, leftOpen, tabletShelfOpen]);

  const rightSurfaceVisible = true;

  // V9.3 P4b (docs/StudyMap-V9.3/06): the header's "Nguồn" / "Dẫn chứng" buttons drive the same
  // state as the spines, drawers and tablet shelf, so they never disagree with what is shown.
  // Phones (drawers) keep one side panel open at a time through openLeft/openRight. The evidence
  // column goes through setRightCollapsed, so Focus Mode shows it without saving it.
  const evidenceIsOverlay = panelDrawer || workspaceMode === "mindmap";
  const sourcesOpen = panelDrawer ? leftOpen : tabletSourceRail ? tabletShelfOpen : !panel.collapsed.left;
  const evidenceOpen = evidenceIsOverlay ? rightOpen : !rightCollapsed;
  const toggleSources = useCallback(() => {
    if (panelDrawer) { if (leftOpen) setLeftOpen(false); else openLeft(); }
    else if (tabletSourceRail) setTabletShelfOpen((open) => !open);
    else setPanelCollapsed("left", !panel.collapsed.left);
  }, [panelDrawer, leftOpen, openLeft, tabletSourceRail, setPanelCollapsed, panel.collapsed.left]);
  const toggleEvidence = useCallback(() => {
    if (evidenceOpen) { closeRightPanel(); return; }
    setRightView("evidence");
    if (evidenceIsOverlay) openRight();
    else setRightCollapsed(false);
  }, [evidenceOpen, closeRightPanel, evidenceIsOverlay, openRight, setRightCollapsed]);
  // 2026-09-21: Mind Map's node-detail surface must be a closed-by-default
  // overlay that does not consume grid width (spec section 8) -- distinct
  // from Chat/Summary's persistent evidence rail, which stays as-is.
  // `mindmapToolOverlay`'s fixed/floating styling already existed below
  // (`.mindmap-tools-overlay`) but this flag was hardcoded `false`, so that
  // branch never actually rendered -- Mind Map mode fell through to the
  // same always-visible persistent-rail behavior as Chat/Summary, taking
  // real grid width and showing an empty state with nothing selected,
  // contradicting both the approved desktop mock and this section's
  // explicit "closed by default... must not consume grid width... overlay
  // the right edge" requirement. (main independently kept this flag wired
  // through its own JSX but left it hardcoded `false` -- turning it on here
  // is what this branch's whole redesign is built around.)
  const mindmapToolOverlay = workspaceMode === "mindmap" && !panel.drawer;
  const rightSurfaceHidden = (mindmapToolOverlay || panel.drawer) ? !rightOpen : rightCollapsed;
  const leftSurfaceHidden = panel.drawer && !leftOpen;
  // A surface that turns inert while it holds focus would drop focus to <body>. Hand it to the
  // control that reopens the surface: the header tools trigger (mobile) or the column's spine.
  const leftAsideRef = useRef(null);
  const rightAsideRef = useRef(null);
  // The reverse hand-off: opening the phone drawer from the header puts focus inside it, so
  // a keyboard or screen-reader user lands where the drawer's content is, not behind it.
  useEffect(() => {
    if (!panel.drawer || !leftOpen) return;
    leftAsideRef.current
      ?.querySelector('button:not([disabled]), [href], input:not([disabled]), [tabindex]:not([tabindex="-1"])')
      ?.focus();
  }, [panel.drawer, leftOpen]);
  useLayoutEffect(() => {
    for (const [hidden, ref, spine] of [[leftSurfaceHidden, leftAsideRef, ".panel-spine--left"], [rightSurfaceHidden, rightAsideRef, ".panel-spine--right"]]) {
      if (!hidden || !ref.current?.contains(document.activeElement)) continue;
      const trigger = studyToolsTriggerRef.current;
      (trigger?.offsetParent ? trigger : document.querySelector(spine))?.focus();
    }
  }, [leftSurfaceHidden, rightSurfaceHidden]);

  // Auto-open the overlay exactly when there's a node to show evidence for
  // (contextual, per section 4's ownership table); auto-close when the
  // selection is cleared or the mode is switched away, so the panel never
  // shows stale content from a previous node or a previous map. Manual
  // close (the drawer's own X) always wins until the next selection.
  const mindmapSelectedNodeId = mindMapController.selected?.id ?? null;
  useEffect(() => {
    if (!mindmapToolOverlay) return;
    setRightOpen(Boolean(mindmapSelectedNodeId));
  }, [mindmapToolOverlay, mindmapSelectedNodeId]);

  // Explicit close of the Guided dialog (X / Escape). Restores the panel state
  // captured by openArtifact; a selected MindMap node keeps the overlay open so
  // node detail reappears underneath. A successful submit does not call this,
  // so generation progress stays visible.
  const restoreAfterGuidedClose = useCallback(() => {
    const saved = panelBeforeArtifactRef.current;
    panelBeforeArtifactRef.current = null;
    if (!saved) return;
    setRightView(saved.rightView);
    if (mindmapToolOverlay) {
      setRightOpen(saved.rightOpen || Boolean(mindmapSelectedNodeId));
    } else if (!panel.drawer) {
      setRightCollapsed(saved.collapsed);
    } else {
      setRightOpen(saved.rightOpen);
    }
  }, [mindmapToolOverlay, mindmapSelectedNodeId, panel, setRightCollapsed]);

  // Leaving MindMap (to Chat or Summary) ends the contextual node: clear the
  // selection and close the overlay. MindElixirView stays mounted while hidden,
  // so without this the old selection would reopen the detail on the next
  // MindMap visit.
  const previousWorkspaceModeRef = useRef(workspaceMode);
  useEffect(() => {
    const previous = previousWorkspaceModeRef.current;
    previousWorkspaceModeRef.current = workspaceMode;
    if (previous !== "mindmap" || workspaceMode === "mindmap") return;
    mmClearSelectedNode();
    setRightOpen(false);
  }, [workspaceMode, mmClearSelectedNode]);

  // Out of the way while anything else is open over the workspace (menus, drawers, the tablet
  // shelf), in Focus Mode, and in Mind Map mode (its contextual toolbar row sits right under the
  // header; independent review of #213); from 1366px CSS hides it with the select (V7).

  const showModeHint = modeHintOpen && !modeHintAway && !focusMode && !headerSurface && !tabletShelfOpen
    && !(panelDrawer && (leftOpen || rightOpen)) && workspaceMode !== "mindmap";
  // Count a visit once per page load, and only when the note is really on screen (below 1600px).
  const modeHintCounted = useRef(false);
  useEffect(() => {
    if (!showModeHint || modeHintCounted.current) return;
    if (!window.matchMedia?.("(max-width: 1365px)").matches) return;
    modeHintCounted.current = true;
    const visits = readModeHintVisits();
    if (visits >= MODE_HINT_MAX_VISITS) return;
    try { localStorage.setItem(MODE_HINT_VISITS_KEY, String(visits + 1)); } catch { /* blocked: may come back next visit */ }
  }, [showModeHint, viewportWidth]);

  // V7 (owner, 2026-12-07): from 1024px the workspace sits in the app frame (sidebar) under the
  // shared top bar, with a title block naming what is being studied. Below that the phone/tablet
  // header stays as it was. Rendered by width (not CSS) so one account menu exists at a time.
  const desktopFrame = viewportWidth >= 1024;
  // V7: from 1024px the title block sits above the workspace header, so the fixed overlays
  // (tablet source rail, mind-map tools) start below the header's real bottom, not at 56px.
  // Phones keep 56px: there the shell may be transformed (useAppHeight pan), and its fixed
  // children are positioned against it.
  const wsHeaderRef = useRef(null);
  useLayoutEffect(() => {
    const header = wsHeaderRef.current;
    const shell = header?.closest(".workspace-shell");
    if (!header || !shell) return undefined;
    if (!desktopFrame || typeof ResizeObserver === "undefined") {
      shell.style.removeProperty("--ws-top");
      shell.style.removeProperty("--ws-left");
      return undefined;
    }
    // --ws-left: the V7 sidebar sits left of the shell, so a fixed overlay starts at the shell's edge.
    const set = () => {
      const r = header.getBoundingClientRect();
      shell.style.setProperty("--ws-top", `${Math.round(r.bottom)}px`);
      shell.style.setProperty("--ws-left", `${Math.round(r.left)}px`);
    };
    set();
    // The title block above can change height (wrapping, Focus Mode hides it) and move the header.
    const ro = new ResizeObserver(set);
    ro.observe(header);
    if (header.previousElementSibling) ro.observe(header.previousElementSibling);
    return () => ro.disconnect();
  }, [desktopFrame]);
  const selectedNames = selectedSources
    .map((key) => sources.find((s) => (s.video_stem || s.video) === key)?.filename)
    .filter(Boolean);

  return (
    <AppFrame className="app-frame--fixed workspace-frame">
    {({ openMenu, menuOpen, menuControls, unread }) => (
    <div className="app-shell-height workspace-shell flex flex-col overflow-hidden font-body transition-theme" data-focus={focusMode ? "true" : "false"} style={{ background: "var(--bg-base)", color: "var(--text-primary)" }}>

      <a href="#main-content" className="skip-link">Bỏ qua đến nội dung chính</a>

      {desktopFrame && (
        <div className="workspace-v7-head focus-hide">
          <div className="app-page__topbar">
            <AppTopbar crumb="Không gian học" onMenu={openMenu} menuOpen={menuOpen} menuControls={menuControls}
              unread={unread} user={user} onLogout={handleLogout} onShowShortcuts={() => setShortcutsOpen(true)} />
          </div>
          <div className="workspace-title">
            <div className="min-w-0">
              <p className="app-page__eyebrow">Không gian học</p>
              <p className="workspace-title__name" title={selectedNames.join(", ") || undefined}>
                {selectedNames.length === 1 ? formatFileName(selectedNames[0])
                  : selectedNames.length > 1 ? `${selectedNames.length} tài liệu đang học cùng lúc`
                    : "Chọn tài liệu để bắt đầu"}
              </p>
              <p className="workspace-title__meta">
                {sourcesState === "ready"
                  ? `${selectedSources.length} nguồn đang chọn · ${sources.length} tài liệu trong thư mục nguồn`
                  : "Đang tải thư mục nguồn…"}
              </p>
            </div>
            <Link to="/app/study/quiz/new" className="btn-secondary workspace-title__practice">
              <Icon name="ClipboardCheck" size={16} aria-hidden="true" /> Luyện tập
            </Link>
          </div>
        </div>
      )}

      {/* ── TOP HEADER ── V9.3 P4b: z-[45] keeps the header above drawer backdrops (z-30) and
          drawers (z-40) so "Nguồn"/"Dẫn chứng" stay usable while a panel is open; modals (z-50)
          still cover it. */}
      <header ref={wsHeaderRef}
        className="workspace-global-header relative z-[45] flex items-center gap-1.5 lg:gap-4 px-2 lg:px-5 h-[56px] border-b border-border flex-shrink-0 transition-theme"
        style={{ background: "var(--bg-sidebar)" }}
      >
        {/* V7: below 1024px the app sidebar is a drawer; 701-1023px reach it here (CSS shows
            this button only there; phones have the bottom navigation). */}
        {!desktopFrame && (
          <button type="button" className="workspace-menu-button focus-hide icon-btn w-10 h-10 flex-shrink-0 items-center justify-center"
            onClick={openMenu} aria-label="Mở menu điều hướng" aria-expanded={menuOpen} aria-controls={menuControls}>
            <Icon name="Menu" size={20} aria-hidden="true" />
          </button>
        )}

        {/* Wordmark — a stamped seal + serif name. This IS the seal-stamp
            signature itself (Signature Contract §7) — stays --seal
            regardless of what --accent's general action/selection color is
            (forest, then blue); every other component only REFERENCES this
            motif, never duplicates its exact treatment.
            The Study library destination is a separate sibling link below;
            StudyToolsMenu remains the owner of contextual learning tools. */}
        <Link to="/app" aria-label="StudyMap — trang chủ"
          className="workspace-home-link focus-hide flex items-center justify-center lg:justify-start gap-2.5 w-10 h-10 lg:w-auto lg:h-10 flex-shrink-0 select-none">
          {/* V5-A: StudyMap mark (replaces the retired "M" seal). Below lg the
              wordmark is hidden, so this mark alone must read as StudyMap. */}
          <BrandMark size={30} />
          <span className="workspace-wordmark font-display font-semibold text-title tracking-tight text-text-primary hidden lg:block">
            Study<span className="text-seal">Map</span>
          </span>
        </Link>

        <Link to="/app/study" aria-label="Thư viện học tập" title="Thư viện học tập"
          className={`study-library-link focus-hide flex items-center justify-center gap-1.5 h-10 ${LIBRARY_BTN} rounded-[8px] border border-border text-small font-medium text-text-secondary hover:text-text-primary hover:bg-surface-elevated flex-shrink-0 transition-colors`}>
          <Icon name="BookOpen" size={16} />
          <span className={`study-library-link__label ${LIBRARY_LABEL}`}>Thư viện học tập</span>
        </Link>

        {/* Mode switch — Round 11 (mockup parity, explicit user decision):
            moved here from the now-deleted LessonHeader.jsx/WorkspaceContainer
            second row, merging the app's two persistent chrome rows (global
            header 56px + workspace toolbar 52px = 108px) into the ONE row
            the approved reference image shows. Same `workspaceMode`/
            `setWorkspaceMode` state this file already owned before this
            round (LessonHeader only ever received it as a prop) — no new
            state, no prop drilling added, just rendered one level up.
            Pill styling (filled accent when active) matches the reference
            image. V9.3: the row shows from 1600px only, five labelled tabs;
            below that the labelled "Chế độ học" select next to it takes over
            (CSS swaps them; one state). */}
        <nav role="tablist" aria-label="Chế độ Workspace"
          className="workspace-mode-switch relative flex items-center gap-1 p-1 rounded-full flex-shrink-0 mx-auto"
          style={{ background: "var(--bg-card)", border: "1px solid var(--border-color)" }}>
          {MODE_TABS.map((t) => {
            const active = workspaceMode === t.key;
            return (
              <button key={t.key} type="button" role="tab" aria-selected={active}
                onClick={() => { setWorkspaceMode(t.key); closeHeaderSurface(); }}
                title={t.label} aria-label={t.label}
                className="flex items-center justify-center gap-1.5 h-10 px-3 text-small rounded-full transition-colors shrink-0"
                style={{
                  background: active ? "var(--accent-cta)" : "transparent",
                  color: active ? "var(--on-primary)" : "var(--text-secondary)",
                  fontWeight: active ? 600 : 500,
                }}>
                <Icon name={t.icon} size={14} />
                <span className="workspace-mode-label">{t.label}</span>
              </button>
            );
          })}
        </nav>
        {/* V9.3: below 1600px the tab row becomes this labelled select (CSS shows one of the
            two). Same state as the tabs: changing it never sends anything. */}
        <span className="workspace-mode-select flex-shrink-0">
          <label htmlFor="workspace-mode-select" className="sr-only">Chế độ học</label>
          <select id="workspace-mode-select" data-mode-select value={workspaceMode} ref={modeSelectRef}
            aria-describedby={showModeHint ? "workspace-mode-hint-text" : undefined}
            onChange={(e) => { setWorkspaceMode(e.target.value); closeHeaderSurface(); if (modeHintOpen) dismissModeHint(); }}>
            {MODE_TABS.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
          </select>
          <Icon name="ChevronDown" size={14} aria-hidden="true" className="workspace-mode-select__chevron" />
          {/* No accessible name of its own: the select announces it through aria-describedby, and a
              name containing "Chế độ học" collided with the select's label (getByLabel). */}
          {showModeHint && (
            <div id="workspace-mode-hint" role="note" className="workspace-mode-hint">
              <p id="workspace-mode-hint-text">Đổi chế độ học ở ô này: Trò chuyện, Đọc nguồn, Sơ đồ tư duy, Tóm tắt, Ghi chú.</p>
              <button type="button" className="workspace-mode-hint__ok" onClick={() => dismissModeHint(true)}>Đã hiểu</button>
            </div>
          )}
        </span>

        {/* V9.3 P4b: the two side panels, named and with their state (docs/StudyMap-V9.3/06).
            "Nguồn" hides with the source panel in Focus Mode; "Dẫn chứng" stays, like a citation. */}
        <button type="button" data-panel-toggle="sources" onClick={toggleSources}
          aria-expanded={sourcesOpen} aria-controls={leftPanelUnmounted ? undefined : "workspace-sources"}
          aria-label="Nguồn" title="Nguồn"
          className={`workspace-panel-toggle focus-hide flex-shrink-0 inline-flex items-center justify-center gap-1.5 h-10 ${PANEL_BTN} rounded-[8px] border border-border text-small font-medium text-text-secondary hover:text-text-primary hover:bg-surface-elevated transition-colors`}>
          <Icon name="FolderOpen" size={16} aria-hidden="true" />
          <span className={PANEL_LABEL}>Nguồn</span>
        </button>
        <button type="button" data-panel-toggle="evidence" onClick={toggleEvidence}
          aria-expanded={evidenceOpen} aria-controls="workspace-evidence"
          aria-label="Dẫn chứng" title="Dẫn chứng"
          className={`workspace-panel-toggle flex-shrink-0 inline-flex items-center justify-center gap-1.5 h-10 ${PANEL_BTN} rounded-[8px] border border-border text-small font-medium text-text-secondary hover:text-text-primary hover:bg-surface-elevated transition-colors`}>
          <Icon name="Quote" size={16} aria-hidden="true" />
          <span className={PANEL_LABEL}>Dẫn chứng</span>
        </button>

        {/* V9.3 P4: the one control that stays with the mode switch in Focus Mode. */}
        <button type="button" data-focus-toggle onClick={focusMode ? exitFocus : enterFocus}
          aria-pressed={focusMode} aria-label={focusMode ? "Thoát tập trung" : "Tập trung"}
          title={focusMode ? "Thoát tập trung (Esc)" : "Tập trung"}
          className={`workspace-focus-toggle flex-shrink-0 inline-flex items-center justify-center gap-1.5 h-10 ${PANEL_BTN} rounded-[8px] border border-border text-small font-medium text-text-secondary hover:text-text-primary hover:bg-surface-elevated transition-colors`}>
          <Icon name={focusMode ? "X" : "Maximize"} size={16} aria-hidden="true" />
          <span className={PANEL_LABEL}>{focusMode ? "Thoát tập trung" : "Tập trung"}</span>
        </button>

        {/* Right actions */}
        <div className="workspace-header-actions focus-hide flex items-center gap-1 lg:gap-2 flex-shrink-0">
          {/* Mobile: one workspace-tools owner. Its menu also carries the actions
              that used to be separate phone buttons (source library, inspector). */}
          <div className="relative">
            <button type="button" ref={studyToolsTriggerRef} className="study-tools-trigger" aria-label="Mở công cụ học"
              onClick={() => setHeaderSurface((current) => current === "study-tools" ? null : "study-tools")}
              aria-haspopup="menu" aria-expanded={headerSurface === "study-tools"}>
              <span>Công cụ học</span><Icon name="ChevronDown" size={14} />
            </button>
            <StudyToolsMenu open={headerSurface === "study-tools"} onClose={closeHeaderSurface} onSelect={openStudyTool}
              triggerRef={studyToolsTriggerRef}
              extraActions={[
                // V7: phones have no header room for the menu button; Ôn tập, Thông báo and Cài đặt
                // (not in the bottom navigation) are reached through the sidebar drawer from here.
                ...(viewportWidth <= 700 ? [{ key: "nav", label: "Mở menu điều hướng", icon: "Menu", onSelect: openMenu }] : []),
                ...(viewportWidth <= 389 ? [{ key: "library", label: "Thư viện học tập", icon: "BookOpen", onSelect: () => navigate("/app/study") }] : []),
                // V9.3 P4b: the same two controls as the header buttons (which have no room at
                // <=559px), named alike and reporting whether their panel is open.
                { key: "sources", label: "Nguồn", icon: "FolderOpen", onSelect: toggleSources, checked: sourcesOpen },
                { key: "evidence", label: "Dẫn chứng", icon: "Quote", onSelect: toggleEvidence, checked: evidenceOpen },
                // V9.3 P4: phones enter Focus Mode here (the header has no room for a 40px
                // toggle at 375-390px); the visible exit button appears once it is on.
                { key: "focus", label: "Tập trung", icon: "Maximize", onSelect: enterFocus },
                // V7: from 1024px the app top bar carries the one theme button.
                ...(desktopFrame ? [] : [{
                  key: "theme",
                  label: isDark ? "Chuyển sang nền sáng" : "Chuyển sang nền tối",
                  icon: isDark ? "Sun" : "Moon",
                  onSelect: toggleTheme,
                }]),
              ]} />
          </div>
          {/* IA pass (round 5), nav-ownership: Inspector is the ONLY
              persistent owner of Evidence/AI Tutor/Timeline/Knowledge — the
              header's Feature-Pack-B/C/D icon buttons for Gia sư AI/Dòng
              thời gian/Kiến thức are REMOVED (they duplicated the Inspector's
              own `.inspector-tab` row, SidebarRight.jsx), not just demoted.
              This one button is the sole header-level "open the panel"
              affordance, generic rather than feature-specific — it opens
              whichever Inspector tab was last active (`rightView`), same as
              before, just relabeled since it's no longer one of several
              feature-specific buttons. On desktop the panel is already
              reachable via its own PanelSpine expand click when collapsed,
              so this stays mobile-only (a second desktop entry point would
              itself violate "one owner"). Hotkeys (Ctrl+/, Alt+T) still work
              — removing the visible button doesn't remove the shortcut. */}
          {/* UI/UX Polish Issue 2 — search's discoverable HOME is the Study
              Workspace now, not buried in Library. Same global CommandPalette
              as Ctrl+K (Issue 2 doesn't ask for a second search engine, just
              a visible entry point reachable from here). */}
          {/* V6 header (owner decision): ONE theme control. It carries the same name as the
              phone menu item ("Chuyển sang nền …"): the action, not the current state, so the
              two places read as one control. The keyboard-shortcut help moved into the
              account menu; the `?` key still opens it.
              V7: from 1024px that control is in the shared top bar (AppTopbar); below it, in the
              "Công cụ học" menu. The header no longer carries its own. */}

          <UsageChip />

          {/* Account: ảnh + tên + menu (hồ sơ · đổi mật khẩu · phím tắt · đăng xuất) */}
          {user && !desktopFrame && <AccountMenu user={user} onLogout={handleLogout} onShowShortcuts={() => setShortcutsOpen(true)} />}
        </div>
      </header>

      {/* ── BODY — kệ trái · trang giữa · lề phải ──
          Dưới 768px: hai cột thành ngăn kéo phủ lên nội dung (như cũ).
          Từ 768px: nới được bằng cách kéo, thu về gáy sách được, nhớ qua phiên. */}
      <div className="flex flex-1 min-h-0 overflow-hidden">

        {/* Nền mờ của ngăn kéo — chỉ tồn tại ở khổ hẹp. The desktop Mind Map
            overlay drawer deliberately does NOT get a backdrop: it floats
            over the canvas edge while leaving the canvas itself interactive
            (pan/zoom/select another node) -- a full-screen dim would turn a
            lightweight contextual panel into an unwanted modal. */}
        {(panel.drawer && (leftOpen || rightOpen)) && (
          <div
            className="fixed inset-0 bg-black/40 z-30 backdrop-blur-sm"
            onClick={() => { setLeftOpen(false); closeRightPanel(); }}
          />
        )}

        {/* Round 3 QA closure: expanding the tablet rail's full shelf used to
            push real grid width (panel.width.left, up to 420px) alongside
            whatever the right Inspector also had open (up to effectiveMax),
            squeezing the center chat column to as little as 26px at 768px
            (measured, Codex2). Fix: in the tablet band the expanded shelf is
            a floating overlay (position:fixed, same drawer treatment already
            proven for <768px), so it never contributes to the flex row's
            width math — center-pane width in this band is now simply
            viewport minus the 56px rail minus whatever the Inspector takes,
            never minus BOTH side panels' full expanded widths at once. Same
            backdrop/click-outside-to-close pattern as the existing mobile
            drawer below, extended to cover this state too. */}
        {tabletShelfOpen && (
          <div
            className="fixed inset-0 bg-black/40 z-30 backdrop-blur-sm"
            onClick={() => setTabletShelfOpen(false)}
          />
        )}

        {/* ── KỆ TRÁI — Thư mục nguồn ── (V9.3 P4: hidden, not unmounted, in Focus Mode) */}
        <div className="workspace-region focus-hide">
        {tabletSourceRail ? (
          <aside
            id="workspace-sources"
            className={
              !tabletShelfOpen
                ? "workspace-source-rail-shell shrink-0 bg-surface-sidebar overflow-hidden"
                // No overflow-hidden here: the resize handle below straddles
                // this aside's right edge (same negative-margin technique
                // PanelDivider already uses on desktop) and would otherwise
                // be clipped.
                : `workspace-source-rail-overlay fixed top-[var(--ws-top,56px)] left-[var(--ws-left,0px)] h-[calc(var(--app-height,100dvh)-var(--ws-top,56px))] z-40
                   bg-surface-sidebar border-r border-border shadow-card-hover`
            }
            style={{ width: !tabletShelfOpen ? 56 : panel.width.left }}
            data-source-layout={!tabletShelfOpen ? "rail" : "shelf"}
          >
            <SidebarLeft
              selectedSources={selectedSources}
              setSelectedSources={setSelectedSources}
              onSourcesChange={setSources}
              onSourcesSettled={onSourcesSettled}
              initialSources={sources}
              onClose={() => setTabletShelfOpen((open) => !open)}
              onTransientSurfaceOpen={closeHeaderSurface}
              collapsible
              railMode={!tabletShelfOpen}
              onUploadReady={registerUploadTrigger}
            />
            {/* Resize handle for the expanded overlay only — reuses the same
                PanelDivider/usePanelLayout drag+keyboard contract as the
                desktop case below (startDrag/nudgeWidth/resetWidth,
                panel.width.left, PANELS.left.min/max), just repositioned:
                absolutely positioned against this `fixed` aside's own edge
                instead of sitting in the flex row, so it resizes ONLY the
                overlay and never touches the row's width calculation. */}
            {tabletShelfOpen && (
              <div className="tablet-shelf-resize-handle">
                <PanelDivider
                  side="left"
                  label={PANELS.left.label}
                  width={panel.width.left}
                  min={PANELS.left.min}
                  max={PANELS.left.max}
                  active={panel.dragging === "left"}
                  onDrag={(e) => panel.startDrag("left", e)}
                  onNudge={(d) => panel.nudgeWidth("left", d)}
                  onReset={() => panel.resetWidth("left")}
                />
              </div>
            )}
          </aside>
        ) : !panel.drawer && panel.collapsed.left ? (
          <PanelSpine
            side="left"
            label={PANELS.left.label}
            count={sources.length}
            onExpand={() => panel.setCollapsedFor("left", false)}
          />
        ) : (
          <>
            <aside
              // A closed mobile drawer is only translated off-screen: without `inert` its
              // controls stay in the Tab order and in the accessibility tree while invisible.
              ref={leftAsideRef}
              id="workspace-sources"
              aria-hidden={leftSurfaceHidden ? true : undefined}
              inert={leftSurfaceHidden ? true : undefined}
              className={
                panel.drawer
                  ? `fixed top-[var(--ws-top,56px)] left-0 h-[calc(var(--app-height,100dvh)-var(--ws-top,56px))] z-40 w-[252px] shrink-0
                     bg-surface-sidebar border-r border-border
                     transition-transform duration-200 ease-in-out
                     ${leftOpen ? "translate-x-0" : "-translate-x-full"}`
                  // Không kẻ border ở đây: PanelDivider bên cạnh CHÍNH LÀ đường kẻ.
                  // Giữ cả hai sẽ thành đường đôi 2px.
                  : "shrink-0 bg-surface-sidebar overflow-hidden"
              }
              style={panel.drawer ? undefined : { width: panel.width.left }}
            >
              <SidebarLeft
                selectedSources={selectedSources}
                setSelectedSources={setSelectedSources}
                onSourcesChange={setSources}
                onSourcesSettled={onSourcesSettled}
                initialSources={sources}
                onClose={() => (panel.drawer ? setLeftOpen(false) : panel.setCollapsedFor("left", true))}
                onTransientSurfaceOpen={closeHeaderSurface}
                collapsible={!panel.drawer}
                onUploadReady={registerUploadTrigger}
              />
            </aside>
            {!panel.drawer && (
              <PanelDivider
                side="left"
                label={PANELS.left.label}
                width={panel.width.left}
                min={PANELS.left.min}
                max={PANELS.left.max}
                active={panel.dragging === "left"}
                onDrag={(e) => panel.startDrag("left", e)}
                onNudge={(d) => panel.nudgeWidth("left", d)}
                onReset={() => panel.resetWidth("left")}
              />
            )}
          </>
        )}
        </div>

        {/* ── TRANG GIỮA — Workspace: Chat ⇄ MindMap ⇄ Summary ── */}
        <main id="main-content" tabIndex={-1} className="flex flex-1 flex-col min-w-0 min-h-0">
          <WorkspaceContainer
            mode={workspaceMode}
            onMindmapAction={onMindmapAction}
            onSummaryAction={onSummaryAction}
            chatProps={{
              selectedSources, sources, sourcesState, onEvidence: setEvidence, highlight, onHighlight,
              onOpenLeft: () => (panel.drawer ? openLeft() : panel.setCollapsedFor("left", false)),
              onOpenEvidence: () => {
                setRightView("evidence");
                if (panel.drawer) openRight();
                else setRightCollapsed(false);
              },
              evidenceCount: evidence?.sources?.length || 0,
              isLeftVisible: tabletSourceRail || (!panel.drawer && !panel.collapsed.left),
              askAboutDraft,
              onOpenReaderCitation,
              hasSummary: Boolean(summaryData), onOpenSummary: onSwitchToSummary,
              onUploadDocument: triggerUpload,
              onPickSource: pickSource,
            }}
            // `sources` (MainLayout's own state, populated only once SidebarLeft
            // reports its fetch via `onSourcesChange`) can briefly/artificially lag
            // behind `selectedSources` (e.g. a test that drives selection directly,
            // or a `?source=` deep link resolving before the library fetch lands)
            // -- a real selection is itself proof the library isn't empty, so
            // either signal being non-empty is enough.
            hasAnyDocuments={sourcesState !== "ready" || sources.length > 0 || selectedSources.length > 0}
            onUploadDocument={triggerUpload}
            mindmapData={mindmapData}
            mindmapInitialLoading={libraries.mindMapInitialLoading}
            mindmapLoadError={libraries.mindMapLoadError}
            mindmapCreating={libraries.mindMapActions?.creating || libraries.mindMapActions?.createPending}
            mindmapJobLabel={libraries.mindMapActions?.createPending ? "Đang kiểm tra tính năng…" : libraries.mindMapActions?.jobLabel}
            mindmapJobProgress={libraries.mindMapActions?.jobProgress}
            mindmapJobError={libraries.mindMapActions?.jobError}
            onRetryMindmap={libraries.mindMapActions?.onRetry}
            summaryData={summaryData}
            summaryLibrary={summaryLibrary}
            summaryListLoading={libraries.summaryInitialLoading}
            onSummaryContextChange={setSummaryContext}
            readerCitation={readerCitation}
            notesProps={{ active: workspaceMode === "notes", userId: user?.id ?? null, selectedSources, handoff: noteHandoff, onHandoffDone: onNoteHandoffDone }}
            onReaderNote={onReaderNote}
            controller={mindMapController}
          />
        </main>

        {/* ── LỀ PHẢI — Bằng chứng và bản tạo ra ──
            Two independent same-day fixes for the same underlying rule
            ("a component that owns background data/generation logic must
            stay mounted regardless of whether its own visual surface is
            shown"), reconciled here:
            2026-09-21 (this branch): the Mind Map overlay's first draft only
            rendered <ContextInspector> (SidebarRight -- owner of
            fetchMindMaps/fetchSummaries/generation-polling/the library's
            onSelect handling) when `rightOpen` was true. Since `rightOpen`
            starts false, SidebarRight never mounted in Mind Map mode until a
            node was selected -- and nothing could ever select a node,
            because the library's own map-select handler lives inside the
            very component that hadn't mounted. Confirmed live via a
            `git stash` A/B test. Fixed by keeping the overlay's <aside>
            always mounted, hiding it via opacity/visibility/pointer-events
            instead of conditional JSX.
            2026-09-24 (main, independently): the desktop collapsed-rail case
            had the identical bug for a different visual state -- on a fresh
            session the right panel starts collapsed, so the old
            `panel.collapsed.right ? <PanelSpine/> : <aside>...</aside>`
            ternary never mounted the aside at all, and the mind map/summary
            catalog stayed permanently empty. Confirmed live: zero network
            calls to /mindmaps until the panel was expanded once. Fixed the
            same way -- PanelSpine renders ALONGSIDE the aside (not instead
            of it), aside hidden via width:0 when collapsed.
            Combined: the aside is now unconditionally mounted whenever
            `rightSurfaceVisible`, for all three visual states (Mind Map
            overlay, collapsed rail, mobile drawer) -- only className/style
            vary per state, never JSX presence. */}
        {!rightSurfaceVisible ? null : (
          <>
            {!mindmapToolOverlay && !panel.drawer && rightCollapsed && (
              <div className="workspace-region focus-hide"><PanelSpine
                side="right"
                label={PANELS.right.label}
                count={evidence?.sources?.length || 0}
                onExpand={() => setRightCollapsed(false)}
              /></div>
            )}
            {!panel.drawer && !rightCollapsed && !mindmapToolOverlay && (
              <div className="workspace-region focus-hide"><PanelDivider
                side="right"
                label={PANELS.right.label}
                width={panel.width.right}
                min={PANELS.right.min}
                max={PANELS.right.max}
                active={panel.dragging === "right"}
                onDrag={(e) => panel.startDrag("right", e)}
                onNudge={(d) => panel.nudgeWidth("right", d)}
                onReset={() => panel.resetWidth("right")}
              /></div>
            )}
            <aside
              // Hidden states (closed overlay, closed mobile sheet, collapsed desktop column) keep
              // this subtree mounted. `pointer-events` and `aria-hidden` do not stop Tab; `inert` does.
              ref={rightAsideRef}
              id="workspace-evidence"
              aria-hidden={rightSurfaceHidden ? true : undefined}
              inert={rightSurfaceHidden ? true : undefined}
              className={
                mindmapToolOverlay
                  ? "mindmap-tools-overlay fixed top-[var(--ws-top,56px)] right-3 bottom-3 z-40 w-[340px] bg-surface-sidebar border border-border rounded-[12px] shadow-card-hover overflow-hidden transition-opacity duration-150"
                  : panel.drawer
                  // Gia sư AI trên mobile là bottom sheet (đúng yêu cầu Step 1),
                  // Bằng chứng vẫn là ngăn kéo trượt từ cạnh phải như cũ — cùng
                  // `rightOpen`/nền mờ, chỉ đổi hướng trượt theo `rightView`.
                  ? `context-inspector-shell fixed inset-x-0 bottom-0 max-h-[82vh] z-40 shrink-0
                     bg-surface-sidebar border-t border-border rounded-t-[16px]
                     transition-transform duration-200 ease-in-out
                     ${rightOpen ? "translate-y-0" : "translate-y-full"}`
                  : "context-inspector-shell shrink-0 bg-surface-sidebar overflow-hidden"
              }
              style={
                mindmapToolOverlay
                  ? (rightOpen ? undefined : { opacity: 0, pointerEvents: "none", visibility: "hidden" })
                  : !panel.drawer
                  ? (rightCollapsed
                      ? { width: 0, minWidth: 0, padding: 0, border: "none", pointerEvents: "none" }
                      : { width: panel.width.right, minWidth: PANELS.right.min })
                  : undefined
              }
            >
              <div className="h-full">
                <ContextInspector
                  mode={workspaceMode}
                  sources={sources}
                  selectedSources={selectedSources}
                  evidence={evidence}
                  highlight={highlight}
                  onHighlight={onHighlight}
                  onClose={closeRightPanel}
                  onGuidedClose={restoreAfterGuidedClose}
                  onAskAbout={onAskAbout}
                  onOpenSource={onInspectorOpenSource}
                  collapsible={!panel.drawer && !mindmapToolOverlay}
                  rightView={rightView}
                  onRightViewChange={setRightView}
                  artifactRequest={artifactRequest}
                  askDirect={askDirect}
                  openArtifact={openArtifact}
                  tutorMemory={tutorMemory}
                  onMindmapDataChange={setMindmapData}
                  onSummaryDataChange={setSummaryData}
                  onMindmapLibraryChange={updateMindmapLibrary}
                  onSummaryLibraryChange={updateSummaryLibrary}
                  onSwitchToChat={onSwitchToChat}
                  mindMapController={mindMapController}
                  mindMapContext={inspectorProps}
                  summaryData={summaryData ? { ...summaryData, context: summaryContext } : null}
                  onJumpToMindMapNode={onJumpToMindMapNode}
                />
              </div>
            </aside>
          </>
        )}
      </div>

      {/* V9.3 P1b: same bottom nav as the study pages at <=700px; MainLayout only renders at /app. */}
      <div className="workspace-region focus-hide"><AppNavBar pathname="/app" inflow /></div>

      {/* ── TOAST STACK ── */}
      <Toaster />

      {/* Feature Pack C — Discoverability (mục 7): "?" hoặc lệnh "Phím tắt"
          trong Command Palette đều mở đúng overlay này. */}
      <ShortcutsOverlay open={shortcutsOpen} onClose={() => setShortcutsOpen(false)} />
    </div>
    )}
    </AppFrame>
  );
}
