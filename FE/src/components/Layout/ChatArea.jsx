import { useState, useEffect, useRef, useMemo, useCallback, createContext, useContext } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkBreaks from "remark-breaks";
import { apiFetch, apiUrl, clearConversationContext, deleteConversation, resumeQuery, _appError, isNotFoundOrForbiddenError, isUnauthorizedError, getUserFriendlyApiError } from "../../utils/api";
import { newConversationId } from "../../utils/conversation";
import { cancelJob } from "../../utils/studyApi";
import { pollQueryStatus, shouldPollFallback } from "../../utils/queryPolling";
import { streamSse } from "../../utils/sseStream";
import { getToken } from "../../auth/tokenStore";
import OperationUsage from "./OperationUsage";
import { createPreviewThrottle } from "../../utils/streamPreview";
import { shouldFocusComposer, shouldRefocusComposer, shouldFocusOnSlash } from "../../utils/chatFocus";
import { Icon } from "../ui/Icon";
import DestructiveConfirmDialog from "../ui/DestructiveConfirmDialog";
import { PROSE } from "../ui/Markdown";
import { useStudyContext } from "../../study/useStudyContext";
import { nodeLabel, processCitations, parseCiteHref, normStem, citeKey } from "../../utils/evidence";
import { pickImageFromClipboard, downscaleImage, transcribeImage, getVisionStatus, buildQuestionWithImage, IMAGE_TYPES } from "../../utils/chatImage";
import { QUERY_SSE_ERR_FALLBACK, checkedAnswerCitations, ensureErrMsg, hasEvidencePublication, pickQueryDisplayText, sseErrorToMessage } from "../../utils/queryText";

// ── Quick question chips (fill the composer; functional, not decorative) ──
// Generic fallback — used only when no source is selected yet (nothing to name).
const SUGGESTIONS_GENERIC = [
  "Các ý chính của tài liệu là gì?",
  "Tóm tắt nội dung chính.",
  "Giải thích khái niệm quan trọng nhất.",
];

// Product Experience Redesign, Question stage — JTBD + Priming (Growth.Design):
// a chip that already names the real selected document primes "ask about THIS"
// instead of a generic prompt the user has to mentally re-target. Real filenames
// only — never fabricated titles, honest per Hallmark's no-invented-content rule.
function buildSuggestions(selectedSources, sources) {
  const stems = Array.isArray(selectedSources) ? selectedSources : [];
  if (!stems.length) return SUGGESTIONS_GENERIC;
  const names = stems
    .map((stem) => sources.find((s) => (s.video_stem || s.video) === stem)?.filename)
    .filter(Boolean)
    // "Tóm tắt Kinh tế vi mô.pdf." read as a file operation and made every chip longer than
    // the composer; the learner names a document by its title, not its extension.
    .map((name) => String(name).replace(/\.(pdf|docx?|pptx?|xlsx?|odt|odp|rtf|txt|md|epub|mobi|fb2|xps|html?|csv|json|png|jpe?g|gif|bmp)$/i, ""));
  if (!names.length) return SUGGESTIONS_GENERIC;
  const label = names.length > 1 ? `${names.length} tài liệu đã chọn` : names[0];
  return [
    `Tóm tắt ${label}.`,
    `Ý chính của ${label} là gì?`,
    `Khái niệm nào trong ${label} khó hiểu nhất?`,
  ];
}

// ── Markdown components for the answer prose ──────────
// Frontend V3 (Reading Experience, §1) — built on the shared PROSE base
// (ui/Markdown.jsx) instead of a near-duplicate set of p/ul/ol/blockquote/
// table renderers. This is a real, cited fix, not a style refresh: PROSE's
// own comments document that ChatArea's old blockquote carried a decorative
// `italic` on the whole block — exactly the "generic AI redesign" tell
// Sprint G already found and removed from every OTHER prose surface
// (SummaryPane). Only `a` genuinely needs to differ here (citation chips,
// [n](#cite:stem:chunkId)); everything else now renders through the same
// path the rest of the app already uses ("một đường render").
// Feature Pack A (Research Timeline) — `onEvidenceOpen` fires ONLY from a
// deliberate click/keypress, never from hover. Hover already drives
// `onHighlight` (transient, no record kept); logging that too would flood
// the timeline with every citation the cursor happened to pass over, not
// what the user actually opened (reviewed and agreed: evidence logs on
// click only).
// CITE-1: the highlighted citation reaches the chips through context. When `highlight` was an
// input of makeMdComponents, every hover built a new `a` component, ReactMarkdown remounted every
// chip, and a click whose mousedown and mouseup straddled that commit was lost.
const CiteHighlightContext = createContext(null);

function CiteChip({ cite, onHighlight, onEvidenceOpen, children }) {
  const highlight = useContext(CiteHighlightContext);
  const active = highlight && normStem(highlight.stem) === normStem(cite.stem) && String(highlight.chunkId) === String(cite.chunkId);
  const open = () => { onHighlight?.(cite); onEvidenceOpen?.(cite); };
  return (
    <span
      className={`cite-chip chat-cite ${active ? "cite-chip--active" : ""}`}
      role="button"
      tabIndex={0}
      aria-label={`Nguồn ${String(children)}: mở đoạn trích`}
      title={`Nguồn: ${cite.stem} · đoạn ${cite.chunkId}`}
      onMouseEnter={() => onHighlight?.(cite)}
      onMouseLeave={() => onHighlight?.(null)}
      onClick={open}
      onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } }}
    >
      {children}
    </span>
  );
}

function makeMdComponents({ onHighlight, onEvidenceOpen }) {
  return {
    ...PROSE,
    a: ({ node, href, children, ...props }) => {
      void node; // ReactMarkdown AST metadata must not reach the DOM anchor.
      const cite = parseCiteHref(href);
      if (cite) return <CiteChip cite={cite} onHighlight={onHighlight} onEvidenceOpen={onEvidenceOpen}>{children}</CiteChip>;
      return <a href={href} target="_blank" rel="noreferrer" className="text-accent underline underline-offset-2" {...props}>{children}</a>;
    },
  };
}

// ── Answer block (memo-light): runs citation pass once per content ──
// `dropCap` — the editorial opening-paragraph flourish (MdProse's own rule,
// reused via the same `.prose-drop-cap` class it defines in index.css).
// Applied to the FIRST answer of a session only, per that rule's own
// constraint ("use on ONE reading surface's first block, never repeated") —
// wired at the call site below, not decided in here.
function AnswerProse({ content, mdComponents, highlight = null, dropCap = false }) {
  const { md } = useMemo(() => processCitations(content), [content]);
  return (
    <div className={dropCap ? "font-display prose-drop-cap" : "font-display"}>
      <CiteHighlightContext.Provider value={highlight}>
        <ReactMarkdown remarkPlugins={[remarkGfm, remarkBreaks]} components={mdComponents}>{md}</ReactMarkdown>
      </CiteHighlightContext.Provider>
    </div>
  );
}

// Strict publication text never runs through processCitations or ReactMarkdown.
function CheckedAnswerProse({ content, citations, highlight, onHighlight, onEvidenceOpen }) {
  return (
    <div className="font-display">
      <div className="whitespace-pre-wrap">{content}</div>
      {citations.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1" aria-label="Nguồn của câu trả lời">
          <CiteHighlightContext.Provider value={highlight}>
            {citations.map((cite, index) => (
              <CiteChip key={citeKey(cite.stem, cite.chunkId)} cite={cite}
                onHighlight={onHighlight} onEvidenceOpen={onEvidenceOpen}>{index + 1}</CiteChip>
            ))}
          </CiteHighlightContext.Provider>
        </div>
      )}
    </div>
  );
}

export default function ChatArea({
  selectedSources, sources = [], sourcesState = "ready", onPickSource, onEvidence, highlight, onHighlight, onOpenLeft, onOpenEvidence, evidenceCount = 0, askAboutDraft,
  onOpenReaderCitation,
  // Feature Pack B (Cross Navigation) — Chat -> Summary. `hasSummary` gates a
  // real link, never a dead one; `onOpenSummary` reuses MainLayout's existing
  // workspaceMode switch (same shape as the pre-existing `onSwitchToChat`).
  hasSummary = false, onOpenSummary,
  isLeftVisible = true,
  // W1-4: upload trigger for the "no documents at all" empty state, reused
  // from SidebarLeft via MainLayout's `uploadTriggerRef` (no duplicate
  // upload POST logic here).
  onUploadDocument,
}) {
  // Feature Pack A (Research Timeline) — ChatArea never touched Study Context
  // before this; it's the one surface where the user's two most-timeline-
  // worthy actions (ask a question, open a citation) actually happen.
  const { selectQuestion, selectEvidence } = useStudyContext();
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [sessionId, setSessionId] = useState(() => newConversationId());
  // Conversation controls: kebab menu, a transient notice, and whether the AI is
  // currently using prior turns as context (hidden right after Clear context).
  const [menuOpen, setMenuOpen] = useState(false);
  // Round 7 — xác nhận xoá lịch sử giờ đi qua hộp chung thay vì window.confirm.
  const [xacNhanXoaLichSu, setXacNhanXoaLichSu] = useState(false);
  const menuTriggerRef = useRef(null);
  const traFocusSauHuyXoaRef = useRef(false);
  const [notice, setNotice] = useState("");
  const [contextCleared, setContextCleared] = useState(false);
  // Round 12 (compact context row) — conversation title lives only on this
  // client (no rename endpoint exists); a real, editable local label is
  // honest here since nothing claims it's synced anywhere. Replaces the old
  // always-"Sửa"/"Chọn tài liệu" blue goal banner (removed this round — the
  // new row below is the one visible "Chọn nguồn" action, per the approved
  // reference image).
  const [title, setTitle] = useState("Cuộc trò chuyện mới");
  const [titleEditing, setTitleEditing] = useState(false);
  const [titleDraft, setTitleDraft] = useState(title);
  const titleInputRef = useRef(null);
  const [jobProgress, setJobProgress] = useState(0);
  const [seenNodes, setSeenNodes] = useState([]);
  const [streamingPreview, setStreamingPreview] = useState("");
  const [pendingReview, setPendingReview] = useState(null);
  const [reviewSubmitting, setReviewSubmitting] = useState(false);
  // Ảnh dán vào khung gõ. Sống đúng một lượt gửi: đọc xong chữ là bỏ, không lưu.
  const [attachedImage, setAttachedImage] = useState(null);   // {file, previewUrl}
  const [transcribing, setTranscribing] = useState(false);
  const [visionReady, setVisionReady] = useState(false);
  // Chữ gợi ý trong ô nhập không đổi được bằng CSS, mà câu dài thì xuống dòng
  // rồi bị ô cao 46px xén mất. Nghe matchMedia thay vì đo lại mỗi lần cuộn.
  const [roomy, setRoomy] = useState(
    () => typeof window === "undefined" || window.matchMedia("(min-width: 640px)").matches
  );
  const imageInputRef = useRef(null);
  const messagesEndRef = useRef(null);
  const textareaRef = useRef(null);
  const abortControllerRef = useRef(null);
  const cancelledRef = useRef(false);
  // Identity of the current send. `cancelledRef` alone is one shared flag: cancelling attempt A
  // set it, starting attempt B cleared it, and A's late stream/poll/catch/finally then read
  // "not cancelled" and published into B (an error bubble, or `loading = false` while B ran).
  // Cancel, unmount and every new send bump this, so an older attempt can never become current.
  const attemptRef = useRef(0);
  const sendSubmittingRef = useRef(false);
  const reviewSubmittingRef = useRef(false);
  const eventSourceRef = useRef(null);
  const streamAccRef = useRef("");
  // Token gom trong streamAccRef; state chỉ flush qua throttle (tránh ReactMarkdown
  // re-parse toàn bộ text mỗi token — xem utils/streamPreview.js).
  const previewThrottleRef = useRef(null);

  // Feature Pack B — was a hand-rolled `${normStem(stem)}::${chunkId}`
  // template literal, duplicating `citeKey` (utils/evidence.js), which
  // already exists and is already this app's one canonical id shape for a
  // citation (used internally by `processCitations`). Now the actual same
  // function, not a second formula that happened to produce the same string
  // — SidebarRight's evidence-frame click (same pack) uses the same import.
  // CITE-1: the Markdown components must keep their identity while the chat changes, or every
  // chip remounts and a click straddling that commit is lost. The handler reads the current
  // messages and callbacks through a ref, so `handleEvidenceOpen` itself never changes.
  const evidenceOpenRef = useRef(null);
  evidenceOpenRef.current = (cite) => {
    selectEvidence(citeKey(cite.stem, cite.chunkId), {
      source: "chat", label: `${cite.stem} · đoạn ${cite.chunkId}`,
    });
    const matching = [...messages].reverse()
      .flatMap((message) => message?.evidence?.chunks || [])
      .find((chunk) => normStem(chunk?.stem) === normStem(cite.stem)
        && String(chunk?.chunk_id) === String(cite.chunkId));
    onOpenReaderCitation?.({
      kind: "chat",
      stem: cite.stem,
      id: cite.chunkId,
      text: matching?.snippet || matching?.text || "",
    });
  };
  const handleEvidenceOpen = useCallback((cite) => evidenceOpenRef.current(cite), []);
  const mdComponents = useMemo(
    () => makeMdComponents({ onHighlight, onEvidenceOpen: handleEvidenceOpen }),
    [onHighlight, handleEvidenceOpen],
  );
  const suggestions = useMemo(() => buildSuggestions(selectedSources, sources), [selectedSources, sources]);
  // Start screen: documents that can be asked right now, offered as direct picks (first four).
  const queryableSources = useMemo(() => sources.filter((s) => s?.can_query === true), [sources]);
  const pickableSources = queryableSources.slice(0, 4);
  const moreSourcesCount = queryableSources.length - pickableSources.length;
  // A selection counts only when at least one selected key is a document that can be asked.
  // A `?source=` deep link (or a stale stored key) is not proof: until the list confirms it, the
  // start screen must not say "answers come from the selected document" and offer questions.
  const hasAskableSelection = useMemo(() => {
    const keys = new Set(queryableSources.map((s) => s.video_stem || s.video));
    return (Array.isArray(selectedSources) ? selectedSources : []).some((k) => keys.has(typeof k === "string" ? k : k?.name || k?.id));
  }, [queryableSources, selectedSources]);
  const hasUnconfirmedSelection = (selectedSources?.length || 0) > 0 && !hasAskableSelection;
  // Picking a document replaces the list it was picked from; move focus to the first question
  // so a keyboard or screen-reader user is not dropped on <body>.
  const chatStartRef = useRef(null);
  const focusQuestionsRef = useRef(false);
  const pickFromStart = (key) => { focusQuestionsRef.current = true; onPickSource?.(key); };
  useEffect(() => {
    if (!focusQuestionsRef.current || !hasAskableSelection) return;
    focusQuestionsRef.current = false;
    chatStartRef.current?.querySelector(".chat-start__row")?.focus();
  }, [hasAskableSelection]);
  // Structural refactor (Learning Canvas goal banner) — real readiness count,
  // same can_query/status data SidebarLeft's own badges already read, not an
  // invented multi-step "goal" flow. Shared, tested pure fn — see
  // utils/workspaceReadiness.js (LessonHeader/WorkspaceContainer use the
  // same one, was duplicated inline in both places before).
  const startEditTitle = useCallback(() => {
    setTitleDraft(title);
    setTitleEditing(true);
  }, [title]);
  const commitTitle = useCallback(() => {
    const t = titleDraft.trim();
    setTitle(t || "Cuộc trò chuyện mới");
    setTitleEditing(false);
  }, [titleDraft]);
  useEffect(() => {
    if (titleEditing) titleInputRef.current?.focus();
  }, [titleEditing]);
  // Feature epic M1 (Multi-Document Intelligence, mục 2) — names the real
  // contributing documents for a small set, same stem->filename resolution
  // `buildSuggestions` above already uses (not a second lookup convention).
  // Falls back to the raw stem when no matching source is found (never
  // fabricates a name), and to a plain count once there are too many to
  // read as a label — same threshold SummaryPane/KnowledgeInspector use.
  const sourcesLabel = useCallback((stems) => {
    const list = Array.isArray(stems) ? stems : [];
    if (!list.length) return "";
    const nameOf = (stem) => sources.find((s) => (s.video_stem || s.video) === stem)?.filename || stem;
    if (list.length <= 4) return list.length === 1 ? nameOf(list[0]) : list.map(nameOf).join(" · ");
    return `${list.length} nguồn`;
  }, [sources]);
  // First assistant answer only — the drop-cap is an "a reading surface begins
  // here" signal (MdProse's own rule), not a per-turn decoration.
  const firstAssistantIdx = useMemo(() => messages.findIndex((m) => m.role === "ai"), [messages]);

  // Stop any in-flight SSE stream / status-polling loop when the component unmounts
  // (cancelledRef is what pollQueryStatus checks each iteration).
  useEffect(() => () => {
    cancelledRef.current = true;
    attemptRef.current += 1;
    try { eventSourceRef.current?.close(); } catch { /* already closed */ }
  }, []);

  const QUERY_TIMEOUT_MS = (() => {
    const raw = import.meta.env.VITE_QUERY_TIMEOUT_MS;
    const n = Number(raw);
    if (!Number.isFinite(n) || n <= 0) return 10 * 60 * 1000;
    return Math.max(30_000, Math.min(60 * 60 * 1000, Math.floor(n)));
  })();

  // ── SSE streaming (logic unchanged; + node trace) ───
  const streamQueryJob = (jobId, { timeoutMs = QUERY_TIMEOUT_MS, isStale = () => false } = {}) =>
    new Promise((resolve, reject) => {
      const start = Date.now();
      streamAccRef.current = "";
      setStreamingPreview("");
      previewThrottleRef.current?.cancel();
      const throttle = createPreviewThrottle(() => setStreamingPreview(streamAccRef.current));
      previewThrottleRef.current = throttle;
      if (eventSourceRef.current) { try { eventSourceRef.current.close(); } catch { /* already closed */ } }

      // `fetch` + ReadableStream thay cho `EventSource`: EventSource không gửi được
      // header nên không đính được Bearer, và /query-stream gọi _require_app_user()
      // ngay dòng đầu — mọi kết nối đều 401 rồi tụt về polling, mất sạch token chảy
      // dần. `abort()` đóng vai trò `es.close()` cũ, nên ref vẫn giữ hình dạng đó.
      const ctrl = new AbortController();
      const es = { close: () => ctrl.abort() };
      eventSourceRef.current = es;

      // The buffer and the preview are shared by all attempts; only the current one may clear them.
      const clearShared = () => { if (!isStale()) { streamAccRef.current = ""; setStreamingPreview(""); } };

      const tick = setInterval(() => {
        if (cancelledRef.current || isStale()) { clearInterval(tick); try { es.close(); } catch { /* already closed */ } reject(new Error("CANCELLED")); }
        if (Date.now() - start > timeoutMs) {
          clearInterval(tick); try { es.close(); } catch { /* already closed */ }
          reject(new Error(`Quá thời gian chờ phản hồi (~${Math.round(timeoutMs / 1000)}s). Vui lòng thử lại.`));
        }
      }, 500);

      const onMessage = (raw) => {
        try {
          // A frame from a stream that is no longer the current attempt must not touch the
          // shared buffer, preview, progress or node trace: they belong to the newer attempt.
          if (isStale()) return;
          const d = JSON.parse(raw);
          if (d.type === "token" && d.content) { streamAccRef.current += d.content; throttle.schedule(); }
          const isStatus = d.type === "status" || d.type == null;
          if (isStatus) {
            if (typeof d.progress === "number") setJobProgress(Math.max(0, Math.min(100, d.progress)));
            if (d.current_node) {
              const k = String(d.current_node);
              setSeenNodes((prev) => (prev[prev.length - 1] === k || prev.includes(k) ? prev : [...prev, k]));
            }
            if (d.status === "done") {
              clearInterval(tick); try { es.close(); } catch { /* already closed */ }
              throttle.cancel();
              const streamed = streamAccRef.current; streamAccRef.current = ""; setStreamingPreview("");
              resolve({ result: d.result, streamed });
            } else if (d.status === "interrupted" && d?.result?.payload?.review?.type === "review") {
              clearInterval(tick); try { es.close(); } catch { /* already closed */ }
              throttle.cancel();
              clearShared();
              resolve({ result: d.result, streamed: "", interrupted: true });
            } else if (d.status === "error") {
              clearInterval(tick); try { es.close(); } catch { /* already closed */ }
              throttle.cancel();
              clearShared();
              const HARD = "Loi query SSE (status=error). Xem log server.";
              let msg = HARD;
              try { msg = ensureErrMsg(sseErrorToMessage(d.error), HARD); } catch { msg = HARD; }
              reject(new Error(String(msg || "").trim() || HARD));
            }
          }
        } catch { /* malformed SSE frame: ignore and continue */ }
      };

      const token = getToken();
      streamSse(apiUrl(`/query-stream/${encodeURIComponent(jobId)}`), {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        signal: ctrl.signal,
        onEvent: onMessage,
      })
        .then(() => {
          // Luồng đóng mà chưa có khung status nào chốt job: coi như mất kết nối để
          // handleSend còn dùng lại đường polling, đúng như hành vi onerror cũ.
          clearInterval(tick);
          throttle.cancel();
          clearShared();
          const e = new Error("Luồng realtime kết thúc sớm. Vui lòng thử lại.");
          e.sseConnectionLost = true;
          reject(e);
        })
        .catch((err) => {
          clearInterval(tick);
          throttle.cancel();
          clearShared();
          if (isStale() || cancelledRef.current || err?.name === "AbortError") {
            reject(new Error("CANCELLED"));
            return;
          }
          const e = new Error("Mất kết nối realtime (SSE). Vui lòng thử lại.");
          e.sseConnectionLost = true;
          e.cause = err;
          reject(e);
        });
    });

  const stemBaseLoose = (s) => String(s || "").trim().toLowerCase().replace(/_\d{8}_\d{6}$/, "");
  const hasIndexReadySources =
    selectedSources?.length > 0 &&
    sources.some((src) => {
      if (src.status !== "index_ready") return false;
      const key = src.video_stem || src.video;
      if (!selectedSources.includes(key)) return false;
      const b = stemBaseLoose(key);
      return !sources.some((o) => o.status === "ready" && (stemBaseLoose(o.video_stem || o.video) === b || (o.video_stem || o.video) === key));
    });

  const jobIdRef = useRef(null);

  const resetJobState = () => { setJobProgress(0); setSeenNodes([]); previewThrottleRef.current?.cancel(); setStreamingPreview(""); streamAccRef.current = ""; };

  // Huỷ ở đây là huỷ PHÍA MÁY BẠN, không phải phía máy chủ: BE chưa có route huỷ cho
  // job `query` (`_CANCELLABLE_JOB_TYPES` không có "query", và query_graph không gọi
  // `is_cancel_requested` ở đâu cả). Job vẫn chạy tới xong và vẫn giữ slot LLM duy
  // nhất. Nói "Đã huỷ truy vấn" là hứa một việc không xảy ra — người dùng bấm Huỷ rồi
  // hỏi câu mới và không hiểu vì sao phải chờ lâu.
  //
  // `prev.slice(0, -1)` cũng phải đi: lúc gửi chỉ tin nhắn NGƯỜI DÙNG được đẩy vào
  // (không có bong bóng AI giữ chỗ), nên nó xoá đúng câu hỏi vừa gõ.
  const handleCancel = async () => {
    if (pendingReview) return;
    cancelledRef.current = true;
    attemptRef.current += 1;
    sendSubmittingRef.current = false;
    abortControllerRef.current?.abort();
    try { eventSourceRef.current?.close(); } catch { /* already closed */ }
    resetJobState(); setLoading(false);
    setMessages((prev) => [...prev, { role: "cancelled", content: "Đang dừng truy vấn…" }]);

    const jid = jobIdRef.current;
    // `slice(0, -1)` ở đây AN TOÀN: nó xoá đúng dòng "Đang dừng truy vấn…" mà chính hàm
    // này vừa thêm. Bản trước vòng 8 slice khi chưa thêm gì nên xoá mất câu hỏi của
    // người dùng.
    // Replace THE placeholder, not "the last message": by the time the cancel call returns, the
    // learner may already have sent the next question, and `slice(0, -1)` would delete it.
    const thay = (noiDung) =>
      setMessages((prev) => {
        let i = prev.length - 1;
        while (i >= 0 && !(prev[i].role === "cancelled" && prev[i].content === "Đang dừng truy vấn…")) i -= 1;
        if (i < 0) return prev;
        const next = [...prev];
        next[i] = { role: "cancelled", content: noiDung };
        return next;
      });
    if (!jid) {
      thay("Đã ngừng chờ câu trả lời.");
      return;
    }
    try {
      await cancelJob(jid);
      // Huỷ tới được ở ranh giới node, không cắt được node đang chạy (một request HTTP
      // tới Ollama). Nói đúng phạm vi thay vì hứa dừng tức thì.
      thay("Đã yêu cầu dừng truy vấn. Bước đang chạy sẽ kết thúc rồi job dừng hẳn.");
    } catch {
      thay("Đã ngừng chờ câu trả lời. Máy chủ vẫn chạy nốt truy vấn này, nên câu hỏi tiếp theo có thể phải đợi thêm một lúc.");
    }
  };

  // ── Conversation controls ───────────────────────────
  // Guarded while a query streams so we never rotate/clear mid-answer.
  const showNotice = (msg) => { setNotice(msg); setTimeout(() => setNotice(""), 4000); };

  // Sau khi đổi/xoá hội thoại, focus đang nằm trên nút vừa bấm (hoặc nút đó đã biến mất
  // cùng menu kebab) → trả về ô nhập để gõ câu tiếp theo ngay. Cảm ứng thì bỏ qua.
  const refocusComposer = () => {
    const ta = textareaRef.current;
    if (!ta || ta.disabled || isCoarsePointer()) return;
    ta.focus();
  };

  const handleNewChat = () => {
    if (loading || pendingReview) return;
    attemptRef.current += 1;
    setMenuOpen(false);
    setSessionId(newConversationId());   // fresh thread, empty context (keeps selected sources)
    setMessages([]);
    setContextCleared(false);
    onEvidence?.(null); onHighlight?.(null);
    showNotice("Đã mở cuộc trò chuyện mới.");
    refocusComposer();
  };

  const handleClearContext = async () => {
    if (loading || pendingReview) return;
    attemptRef.current += 1;
    setMenuOpen(false);
    setContextCleared(true);            // messages stay visible; AI stops using old turns
    refocusComposer();                  // trước await: nút vừa bấm đã biến mất cùng menu
    try {
      await clearConversationContext(sessionId);
      showNotice("Đã xóa ngữ cảnh. Câu hỏi tiếp theo sẽ được xử lý như chủ đề mới.");
    } catch {
      // `catch {}` rồi vẫn báo "Đã xóa" là báo cáo một việc chưa làm: cờ phía máy này
      // tắt ngữ cảnh, nhưng máy chủ vẫn giữ mốc cũ và lượt sau vẫn có thể dùng lại nó.
      setContextCleared(false);
      showNotice("Không xóa được ngữ cảnh trên máy chủ. Thử lại, hoặc mở cuộc trò chuyện mới.");
    }
  };

  const handleDeleteHistory = () => {
    if (loading || pendingReview) return;
    setMenuOpen(false);
    setXacNhanXoaLichSu(true);
  };

  // R84-A11Y-02: the "Xóa lịch sử chat" item unmounts with the menu before the
  // dialog opens, so on Cancel/Escape Modal has nothing to return focus to and it
  // falls to <body>. After a CANCEL only (a successful delete already focuses the
  // composer), if focus was lost, put it back on the menu button that led here.
  // The composer fallback is defensive only: the dialog opens only when not
  // loading, and refocusComposer() itself skips a disabled composer or touch.
  const huyXoaLichSu = () => {
    traFocusSauHuyXoaRef.current = true;
    setXacNhanXoaLichSu(false);
  };
  useEffect(() => {
    if (xacNhanXoaLichSu || !traFocusSauHuyXoaRef.current) return;
    traFocusSauHuyXoaRef.current = false;
    if (document.activeElement && document.activeElement !== document.body) return;
    const trigger = menuTriggerRef.current;
    if (trigger && !trigger.disabled) trigger.focus();
    else refocusComposer();
    // refocusComposer only reads refs; re-running on every render is not wanted.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [xacNhanXoaLichSu]);

  // Hàm XOÁ THẬT — chỉ `DestructiveConfirmDialog` gọi, sau khi người dùng đã tích
  // xác nhận. Ném lỗi trở lại cho hộp hiện ra, KHÔNG dọn khung chat ở đây — y hệt
  // hành vi cũ: xoá hỏng mà vẫn dọn sạch khung chat là tệ nhất, người dùng tin đã
  // xoá còn máy chủ vẫn giữ nguyên lịch sử và vẫn đưa nó vào ngữ cảnh lượt sau.
  const xoaLichSuThat = async () => {
    try {
      await deleteConversation(sessionId);
    } catch {
      throw new Error("Không xóa được lịch sử chat trên máy chủ. Lịch sử vẫn còn, hãy thử lại.");
    }
    attemptRef.current += 1;
    setMessages([]);
    setContextCleared(false);
    onEvidence?.(null); onHighlight?.(null);
    setXacNhanXoaLichSu(false);
    showNotice("Đã xóa lịch sử chat.");
    refocusComposer();
  };

  const usingContext = !contextCleared && messages.some((m) => m.role === "ai");

  const applyFinalQueryResult = (jobResult, streamedText = "") => {
    const data = jobResult?.payload || {};
    let aiContent = pickQueryDisplayText(jobResult, streamedText) || "Không có phản hồi.";
    if (data.processing_message) aiContent = `${data.processing_message}\n\n${aiContent}`;
    const evidence = {
      sources: Array.isArray(data.sources) ? data.sources : [],
      chunks: Array.isArray(data.chunks) ? data.chunks : [],
    };
    setMessages((prev) => [...prev, {
      role: "ai", content: aiContent, evidence,
      ...(hasEvidencePublication(data) ? { checkedPublication: true, citations: checkedAnswerCitations(data) } : {}),
      usage: jobResult?.usage || jobResult?.payload?.usage || null,
    }]);
    onEvidence?.(evidence);
  };

  const handleReview = async (action) => {
    if (!pendingReview || reviewSubmittingRef.current) return;
    if (action === "edit" && !String(pendingReview.answer || "").trim()) return;
    reviewSubmittingRef.current = true;
    const attempt = ++attemptRef.current;
    const stale = () => attempt !== attemptRef.current;
    setReviewSubmitting(true);
    setLoading(true);
    try {
      await resumeQuery(pendingReview.jobId, { action, answer: pendingReview.answer });
      if (stale()) return;
      const result = await pollQueryStatus(pendingReview.jobId, {
        apiFetch,
        isCancelled: stale,
        onStatus: (d) => {
          if (stale()) return;
          if (typeof d?.progress === "number") setJobProgress(Math.max(0, Math.min(100, d.progress)));
        },
      });
      if (stale()) return;
      applyFinalQueryResult(result);
      setPendingReview(null);
    } catch (err) {
      if (stale() || err?.message === "CANCELLED") return;
      const content = (isUnauthorizedError(err) || isNotFoundOrForbiddenError(err))
        ? getUserFriendlyApiError(err)
        : ensureErrMsg(err?.message, "Không thể tiếp tục quy trình duyệt. Vui lòng thử lại.");
      showNotice(content);
    } finally {
      reviewSubmittingRef.current = false;
      if (!stale()) {
        setReviewSubmitting(false);
        setLoading(false);
      }
    }
  };

  // ── Send (logic unchanged; + evidence capture) ──────
  // ── Ảnh dán vào khung chat ───────────────────────────────────────────────
  // Hỏi một lần lúc mount: không có mô hình thị giác thì đừng hiện nút kèm ảnh,
  // mời người dùng làm việc chắc chắn hỏng còn tệ hơn là không mời.
  useEffect(() => {
    let alive = true;
    getVisionStatus().then((st) => { if (alive) setVisionReady(Boolean(st?.available)); });
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    const mq = window.matchMedia("(min-width: 640px)");
    const onChange = (e) => setRoomy(e.matches);
    setRoomy(mq.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  // Thu hồi object URL của ảnh trước, nếu không mỗi lần dán lại rò một blob.
  const attachImage = useCallback((file) => {
    if (!file) return;
    setAttachedImage((prev) => {
      if (prev?.previewUrl) URL.revokeObjectURL(prev.previewUrl);
      return { file, previewUrl: URL.createObjectURL(file) };
    });
  }, []);

  const clearImage = useCallback(() => {
    setAttachedImage((prev) => {
      if (prev?.previewUrl) URL.revokeObjectURL(prev.previewUrl);
      return null;
    });
    if (imageInputRef.current) imageInputRef.current.value = "";
  }, []);

  useEffect(() => () => {
    if (attachedImage?.previewUrl) URL.revokeObjectURL(attachedImage.previewUrl);
  }, [attachedImage]);

  const handlePaste = useCallback((e) => {
    if (!visionReady || loading || pendingReview) return;
    const file = pickImageFromClipboard(e.clipboardData);
    if (!file) return;   // dán chữ thường thì để trình duyệt xử lý như cũ
    e.preventDefault();
    attachImage(file);
  }, [visionReady, loading, pendingReview, attachImage]);

  const handlePickImage = useCallback((e) => {
    const file = e.target.files?.[0];
    if (file) attachImage(file);
  }, [attachImage]);

  const handleSend = async () => {
    // Có ảnh thì cho gửi dù chưa gõ chữ — ảnh đã là câu hỏi.
    if ((!input.trim() && !attachedImage) || sendSubmittingRef.current || pendingReview || transcribing) return;
    sendSubmittingRef.current = true;
    setContextCleared(false);          // a new question resumes using conversation context

    // Đọc ảnh TRƯỚC khi vào luồng hỏi: /query vẫn chỉ nhận chữ, đúng như cũ.
    let imageText = "";
    let imageName = "";
    if (attachedImage) {
      setTranscribing(true);
      try {
        const small = await downscaleImage(attachedImage.file);
        const read = await transcribeImage(small);
        imageText = String(read?.text || "").trim();
        imageName = attachedImage.file?.name || "ảnh dán";
      } catch (err) {
        sendSubmittingRef.current = false;
        setTranscribing(false);
        setMessages((prev) => [...prev, { role: "ai", content: getUserFriendlyApiError(err) }]);
        return;   // giữ nguyên ảnh và câu đang gõ để người dùng thử lại
      }
      setTranscribing(false);
    }

    const question = buildQuestionWithImage(input, imageText);
    const userMsg = {
      role: "user",
      content: input.trim() || "Giải thích nội dung trong ảnh này.",
      imageText,
      imageName,
    };
    setMessages((prev) => [...prev, userMsg]);
    // Feature Pack A (Research Timeline) — the moment a question is genuinely
    // submitted (not every keystroke, not a suggestion merely filled into the
    // composer), matching the other five select* actions' "log the action" rule.
    selectQuestion(userMsg.content, { source: "chat", label: userMsg.content });
    setInput("");
    clearImage();
    setLoading(true); resetJobState(); setSeenNodes(["Queued"]);
    onHighlight?.(null);
    cancelledRef.current = false;
    const attempt = ++attemptRef.current;
    const stale = () => attempt !== attemptRef.current;
    // No job yet for this attempt. Without this, "Huỷ" pressed before the POST answers would
    // send a cancel for the PREVIOUS question's job id.
    jobIdRef.current = null;
    abortControllerRef.current = new AbortController();
    if (textareaRef.current) textareaRef.current.style.height = "44px";
    try {
      const payloadSources = Array.isArray(selectedSources)
        ? selectedSources.map((s) => (typeof s === "string" ? s : s.name || s.id || s))
        : undefined;
      const res = await apiFetch(`/query`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          q: question,
          sources: payloadSources?.length ? payloadSources : null,
          session_id: sessionId || undefined,
          node_id: askAboutDraft?.context?.nodeId || undefined,
          map_id: askAboutDraft?.context?.mapId || undefined,
          citation_context: askAboutDraft?.context?.citations || undefined,
          node_context: askAboutDraft?.context || undefined,
        }),
        signal: abortControllerRef.current.signal,
      });
      if (!res.ok) throw await _appError(res);  // carries .status for 401/403/404 UX
      const startData = await res.json();
      if (!startData.job_id) throw new Error("Không nhận được job_id từ server.");
      const jobId = startData.job_id;
      if (stale()) {
        // Cancelled while the POST was in flight. "Huỷ" had no job id to cancel then, so the job
        // would run to the end unseen; stop it now.
        cancelJob(jobId).catch(() => {});
        return;
      }
      jobIdRef.current = jobId;   // để nút Huỷ gọi được route huỷ thật
      let jobOutcome;
      try {
        if (stale()) return;
        jobOutcome = await streamQueryJob(jobId, { isStale: stale });
      } catch (streamErr) {
        // Phase F.1: EventSource can't send Bearer, so under protected mode the stream
        // 401s. Fall back to polling /query-status (apiFetch → authed). Real job
        // errors / timeouts / cancels propagate unchanged (no pointless polling).
        if (!shouldPollFallback(streamErr, { cancelled: stale() })) throw streamErr;
        console.warn("SSE stream lost; falling back to /query-status polling");
        const result = await pollQueryStatus(jobId, {
          apiFetch,
          isCancelled: stale,
          onStatus: (d) => {
            if (stale()) return;
            if (typeof d?.progress === "number") setJobProgress(Math.max(0, Math.min(100, d.progress)));
            if (d?.current_node) {
              const k = String(d.current_node);
              setSeenNodes((prev) => (prev.includes(k) ? prev : [...prev, k]));
            }
          },
        });
        jobOutcome = { result, streamed: "" };
      }
      if (stale()) return;
      const jobResult = jobOutcome?.result ?? jobOutcome;
      const streamedText = jobOutcome?.streamed ?? "";
      const review = jobResult?.payload?.review;
      if (review?.type === "review") {
        // A later interrupt is a new review even when LangGraph reuses the same job id.
        reviewSubmittingRef.current = false;
        setPendingReview({ jobId, answer: String(review.answer || "") });
        setJobProgress((p) => Math.max(p, 90));
        return;
      }
      applyFinalQueryResult(jobResult, streamedText);
    } catch (err) {
      if (stale() || err.name === "AbortError" || err.message === "CANCELLED") return;
      console.error("Query error:", err);
      // 401 also triggers a global redirect (apiFetch fired auth:unauthorized); show a
      // permission-safe line meanwhile. 403/404 map to friendly text (no raw JSON/id).
      const content = (isUnauthorizedError(err) || isNotFoundOrForbiddenError(err))
        ? getUserFriendlyApiError(err)
        : ensureErrMsg(err?.message, "Loi khi goi AI. Vui long thu lai.");
      setMessages((prev) => [...prev, { role: "ai", content, evidence: null }]);
    } finally {
      if (!stale()) {
        sendSubmittingRef.current = false;
        setLoading(false);
      }
    }
  };

  // `isComposing`: đang gõ tiếng Việt qua IME thì Enter là để CHỐT chữ đang soạn, không
  // phải để gửi — thiếu guard này là câu bị gửi giữa chừng lúc chưa xong từ.
  const handleKeyDown = (e) => {
    if (e.isComposing || e.keyCode === 229) return;
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); handleSend(); }
  };
  const handleInput = (e) => {
    setInput(e.target.value);
    const ta = e.target;
    ta.style.height = "44px";
    ta.style.height = Math.min(ta.scrollHeight, 140) + "px";
  };
  const fillSuggestion = (q) => { setInput(q); textareaRef.current?.focus(); };

  // ── Focus UX ────────────────────────────────────────
  // Đọc sự thật DOM ở đây, quyết định để utils/chatFocus.js (thuần, test được).
  // matchMedia có thể vắng ở môi trường lạ → optional chain, mặc định false = coi như
  // chuột (an toàn hơn: sai hướng này chỉ là focus thừa, sai hướng kia là bàn phím ảo nhảy).
  const isCoarsePointer = () => window.matchMedia?.("(pointer: coarse)")?.matches ?? false;
  const hasTextSelection = () => {
    const sel = window.getSelection?.();
    return Boolean(sel && !sel.isCollapsed);
  };

  // Click vào vùng trống của khung chat → nhảy vào ô nhập.
  // mouseUP chứ không phải click: bôi đen text rồi nhả chuột cũng phát sinh click, chỉ ở
  // mouseup mới đọc được selection đã hoàn tất để biết mà tránh cướp.
  const handlePanelMouseUp = (e) => {
    if (e.button !== 0) return;         // chuột phải mở context menu, không phải ý định gõ
    if (!shouldFocusComposer(e.target, {
      hasSelection: hasTextSelection(),
      coarsePointer: isCoarsePointer(),
      disabled: loading,
    })) return;
    textareaRef.current?.focus();
  };

  // Trả focus về ô nhập khi `loading` chuyển true → false: bao trọn CẢ 3 đường kết thúc
  // (stream done, polling fallback done, lỗi) vì tất cả đều đổ về `finally` của handleSend,
  // và cả huỷ (handleCancel). Không cần cắm hook riêng vào từng đường.
  // Phải là hiệu ứng theo TRANSITION, không phải `!loading`, nếu không mỗi lần render lại
  // lúc rảnh cũng giật focus.
  const prevLoadingRef = useRef(loading);
  useEffect(() => {
    const was = prevLoadingRef.current;
    prevLoadingRef.current = loading;
    if (!was || loading) return;
    const ta = textareaRef.current;
    if (!shouldRefocusComposer({
      activeElement: document.activeElement,
      body: document.body,
      composer: ta,
      coarsePointer: isCoarsePointer(),
    })) return;
    ta.focus();
  }, [loading]);

  // `/` nhảy vào ô nhập. Chat vẫn mount PHÍA DƯỚI mọi overlay nên không guard là gõ `/`
  // lúc đang mở sơ đồ/hộp thoại sẽ rơi xuống ô nhập bị che.
  // `[aria-modal="true"]` bắt Modal.jsx (SummaryModal); `.me-container` bắt overlay sơ đồ
  // (MindElixirView dựng overlay tay, không có role dialog).
  const focusFromSlash = useCallback((e) => {
    if (!shouldFocusOnSlash(e, {
      activeElement: document.activeElement,
      overlayOpen: Boolean(document.querySelector('[aria-modal="true"], .me-container')),
    })) return;
    const ta = textareaRef.current;
    if (!ta || ta.disabled) return;
    e.preventDefault();   // nếu không, ký tự "/" lọt vào ô ngay sau khi focus
    ta.focus();
  }, []);
  useEffect(() => {
    window.addEventListener("keydown", focusFromSlash);
    return () => window.removeEventListener("keydown", focusFromSlash);
  }, [focusFromSlash]);

  // Task 16 — "Hỏi về đoạn này" (mindmap EvidenceDrawer) prefills the composer.
  // Keyed on the whole draft object (not just `.text`) so asking about the
  // same snippet twice in a row still re-focuses/re-fills.
  useEffect(() => {
    if (!askAboutDraft?.text) return;
    setInput(askAboutDraft.text);
    const ta = textareaRef.current;
    if (ta) {
      ta.style.height = "44px";
      ta.style.height = Math.min(ta.scrollHeight, 140) + "px";
      ta.focus();
    }
  }, [askAboutDraft]);

  useEffect(() => { messagesEndRef.current?.scrollIntoView({ behavior: "smooth" }); }, [messages, loading, streamingPreview]);

  const apparatusSteps = seenNodes.length ? seenNodes : ["Queued"];

  // ── Render ─────────────────────────────────────────
  return (
    <div className="flex flex-col h-full min-h-0" style={{ background: "var(--bg-base)" }}>

      {/* Round 12 — compact conversation context row, pinned directly below
          the global 60px header (approved reference image:
          docs/b87b5a7b-...png). Replaces the old two-layer chrome (a
          conv-controls row + a separate blue goal banner with its own
          "Chọn tài liệu"/"Sửa" button): exactly ONE "Chọn nguồn" action now
          exists in the empty Chat state, matching that image exactly.
          Target height 44-48px (h-12 = 48px); every button here is a real
          40x40px+ target on desktop. */}
      <div className="conversation-context-row flex items-center gap-3 px-5 sm:px-8 h-12 border-b flex-shrink-0 transition-theme"
        style={{ borderColor: "var(--border-color)", background: "var(--bg-sidebar)" }}>
        <div className="flex items-center gap-1 min-w-0 flex-shrink">
          {titleEditing ? (
            <input
              ref={titleInputRef}
              value={titleDraft}
              onChange={(e) => setTitleDraft(e.target.value)}
              onBlur={commitTitle}
              onKeyDown={(e) => {
                if (e.key === "Enter") { e.preventDefault(); commitTitle(); }
                if (e.key === "Escape") { e.preventDefault(); setTitleEditing(false); setTitleDraft(title); }
              }}
              className="input-surface !h-7 !py-0 text-body font-semibold w-[200px]"
              aria-label="Tên cuộc trò chuyện"
            />
          ) : (
            <span className="font-display text-body font-semibold text-text-primary truncate max-w-[220px]" title={title}>
              {title}
            </span>
          )}
          <button type="button" onClick={startEditTitle}
            className="icon-btn tap-target w-7 h-7 flex-shrink-0"
            aria-label="Đổi tên cuộc trò chuyện" title="Đổi tên cuộc trò chuyện">
            <Icon name="Pencil" size={12} />
          </button>
        </div>

        <div className="conversation-source-summary flex items-center gap-1.5 text-small text-text-muted flex-shrink-0">
          <Icon name="Library" size={13} />
          {selectedSources?.length > 0 ? `${selectedSources.length} nguồn đã chọn` : "Chưa chọn nguồn"}
        </div>

        <div className="flex-1" />

        <div className="mobile-context" aria-label="Ngữ cảnh Workspace">
          <button type="button" data-source-entry onClick={onOpenLeft} aria-label={`Mở thư mục nguồn, ${selectedSources?.length || 0} đang chọn`}>
            <Icon name="Library" size={16} />
            <b aria-hidden>{selectedSources?.length || 0}</b>
          </button>
          <button type="button" onClick={onOpenEvidence} aria-label={`Mở bằng chứng, ${evidenceCount} nguồn`}>
            <Icon name="PanelRight" size={16} />
            <b aria-hidden>{evidenceCount}</b>
          </button>
        </div>

        {/* On tablet/mobile, use one compact source icon to open the existing drawer — no duplicate modal */}
        <button
          type="button"
          data-source-entry
          onClick={onOpenLeft}
          className={`conversation-source-trigger icon-btn w-10 h-10 flex-shrink-0 ${isLeftVisible ? "hidden" : "hidden md:inline-flex"}`}
          aria-label="Mở thư mục nguồn"
          title="Mở thư mục nguồn"
        >
          <Icon name="FolderOpen" size={16} />
        </button>

        <button type="button" onClick={handleNewChat} disabled={loading || Boolean(pendingReview)}
          className="icon-btn w-10 h-10 flex-shrink-0 disabled:opacity-40"
          aria-label="Cuộc trò chuyện mới" title="Cuộc trò chuyện mới">
          <Icon name="MessageSquare" size={16} />
        </button>

        <div className="relative flex-shrink-0">
          <button
            ref={menuTriggerRef}
            onClick={() => setMenuOpen((v) => !v)} disabled={loading || Boolean(pendingReview)}
            className="icon-btn w-10 h-10 disabled:opacity-40"
            aria-label="Tùy chọn cuộc trò chuyện" title="Tùy chọn cuộc trò chuyện" aria-expanded={menuOpen}>
            <Icon name="MoreVertical" size={16} />
          </button>
          {menuOpen && (
            <>
              <div className="fixed inset-0 z-10" onClick={() => setMenuOpen(false)} aria-hidden />
              <div className="absolute right-0 top-11 z-20 min-w-[190px] rounded-[8px] border py-1 shadow-card-hover"
                style={{ borderColor: "var(--border-color)", background: "var(--bg-elevated)" }}>
                {/* Feature Pack B (Cross Navigation) — only when a summary
                    genuinely exists (never a link to a surface that isn't
                    there yet); folded into the overflow menu this round so
                    the compact row's control list matches the reference
                    image exactly (it has no 6th button for this). */}
                {hasSummary && (
                  <button onClick={() => { setMenuOpen(false); onOpenSummary?.(); }} className="menu-item">
                    <Icon name="ScrollText" size={14} /> Xem tóm tắt
                  </button>
                )}
                <button onClick={handleClearContext} className="menu-item">
                  <Icon name="Eraser" size={14} /> Xóa ngữ cảnh
                </button>
                <button onClick={handleDeleteHistory} className="menu-item menu-item--danger">
                  <Icon name="Trash2" size={14} /> Xóa lịch sử chat
                </button>
              </div>
            </>
          )}
        </div>
      </div>

      {/* Reading session — click vùng trống bất kỳ là vào thẳng ô nhập (xem handlePanelMouseUp) */}
      <div onMouseUp={handlePanelMouseUp}
        // KHÔNG dùng `co-the-cuon-them` ở đây: khung chat neo nội dung ở ĐÁY, tin mới nhất
        // nằm dưới cùng — dải mờ đáy sẽ làm mờ đúng câu trả lời vừa tới. Dải mờ chỉ
        // đúng cho danh sách neo từ trên xuống (hai cột bên).
        className="flex-1 min-h-0 overflow-y-auto px-5 sm:px-8 py-7 flex flex-col gap-6">

        {/* Transient feedback + notices — scroll away with content, unlike
            the pinned context row above (round 12). */}
        <div className="flex flex-col gap-2 flex-shrink-0">
          {usingContext && (
            <span className="inline-flex items-center gap-1.5 text-caption font-mono text-text-muted self-start">
              <Icon name="MessageSquare" size={12} className="text-accent" />
              Đang dùng ngữ cảnh cuộc trò chuyện
            </span>
          )}

          {notice && (
            <div className="-mx-5 sm:-mx-8 px-5 sm:px-8 py-1.5 text-small flex items-center gap-2 border-y"
              style={{ borderColor: "var(--border-color)", background: "color-mix(in srgb, var(--accent) 8%, transparent)", color: "var(--text-secondary)" }}>
              <Icon name="Info" size={13} className="text-accent" />
              <span>{notice}</span>
            </div>
          )}

          {/* Notice: sources still indexing */}
          {hasIndexReadySources && (
            <div className="-mx-5 sm:-mx-8 px-5 sm:px-8 py-2 text-small flex items-center gap-2 border-y"
              style={{ borderColor: "var(--border-color)", background: "color-mix(in srgb, var(--warn) 10%, transparent)", color: "var(--warn)" }}>
              <Icon name="Info" size={14} />
              <span>Một số tài liệu vẫn đang lập chỉ mục — câu trả lời có thể chưa đầy đủ.</span>
            </div>
          )}
        </div>

        {/* Start of a conversation (V6). One column, left-aligned: a heading, one sentence, then
            the next step as rows the learner can act on directly (pick a document, or pick a
            first question). The earlier version described the layout ("bên trái", "ở lề phải")
            and left the picking to the side panel. */}
        {messages.length === 0 && !loading && (
          <div className="chat-start flex-1 flex flex-col justify-center pb-16 animate-fadeUp w-full max-w-[560px] mx-auto" data-chat-start ref={chatStartRef}>
            <h1 className="font-display text-[26px] sm:text-[30px] leading-[1.2] font-semibold text-text-primary mb-3">
              Hỏi tài liệu của bạn, kèm dẫn chứng.
            </h1>
            {((sources.length === 0 && !selectedSources?.length) || hasUnconfirmedSelection) && sourcesState !== "ready" ? (
              // The list has not answered (or failed): the library is not known to be empty, so
              // neither "upload your first document" nor "choose a document" is true yet.
              <p className="font-display text-body-lg text-text-secondary mb-6" role="status">
                {sourcesState === "error"
                  ? "Chưa tải được danh sách tài liệu. Thử lại ở thư mục nguồn."
                  : "Đang tải danh sách tài liệu…"}
              </p>
            ) : sources.length === 0 && !selectedSources?.length ? (
              // W1-4: nothing uploaded yet -- "chọn tài liệu" has nothing to
              // select, so the one primary action is to upload, reusing the
              // exact same handler/input SidebarLeft's own "Tải tài liệu lên"
              // calls (no duplicate upload POST logic here).
              <>
                <p className="font-display text-body-lg text-text-secondary mb-6">
                  Tải tài liệu đầu tiên lên để bắt đầu đặt câu hỏi.
                </p>
                {/* `self-start`: the column is a flex container, and a stretched button would span it. */}
                <button type="button" data-upload-cta onClick={onUploadDocument} className="btn-primary !text-small inline-flex items-center gap-2 self-start">
                  <Icon name="Plus" size={14} /> Tải tài liệu lên
                </button>
              </>
            ) : hasAskableSelection ? (
              <>
                <p className="font-display text-body-lg text-text-secondary mb-5">
                  Câu trả lời lấy từ tài liệu đã chọn và đánh số trích dẫn tới đúng đoạn nguồn.
                </p>
                <div className="chat-start__label" id="chat-start-questions">Bắt đầu bằng một câu hỏi</div>
                <ul className="chat-start__rows" aria-labelledby="chat-start-questions">
                  {suggestions.map((q) => (
                    <li key={q}>
                      <button type="button" onClick={() => fillSuggestion(q)} className="chat-start__row">
                        <Icon name="MessageSquareText" size={15} className="chat-start__icon" />
                        <span className="min-w-0">{q}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              </>
            ) : (
              <>
                {/* Two copies, CSS-only: below `md` there is no left column, so the mobile copy
                    names no position and the button under the list opens the source drawer. */}
                <p className="font-display text-body-lg text-text-secondary mb-5 md:hidden">
                  Chọn tài liệu, rồi đặt câu hỏi. Câu trả lời sẽ kèm nguồn dẫn chứng.
                </p>
                <p className="font-display text-body-lg text-text-secondary mb-5 hidden md:block">
                  Chọn tài liệu ở đây hoặc trong thư mục nguồn bên trái, rồi đặt câu hỏi. Câu trả lời sẽ kèm nguồn dẫn chứng.
                </p>
                {pickableSources.length > 0 && onPickSource && (
                  <>
                    <div className="chat-start__label" id="chat-start-documents">Chọn tài liệu để hỏi</div>
                    <ul className="chat-start__rows" aria-labelledby="chat-start-documents">
                      {pickableSources.map((src) => (
                        <li key={src.video_stem || src.video}>
                          <button type="button" onClick={() => pickFromStart(src.video_stem || src.video)} className="chat-start__row">
                            <Icon name="FileText" size={15} className="chat-start__icon" />
                            <span className="min-w-0 truncate">{src.filename || src.video_stem || src.video}</span>
                          </button>
                        </li>
                      ))}
                    </ul>
                    {moreSourcesCount > 0 && (
                      <p className="text-small text-text-muted mt-2 hidden md:block">
                        Còn {moreSourcesCount} tài liệu khác trong thư mục nguồn.
                      </p>
                    )}
                  </>
                )}
                <div className="md:hidden mt-4">
                  <button
                    type="button"
                    onClick={onOpenLeft}
                    className="btn-secondary !text-small inline-flex items-center gap-2 md:hidden"
                  >
                    <Icon name="FolderOpen" size={14} /> Mở thư mục nguồn
                  </button>
                </div>
              </>
            )}
          </div>
        )}

        {/* Messages */}
        {messages.map((msg, idx) =>
          msg.role === "cancelled" ? (
            <div key={idx} className="self-center text-small font-mono text-text-muted flex items-center gap-2 py-1">
              <Icon name="Ban" size={13} /> {msg.content}
            </div>
          ) : msg.role === "user" ? (
            // V6: a study transcript, not chat bubbles. The question is set as the heading of
            // its turn, on the same left edge and measure as the answer it starts.
            <div key={idx} className="chat-turn__question">
              <p className="chat-turn__question-text">
                <span className="sr-only">Bạn hỏi: </span>{msg.content}
              </p>
              {msg.imageText ? (
                /* Người học phải xem được máy đọc ra gì: đọc sai là kiểu hỏng số một,
                   và không thấy phần này thì câu trả lời lệch trông như model dốt. */
                <details className="mt-1.5 text-small rounded-[8px] border px-3 py-2"
                  style={{ borderColor: "var(--border-color)", background: "var(--bg-base)", color: "var(--text-secondary)" }}>
                  <summary className="cursor-pointer select-none inline-flex items-center gap-1.5 text-text-muted">
                    <Icon name="Image" size={12} />
                    Đã đọc từ ảnh{msg.imageName ? ` · ${msg.imageName}` : ""}
                  </summary>
                  <div className="mt-1.5 whitespace-pre-wrap">{msg.imageText}</div>
                </details>
              ) : null}
            </div>
          ) : (
            <div key={idx} className="chat-turn__answer animate-fadeUp">
              <span className="sr-only">Trả lời: </span>
              <div className="text-text-primary">
                {msg.checkedPublication
                  ? <CheckedAnswerProse content={msg.content} citations={msg.citations} highlight={highlight}
                      onHighlight={onHighlight} onEvidenceOpen={handleEvidenceOpen} />
                  : <AnswerProse content={msg.content} mdComponents={mdComponents} highlight={highlight} dropCap={idx === firstAssistantIdx} />}
              </div>
              <OperationUsage usage={msg.usage} />
              {/* Product Experience Redesign, Question→Evidence handoff — Peak-End Rule:
                  the resting point of a reading turn (not mid-stream, not every turn)
                  gets a distinct settled marker instead of fading identically into the
                  next question. Real citation count only — no count means no claim.
                  Feature epic M1 — names the sources instead of just a count, when
                  the answer drew from more than one document: `evidence.sources` is
                  the SAME real, backend-returned array `onEvidence` already forwards
                  to the Evidence panel, not a new signal. */}
              {/* V6: every answer names what it drew on, as a control. The old line was text
                  only, appeared on the last answer alone, and said "xem chi tiết ở lề phải"
                  on phones, where there is no right margin. The button shows THIS answer's
                  evidence in the panel (drawer on phones). */}
              {msg.evidence?.sources?.length > 0 && (
                <button type="button" className="chat-turn__sources"
                        onClick={() => { onEvidence?.(msg.evidence); onOpenEvidence?.(); }}>
                  <Icon name="Quote" size={13} aria-hidden="true" />
                  <span className="chat-turn__sources-count">
                    {msg.evidence.chunks?.length > 0 ? `${msg.evidence.chunks.length} đoạn trích` : "Nguồn"}
                  </span>
                  <span className="chat-turn__sources-names">từ {sourcesLabel(msg.evidence.sources)}</span>
                  <Icon name="ArrowRight" size={13} aria-hidden="true" />
                </button>
              )}
            </div>
          )
        )}

        {pendingReview && (
          <div className="self-start w-full max-w-[760px] animate-fadeUp">
            {/* Final sprint: "waiting for review" is an attention/warning
                state (HITL pause), not a brand/selection/provenance signal —
                was on `border-brand`/`text-brand` by default, migrated to
                `--warn` (inline style; no Tailwind `warn` utility exists yet,
                same as every other --warn consumer in this codebase). */}
            <div className="surface-card !p-4" style={{ borderColor: "color-mix(in srgb, var(--warn) 30%, transparent)" }}>
              <div className="text-metadata font-mono uppercase mb-2" style={{ color: "var(--warn)" }}>
                Chờ người dùng duyệt câu trả lời
              </div>
              <p className="text-small text-text-secondary mb-3">
                Kiểm tra bản nháp dưới đây. Có thể phê duyệt, chỉnh sửa rồi gửi lại, hoặc từ chối.
              </p>
              <textarea
                value={pendingReview.answer}
                onChange={(e) => setPendingReview((prev) => ({ ...prev, answer: e.target.value }))}
                disabled={reviewSubmitting}
                rows={7}
                className="w-full input-surface text-body resize-y min-h-[150px] mb-3 disabled:opacity-60"
                aria-label="Bản nháp câu trả lời cần duyệt"
              />
              <div className="flex flex-wrap gap-2">
                <button className="btn-primary" disabled={reviewSubmitting} onClick={() => handleReview("approve")}>Phê duyệt</button>
                <button className="pill-action" disabled={reviewSubmitting || !pendingReview.answer.trim()} onClick={() => handleReview("edit")}>Lưu bản chỉnh sửa</button>
                <button className="btn-danger" disabled={reviewSubmitting} onClick={() => handleReview("reject")}>Từ chối</button>
              </div>
            </div>
          </div>
        )}

        {/* Loading — the retrieval apparatus */}
        {loading && !pendingReview && (
          <div className="self-start w-full max-w-[760px] animate-fadeUp">
            <div className="surface-card !p-4">
              <div className="flex items-center justify-between text-metadata font-mono uppercase text-text-muted mb-3">
                <span>Bộ máy truy hồi</span>
                <span className="tabular-nums text-text-secondary">{Math.round(jobProgress)}%</span>
              </div>
              <div className="flex flex-col">
                {apparatusSteps.map((key, i) => {
                  const isActive = i === apparatusSteps.length - 1;
                  return (
                    <div key={`${key}-${i}`} className="apparatus-step">
                      <span className={`apparatus-dot ${isActive ? "apparatus-dot--active" : "apparatus-dot--done"}`} />
                      <span className={`text-small ${isActive ? "text-text-primary font-medium" : "text-text-secondary"}`}>{nodeLabel(key)}</span>
                    </div>
                  );
                })}
              </div>
              {streamingPreview && (
                <div className="mt-3 pt-3 border-t border-border font-display text-body text-text-primary max-h-[42vh] overflow-y-auto">
                  <ReactMarkdown remarkPlugins={[remarkGfm, remarkBreaks]}>{streamingPreview}</ReactMarkdown>
                  {/* Streaming/in-progress cursor (accent flip carve-out:
                      forest stays for success/ready/progress). */}
                  <span className="inline-block w-0.5 h-4 bg-forest animate-pulse ml-0.5 align-middle rounded-sm" aria-hidden />
                </div>
              )}
            </div>
          </div>
        )}

        <div ref={messagesEndRef} />
      </div>

      {/* ── COMPOSER ──
          Round 10 (Chat-mode text spec, no mockup provided) — was a
          full-width, edge-to-edge, top-bordered footer (flat bar the whole
          width of the pane). Spec calls for "a compact floating/sticky
          command bar near the bottom of the central canvas, NOT a
          full-width boxed footer" — the outer band below is now just
          transparent inset padding (no border, no fill spanning the full
          width); the actual visible surface is the rounded, bordered,
          shadowed card centered inside it, matching the reading column's
          own width instead of the pane's full width. Every inner element
          (suggestions row, attached-image preview, input row, all their
          handlers) is unchanged — only the outer wrapper's chrome moved. */}
      <div onMouseUp={handlePanelMouseUp} className="flex-shrink-0 px-3 sm:px-6 pb-3 sm:pb-4 pt-2">
      <div
        className="chat-composer-card mx-auto w-full max-w-[720px] rounded-[14px] border transition-theme"
        style={{ borderColor: "var(--border-color)", background: "var(--bg-sidebar)", boxShadow: "var(--shadow-card)" }}>
        {/* Follow-up suggestions */}
        {messages.length > 0 && !loading && !pendingReview && (
          // V6: the row used to be one line that scrolled sideways with its scrollbar hidden, so
          // the third suggestion was cut at the composer's edge and could not be reached with a
          // mouse. Now the suggestions wrap and each one may take two lines.
          <div className="chat-suggestions" role="group" aria-label="Câu hỏi gợi ý">
            {suggestions.map((q) => (
              <button key={q} type="button" onClick={() => fillSuggestion(q)} className="chat-suggestions__item">{q}</button>
            ))}
          </div>
        )}

        {attachedImage && (
          <div className="px-4 sm:px-6 pt-3 -mb-1">
            <div className="inline-flex items-center gap-2.5 rounded-[9px] border px-2 py-2"
              style={{ borderColor: "var(--border-color)", background: "var(--bg-elevated)" }}>
              <img src={attachedImage.previewUrl} alt="Ảnh sắp gửi kèm câu hỏi"
                className="w-11 h-11 object-cover rounded-[6px] border"
                style={{ borderColor: "var(--border-color)" }} />
              <div className="text-small leading-tight">
                <div className="text-text-primary">
                  {transcribing ? "Đang đọc ảnh…" : "Ảnh sẽ được đọc trước khi hỏi"}
                </div>
                <div className="text-text-muted">{Math.round((attachedImage.file?.size || 0) / 1024)} KB</div>
              </div>
              <button type="button" onClick={clearImage} disabled={transcribing}
                className="icon-btn w-7 h-7 disabled:opacity-40" aria-label="Bỏ ảnh đính kèm">
                <Icon name="X" size={14} />
              </button>
            </div>
          </div>
        )}

        {/* Resting height 56-64px (IA pass round 5, item 5): tightened outer
            padding, textarea min-height brought closer to the 40-44px send
            button instead of a taller independent 46px. Attachment button
            moved INSIDE the same input-surface as the textarea (one shared
            border, not two separate bordered elements) — "integrate
            attachment into input area". Max-height capped to ~4 lines
            (was 140px, roughly 6-7 lines). */}
        <div className="px-3 sm:px-6 py-2.5 sm:py-3 flex items-end gap-2 sm:gap-3">
          <div className="flex-1 relative flex items-end input-surface !p-0 gap-1">
            {visionReady && (
              <>
                <input ref={imageInputRef} type="file" className="hidden"
                  accept={IMAGE_TYPES.join(",")} onChange={handlePickImage} />
                <button type="button" onClick={() => imageInputRef.current?.click()}
                  disabled={loading || Boolean(pendingReview) || transcribing}
                  className="w-9 h-9 my-auto ml-1 flex-shrink-0 rounded-control inline-flex items-center justify-center text-text-muted hover:text-accent hover:bg-surface-hover transition-colors disabled:opacity-40"
                  aria-label="Đính kèm ảnh" title="Đính kèm ảnh, hoặc dán thẳng vào ô nhập">
                  <Icon name="ImagePlus" size={17} />
                </button>
              </>
            )}
            <textarea
              ref={textareaRef}
              rows={1}
              aria-label="Câu hỏi cho tài liệu đã chọn"
              placeholder={pendingReview ? "Hãy hoàn tất bước duyệt câu trả lời…" : transcribing ? "Đang đọc ảnh…" : loading ? "Đang chờ phản hồi…" : visionReady && roomy ? "Đặt câu hỏi, hoặc dán ảnh đề bài vào đây…"
              : !roomy ? "Đặt câu hỏi…" : "Đặt câu hỏi về tài liệu đã chọn…"}
              value={input}
              onChange={handleInput}
              onKeyDown={handleKeyDown}
              onPaste={handlePaste}
              disabled={loading || Boolean(pendingReview) || transcribing}
              className="w-full bg-transparent outline-none text-body resize-none min-h-[40px] max-h-[112px] px-3 py-2.5 disabled:opacity-60"
              style={{ lineHeight: 1.55 }}
            />
          </div>

          {loading && !pendingReview ? (
            // Stopping must not look like sending: a worded button, not a second square icon in
            // the send button's place.
            <button
              type="button"
              onClick={handleCancel}
              className="chat-stop btn-danger h-11 rounded-[9px] inline-flex items-center justify-center gap-1.5 flex-shrink-0"
              aria-label="Huỷ truy vấn"
            >
              <Icon name="Square" size={13} aria-hidden="true" /> <span>Huỷ</span>
            </button>
          ) : (
            <button
              type="button"
              onClick={handleSend}
              disabled={(!input.trim() && !attachedImage) || Boolean(pendingReview) || transcribing}
              className="btn-primary w-11 h-11 !p-0 rounded-[9px] inline-flex items-center justify-center flex-shrink-0"
              aria-label="Gửi câu hỏi"
            >
              <Icon name="Send" size={16} strokeWidth={2} />
            </button>
          )}
        </div>
      </div>
      </div>

      <DestructiveConfirmDialog
        open={xacNhanXoaLichSu}
        title="Xóa lịch sử chat?"
        targetName={title}
        consequenceText="Toàn bộ tin nhắn của cuộc trò chuyện này sẽ bị xóa vĩnh viễn khỏi máy chủ. Không thể hoàn tác."
        confirmLabel="Xóa lịch sử chat"
        onCancel={huyXoaLichSu}
        onConfirm={xoaLichSuThat}
      />

      <style>{`
        .scrollbar-none::-webkit-scrollbar { display: none; }
        .scrollbar-none { -ms-overflow-style: none; scrollbar-width: none; }
        @media (min-width: 768px) { .md\\:hidden { display: none !important; } }
        .menu-item { display: flex; align-items: center; gap: 8px; width: 100%; padding: 7px 12px;
          font-size: 13px; color: var(--text-primary); background: transparent; text-align: left; }
        .menu-item:hover { background: color-mix(in srgb, var(--accent) 10%, transparent); }
        .menu-item--danger { color: var(--err); }
        .menu-item--danger:hover { background: color-mix(in srgb, var(--err) 12%, transparent); }
      `}</style>
    </div>
  );
}
