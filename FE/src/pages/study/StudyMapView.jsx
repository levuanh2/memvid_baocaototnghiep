import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import Tree from "react-d3-tree";
import StudyShell, { EmptyState } from "../../components/study/StudyShell";
import { SkeletonBar } from "../../components/study/StudySkeleton";
import { Icon } from "../../components/ui/Icon";
import Spinner from "../../components/ui/Spinner";
import { useStudyJob } from "../../hooks/useStudyJob";
import { nenChanLan } from "../../utils/wheelGate";
import { LAYOUT_IDS, nhanLayout, thongSoReactD3Tree } from "../../utils/studyMapLayout";
import { docPrefs, writeDocPref } from "../../utils/studyMapPreference";
import { lienQuanCuaNode } from "../../utils/studyMapGraph";
import { diChuyenKetQua, phimTimKiemStudyMap, timStudyMap } from "../../utils/studyMapSearch";
import { exportImage } from "../../utils/studyMapExport";
import { duongDi } from "../../utils/tiepTucHoc";
// Toán zoom + phím tắt THUẦN, không riêng cho mind-elixir (mindmapViewport.js không
// import thư viện nào) — dùng lại nguyên, không viết lại phép kẹp/scale lần hai.
import { formatZoom, nextScale, viewportKeyAction, ZOOM_STEP } from "../../utils/mindmapViewport";
import { useStudyContext } from "../../study/useStudyContext";
import {
  NODE_TYPE_LABEL,
  RELATION_LABEL,
  buildMapTree,
  generateStudyMap,
  getDocument,
  getStudyMap,
  listChunks,
  listStudyMaps,
  moTaLoi,
} from "../../utils/studyApi";
import { laKhongTimThay } from "../../utils/khongTimThay";

// Khớp NGUYÊN VĂN giá trị cứng trước Phase 2 (`zoom={0.8}` / `scaleExtent={{min:0.25,
// max:2}}`) — bật zoom bàn phím không được đổi điểm bắt đầu hay biên kẹp đã có.
const ZOOM_MAC_DINH = 0.8;
const SCALE_MIN = 0.25;
const SCALE_MAX = 2;
const MOBILE_SCALE_MIN = 0.65;

// Bốn loại node là phân tầng THẬT của tài liệu (tài liệu > chương mục > khái
// niệm > ví dụ), nên nét vẽ mã hoá đúng tầng đó chứ không tô cho đẹp: càng gần
// gốc càng đậm và càng to.
//
// SVG `fontSize` cần số thô, không đọc được CSS custom property — nên bốn giá
// trị dưới đây gõ tay, nhưng KHÔNG còn là số tuỳ ý: chúng là px thật của
// title/body/small/caption trong tailwind.config.js (Sprint G), để cây SVG này
// dùng đúng thang chữ với phần còn lại của app, không phải thang riêng của nó.
// eslint-disable-next-line react-refresh/only-export-components
export const STUDY_MAP_MARKS = {
  root:    { r: 9,   fill: "var(--accent)",   stroke: "var(--accent)",        strokeWidth: 2.2, text: 16, weight: 600, maxChars: 30 },
  section: { r: 7,   fill: "var(--bg-card)", stroke: "var(--accent)",        strokeWidth: 2,   text: 14, weight: 600, maxChars: 32 },
  concept: { r: 5,   fill: "var(--bg-card)", stroke: "var(--text-muted)",   strokeWidth: 1.5, text: 13, weight: 500, maxChars: 34 },
  example: { r: 3.5, fill: "var(--bg-base)", stroke: "var(--border-color)", strokeWidth: 1.2, text: 12, weight: 400, maxChars: 36 },
};
const markOf = (t) => STUDY_MAP_MARKS[t] || STUDY_MAP_MARKS.concept;

const graphemes = (value) => {
  const text = String(value ?? "");
  if (typeof Intl?.Segmenter === "function") {
    return [...new Intl.Segmenter("vi", { granularity: "grapheme" }).segment(text)]
      .map(({ segment }) => segment);
  }
  return Array.from(text.normalize("NFC"));
};

// eslint-disable-next-line react-refresh/only-export-components
export function wrapStudyMapLabel(value, { maxChars = 32, maxLines = 3 } = {}) {
  const words = String(value ?? "").trim().split(/\s+/u).filter(Boolean);
  if (!words.length) return [""];
  const lines = [];
  let current = "";
  let truncated = false;
  for (const word of words) {
    const candidate = current ? `${current} ${word}` : word;
    if (graphemes(candidate).length <= maxChars) { current = candidate; continue; }
    if (current) lines.push(current);
    current = word;
    if (lines.length >= maxLines) { truncated = true; break; }
  }
  if (!truncated && current) lines.push(current);
  if (lines.length > maxLines) { lines.length = maxLines; truncated = true; }
  if (truncated) {
    const last = graphemes(lines[maxLines - 1] || current);
    lines[maxLines - 1] = `${last.slice(0, Math.max(1, maxChars - 1)).join("").trimEnd()}…`;
  }
  return lines;
}

export const STUDY_MAP_LIVE_CSS = `
  .study-map-canvas .study-map__link { fill: none !important; transition: stroke 150ms ease, stroke-width 150ms ease; }
  .study-map-canvas .study-map__link--trunk { stroke: var(--accent); stroke-width: 2px; }
  .study-map-canvas .study-map__link--branch { stroke: var(--border-strong); stroke-width: 1.5px; }
  .study-map-canvas .study-map__link--leaf { stroke: var(--border-strong); stroke-width: 1.2px; }
  .study-map-canvas g[data-map-role]:not([data-map-role="root"]):hover .study-map__anchor { fill: var(--bg-hover); }
  .study-map-canvas g[data-map-role]:focus { outline: none; }
  .study-map-canvas g[data-map-role]:focus-visible .study-map__anchor { stroke: var(--accent); stroke-width: 3.5px; }
  .study-map-canvas g[data-map-role]:focus-visible text { text-decoration: underline; }
  .study-map-canvas .study-map__touch-target { display: none; }
  @media (max-width: 767px) { .study-map-canvas .study-map__touch-target { display: block; } }
`;

export default function StudyMapView() {
  const { documentId } = useParams();
  // Study Context (Phase 4A.2) — PHÁT lựa chọn, không thay `selected`/`focusedId`
  // cục bộ ở dưới. `selectedDocument` lưu STEM (không phải document_id UUID): đó là
  // khoá DUY NHẤT mà cả hai thế giới cùng có — Summary (SidebarRight/SummaryModal)
  // chỉ biết stem (`rec.sources`), StudyMap chỉ biết document_id qua route; `doc`
  // (đã fetch qua `getDocument`) mang cả hai, `source_stem` là cầu nối chung.
  const { selectDocument, selectNode } = useStudyContext();
  const [doc, setDoc] = useState(null);
  // W5-2: "Hỏi tài liệu này" — opens the Workspace chat with this document
  // selected. Reuses `duongDi(doc, "chat")` (the one real "open this surface
  // for this doc" function, see utils/tiepTucHoc.js) instead of hand-building
  // the URL -- plain `/app?source=<stem>`, Chat is the default pane so no
  // extra params are needed. `null` (doc missing `document_id`, e.g. still
  // loading) hides the exit instead of ever offering a broken link.
  const linkHoiTaiLieu = useMemo(() => duongDi(doc, "chat"), [doc]);
  const [map, setMap] = useState(null);
  const [chunks, setChunks] = useState(new Map());
  const [selected, setSelected] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  // V93-F5 (P2): the item is not this user's (403) or gone (404).
  const [khongTimThay, setKhongTimThay] = useState(false);
  const [starting, setStarting] = useState(false);
  const [dangDung, setDangDung] = useState(false);
  const canvasRef = useRef(null);
  const [translate, setTranslate] = useState({ x: 120, y: 300 });

  // Layout (Phase 2 #1) — id RENDERER-ĐỘC-LẬP, đọc tuỳ chọn đã lưu của CHÍNH tài liệu
  // này. Lazy init đọc ngay lần render đầu (không nhấp nháy về mặc định rồi mới nhảy
  // sang layout đã chọn); effect bên dưới đọc LẠI khi `documentId` đổi mà component
  // không remount — `load()` ở trên đã đổi khoá theo đúng cách này rồi.
  const [layoutId, setLayoutId] = useState(
    () => docPrefs(window.localStorage, documentId).layout);
  useEffect(() => {
    setLayoutId(docPrefs(window.localStorage, documentId).layout);
  }, [documentId]);
  const doiLayout = useCallback((id) => {
    setLayoutId(id);
    writeDocPref(window.localStorage, documentId, { layout: id });
  }, [documentId]);

  // Trình chiếu (Phase 2 #9) — cùng khoá lưu trữ và cùng nhịp đọc-lại-khi-đổi-tài-liệu
  // với layout ở trên, không phải một cơ chế riêng.
  const [trinhChieu, setTrinhChieu] = useState(
    () => docPrefs(window.localStorage, documentId).presentation);
  useEffect(() => {
    setTrinhChieu(docPrefs(window.localStorage, documentId).presentation);
  }, [documentId]);
  const doiTrinhChieu = useCallback((v) => {
    setTrinhChieu(v);
    writeDocPref(window.localStorage, documentId, { presentation: v });
  }, [documentId]);

  // Focus mode (Phase 2 #4) — click một node vừa CHỌN (bảng chi tiết, hành vi cũ)
  // vừa FOCUS (làm mờ nhánh không liên quan). Cùng một cú bấm, hai việc bổ sung
  // nhau, không phải hai cử chỉ tranh nhau.
  const [focusedId, setFocusedId] = useState(null);
  const focusInfo = useMemo(
    () => (focusedId ? lienQuanCuaNode(focusedId, map?.nodes) : null), [focusedId, map]);
  const boFocus = useCallback(() => setFocusedId(null), []);

  // Tìm kiếm (Phase 2 #6). `ketQuaTho` tính lại mỗi lần gõ (44 node hiện tại rẻ tới
  // mức không cần debounce; sơ đồ lớn hơn nhiều thì thêm debounce ở ĐÂY mà không đổi
  // hình dạng state phía dưới). `chiSoTim` là state RIÊNG cho mũi tên di chuyển được
  // mà không phải tính lại danh sách khớp — gộp lại thành `ketQuaTim` để nơi dùng chỉ
  // thấy đúng MỘT mô hình {matches, activeIndex, total}.
  const [truyVan, setTruyVan] = useState("");
  const [chiSoTim, setChiSoTim] = useState(0);
  const ketQuaTho = useMemo(() => timStudyMap(map?.nodes, truyVan), [map, truyVan]);
  // Không có khớp nào thì `ketQuaTho.activeIndex` đã đúng là -1 — không đụng vào.
  // Có khớp thì kẹp `chiSoTim` (có thể lệch khỏi phạm vi mới sau khi truy vấn đổi
  // số lượng khớp) về đúng vòng bằng chính công thức `diChuyenKetQua` dùng cho
  // mũi tên, không viết lại phép chia dư ở đây lần nữa.
  const ketQuaTim = useMemo(() => (ketQuaTho.total
    ? diChuyenKetQua({ ...ketQuaTho, activeIndex: chiSoTim }, 0)
    : ketQuaTho), [ketQuaTho, chiSoTim]);
  const nodeIdChon = ketQuaTim.activeIndex >= 0 ? ketQuaTim.matches[ketQuaTim.activeIndex] : null;
  const tapKhopTim = useMemo(() => new Set(ketQuaTim.matches), [ketQuaTim]);

  const doiTruyVan = useCallback((q) => { setTruyVan(q); setChiSoTim(0); }, []);

  const xuLyPhimTim = useCallback((e) => {
    const kq = phimTimKiemStudyMap(e);
    if (!kq) return;
    e.preventDefault();
    if (kq.loai === "tiep") setChiSoTim((i) => diChuyenKetQua({ ...ketQuaTho, activeIndex: i }, 1).activeIndex);
    else if (kq.loai === "truoc") setChiSoTim((i) => diChuyenKetQua({ ...ketQuaTho, activeIndex: i }, -1).activeIndex);
    else if (kq.loai === "xoa") doiTruyVan("");
    else if (kq.loai === "nhay" && nodeIdChon) {
      // "Nhảy" KHÔNG cuộn/căn giữa camera tới node — react-d3-tree v3.6.6 không có
      // API pan-tới-node công khai, và giả lập bằng cách sửa `__rd3t` nội bộ là đúng
      // thứ approval của phase này cấm ("không vá bằng cách sửa nội bộ thư viện").
      // Thay vào đó: chọn node để mở bảng chi tiết (đọc được nội dung ngay cả khi
      // node đang nằm trong nhánh còn gập) VÀ focus nó (làm nổi bật đường tổ tiên).
      const n = (map?.nodes || []).find((x) => x.node_id === nodeIdChon);
      if (n) { setSelected(n); setFocusedId(n.node_id); }
    }
  }, [nodeIdChon, map, ketQuaTho, doiTruyVan]);

  // Zoom bàn phím (Phase 2 #12) — trước Phase 2, phóng to/nhỏ CHỈ qua Ctrl+lăn (chuột).
  // `zoom` của react-d3-tree LÀ điều khiển được sau khi mount: `componentDidUpdate` so
  // `props.zoom` với giá trị cũ và tự re-bind d3-zoom nếu khác (verified
  // node_modules/react-d3-tree/lib/esm/Tree/index.js) — không phải chỉ đọc lúc mount
  // như JSDoc gợi ý. `onUpdate` đọc NGƯỢC lại scale thật (kể cả khi người dùng tự lăn
  // chuột) để bước bấm phím tiếp theo tính từ đúng vị trí hiện tại, không phải giá trị
  // state đã cũ.
  const [zoom, setZoom] = useState(ZOOM_MAC_DINH);
  const onTreeUpdate = useCallback(({ zoom: z }) => {
    if (Number.isFinite(z)) setZoom((prev) => (Math.abs(prev - z) > 0.001 ? z : prev));
  }, []);
  const zoomBy = useCallback((delta) => {
    setZoom((z) => nextScale(z, delta, { min: SCALE_MIN, max: SCALE_MAX }));
  }, []);
  const zoomReset = useCallback(() => setZoom(ZOOM_MAC_DINH), []);

  useEffect(() => {
    const onKey = (e) => {
      const ae = document.activeElement;
      const isEditing = Boolean(ae && /^(INPUT|TEXTAREA|SELECT)$/.test(ae.tagName));
      const action = viewportKeyAction(e, { isEditing });
      if (!action || action === "fit") return;   // "fit" (F) không có tương đương react-d3-tree
      e.preventDefault();
      if (action === "in") zoomBy(ZOOM_STEP);
      else if (action === "out") zoomBy(-ZOOM_STEP);
      else if (action === "reset") zoomReset();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [zoomBy, zoomReset]);

  // Xuất ảnh (Phase 2 #10) — bọc trong `studyMapExport.js`, trang này không biết
  // "snapdom" tồn tại. `element` là `.map-canvas`-tương-đương ở đây: chính `canvasRef`,
  // vì react-d3-tree vẽ trọn SVG trong container đó, không có lớp con cần nhắm riêng
  // như `mind.map` của mind-elixir.
  const [dangXuat, setDangXuat] = useState(false);
  const dangXuatRef = useRef(false);
  const [loiXuat, setLoiXuat] = useState(null);
  const xuatAnh = useCallback(async (format, { transparent = false } = {}) => {
    // The ref, not `dangXuat` (state), stops a second activation in the same tick from
    // capturing and downloading the image twice.
    if (!canvasRef.current || dangXuatRef.current) return;
    dangXuatRef.current = true;
    setDangXuat(true);
    setLoiXuat(null);
    try {
      const nen = getComputedStyle(document.documentElement).getPropertyValue("--bg-base").trim()
        || "#ECE7DB";
      await exportImage(canvasRef.current, {
        title: doc?.title || doc?.filename, format, transparent, nenMacDinh: nen, scale: 2,
      });
    } catch (err) {
      setLoiXuat(moTaLoi(err, "Không xuất được ảnh."));
    } finally {
      dangXuatRef.current = false;
      setDangXuat(false);
    }
  }, [doc]);

  // W5-2: one "Xuất" menu instead of three separate buttons (PNG/PNG trong
  // suốt/SVG) — same `xuatAnh` handlers, same formats, just grouped. Same
  // outside-click/Escape/focus-restore contract as StudyToolsMenu.jsx's menu
  // (not reused directly: that component owns its own fixed `TOOLS` list and
  // mobile-only rendering, unrelated to this toolbar).
  const [xuatOpen, setXuatOpen] = useState(false);
  const xuatTriggerRef = useRef(null);
  const xuatMenuRef = useRef(null);
  useEffect(() => {
    if (!xuatOpen) return undefined;
    const onPointerDown = (e) => {
      if (xuatMenuRef.current?.contains(e.target) || xuatTriggerRef.current?.contains(e.target)) return;
      setXuatOpen(false);
    };
    const onKeyDown = (e) => {
      if (e.key !== "Escape") return;
      e.stopPropagation(); // don't also trigger the page's own Esc handler (thoát trình chiếu/focus) below
      setXuatOpen(false);
      xuatTriggerRef.current?.focus();
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown, { capture: true });
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown, { capture: true });
    };
  }, [xuatOpen]);

  // The document this page shows NOW. Every load is tied to the document it was started for:
  // going A -> B while A is slow used to let A's answer land last and draw A's map under B's URL.
  const docIdRef = useRef(documentId);
  docIdRef.current = documentId;
  // Set again inside the effect: StrictMode runs the cleanup once without a new render.
  useEffect(() => { docIdRef.current = documentId; return () => { docIdRef.current = null; }; }, [documentId]);

  const openMap = useCallback(async (mapId, documentIdForChunks) => {
    const stale = () => docIdRef.current !== documentIdForChunks;
    const body = await getStudyMap(mapId);
    if (stale()) return;
    setMap(body);
    // Đoạn nguồn lấy một lần cho cả sơ đồ; node chỉ giữ chunk_id.
    try {
      const list = await listChunks(documentIdForChunks);
      if (stale()) return;
      setChunks(new Map(list.map((c) => [c.chunk_id, c])));
    } catch {
      // Không có đoạn nguồn thì sơ đồ vẫn xem được — chỉ mất phần trích dẫn.
    }
  }, []);

  const job = useStudyJob({
    onDone: (result) => {
      if (result?.map_id) openMap(result.map_id, documentId).catch(() => {});
    },
  });

  // A job still polling belongs to the document it was started for. `useStudyJob` calls the
  // newest `onDone`, so without this A's finished map was opened on document B.
  const resetJob = job.reset;
  useEffect(() => { resetJob(); }, [documentId, resetJob]);

  const load = useCallback(async () => {
    const stale = () => docIdRef.current !== documentId;
    setLoading(true);
    setError(null); setKhongTimThay(false);
    try {
      const [d, maps] = await Promise.all([getDocument(documentId), listStudyMaps(documentId)]);
      if (stale()) return;
      setDoc(d);
      selectDocument(d?.source_stem || null, { source: "mindmap" });
      const newest = maps.find((m) => m.status === "completed") || null;
      if (newest) await openMap(newest.map_id, documentId);
      else setMap(null);
      if (stale()) return;
      // Có job đang dựng (tab khác, hoặc vừa F5) mà trang hiện "Chưa dựng sơ đồ cho
      // tài liệu này" kèm nút mời dựng thì người dùng bấm, và job thứ hai tranh slot
      // LLM với job thứ nhất.
      setDangDung(Boolean(maps.find((m) => m.status === "processing" || m.status === "pending")));
    } catch (e) {
      if (!stale()) { setKhongTimThay(laKhongTimThay(e)); setError(moTaLoi(e, "Không tải được sơ đồ kiến thức.")); }
    } finally {
      if (!stale()) setLoading(false);
    }
  }, [documentId, openMap, selectDocument]);

  useEffect(() => { load(); }, [load]);

  // Điểm neo phụ thuộc HƯỚNG: cây ngang neo mép trái - giữa chiều cao (gốc mọc sang
  // phải); cây dọc neo giữa chiều rộng - gần đỉnh (gốc mọc xuống dưới). Dùng công
  // thức của cây ngang cho cây dọc thì gốc kẹt ở giữa-trái, quá nửa khung trống phía
  // trên — đúng loại lỗi "layout đổi nhưng khung nhìn thì không" nếu bỏ qua bước này.
  const rd3tProps = useMemo(
    () => thongSoReactD3Tree(layoutId, map?.nodes), [layoutId, map]);
  // Chỉ neo lại khi HƯỚNG đổi thật (đổi step→diagonal giữ nguyên khung nhìn) — trừ
  // `trinhChieu`: bật/tắt trình chiếu đổi HẲN kích thước khung (`calc(100vh-120px)`
  // so với `min(70vh,640px)`), không neo lại thì góc neo cũ trỏ vào toạ độ đã hết
  // đúng trên khung mới.
  useEffect(() => {
    const el = canvasRef.current;
    if (!el || !map) return;
    const { width, height } = el.getBoundingClientRect();
    setTranslate(rd3tProps.orientation === "vertical"
      ? { x: width / 2, y: Math.min(80, height * 0.12) }
      : { x: Math.min(160, width * 0.18), y: height / 2 });
    // Sprint I fix (P1-4): `nodeSize={{x:300,...}}` below costs `300 * zoom`
    // screen-px per tree depth regardless of viewport width — at the fixed
    // default zoom (0.8) that's 240px/level, leaving a ~390px mobile canvas
    // room for barely one level before branch labels run off-screen. Narrow
    // the zoom proportionally on small containers only; desktop/tablet
    // (>=500px) keep the exact existing default, untouched.
    if (width < 500) {
      setZoom(Math.max(MOBILE_SCALE_MIN, (width / 500) * ZOOM_MAC_DINH));
    }
    // Round 4: `loading` IS a needed dep, not an oversight — `StudyShell` unmounts
    // this canvas (hence `canvasRef.current === null`) for every render where
    // `loading` is still true. `map` is set a render (sometimes more) BEFORE
    // `loading` flips to false (separate `setState` calls inside `load()`'s async
    // body — `openMap`'s own await splits the commit), so the very first commit
    // where `el` exists has nothing left to change in `map`/`orientation`/
    // `trinhChieu`, and without `loading` here the effect never fires again —
    // zoom/translate silently keep their initial defaults forever. Verified via
    // live browser repro (fixture harness): identical code minus this dep never
    // applied the narrow-canvas zoom at 390px, confirmed by watching the actual
    // SVG `transform` attribute stay at the default the whole time.
  }, [map, rd3tProps.orientation, trinhChieu, loading]);

  // Trả con lăn về cho TRANG. d3-zoom (do react-d3-tree gắn lên <svg> con) nghe `wheel`
  // rồi preventDefault, mà canvas cao 70vh nên con trỏ gần như luôn nằm trên nó — kết
  // quả là trang sơ đồ không bao giờ cuộn được. Nghe ở pha CAPTURE để chạy TRƯỚC d3, và
  // chỉ stopPropagation; KHÔNG preventDefault, vì đó chính là thứ trình duyệt cần để cuộn.
  useEffect(() => {
    const el = canvasRef.current;
    if (!el) return undefined;
    const chan = (e) => { if (nenChanLan(e)) e.stopPropagation(); };
    el.addEventListener("wheel", chan, { capture: true });
    return () => el.removeEventListener("wheel", chan, { capture: true });
  }, [map]);

  // Esc — khi bàn phím KHÔNG ở ô tìm kiếm (ô đó tự xử lý Esc riêng, cùng lúc với việc
  // điều hướng kết quả): thoát trình chiếu TRƯỚC (trạng thái "to" nhất, giống đóng một
  // lớp phủ), rồi mới tới xoá focus. Trang này trước Phase 2 không có phím tắt nào,
  // nên đây không đụng vào hành vi Esc nào đã có.
  useEffect(() => {
    if (!trinhChieu && !focusedId) return undefined;
    const onKey = (e) => {
      if (e.key !== "Escape") return;
      const ae = document.activeElement;
      if (ae && /^(INPUT|TEXTAREA|SELECT)$/.test(ae.tagName)) return;
      if (trinhChieu) doiTrinhChieu(false);
      else setFocusedId(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [focusedId, trinhChieu, doiTrinhChieu]);

  // Bản đồ MỚI (tải lần đầu hoặc "Dựng lại") có tập node_id khác — focus/tìm kiếm cũ
  // trỏ vào id không còn tồn tại thì focus sẽ làm mờ HẾT (không node nào khớp `all`),
  // trông như sơ đồ vỡ. Dọn theo đúng mốc `map` đổi, không đợi người dùng tự bấm "Bỏ
  // focus" sau một lần dựng lại.
  useEffect(() => {
    setFocusedId(null);
    setTruyVan("");
    setChiSoTim(0);
  }, [map]);

  const tree = useMemo(() => buildMapTree(map?.nodes), [map]);
  const nodeById = useMemo(
    () => new Map((map?.nodes || []).map((n) => [n.node_id, n])),
    [map],
  );

  // Cạnh chéo không vẽ trên cây (cây là cây, cung chéo làm rối layout) — hiện ở
  // bảng bên khi node được chọn có liên kết ngang.
  const edgesOf = useCallback(
    (nodeId) => (map?.edges || []).filter(
      (e) => e.source_node_id === nodeId || e.target_node_id === nodeId,
    ),
    [map],
  );

  // Synchronous lock: `starting` is state, so a double click would enqueue two generation jobs.
  const buildStartingRef = useRef(false);
  const build = async ({ force = false } = {}) => {
    if (buildStartingRef.current) return;
    buildStartingRef.current = true;
    setStarting(true);
    setError(null);
    try {
      const body = await generateStudyMap(documentId, { force });
      // Asked for another document meanwhile: its job must not be tracked on this one.
      if (docIdRef.current !== documentId) return;
      if (body?.job_id) job.start(body.job_id);
      else if (body?.map_id) await openMap(body.map_id, documentId);
      // FE#18: không có nhánh này thì response thiếu cả hai khoá = nút hết quay và
      // TUYỆT ĐỐI không có gì xảy ra, không một chữ nào.
      else setError("Máy chủ không trả về sơ đồ hay mã tiến trình nào. Thử lại.");
    } catch (e) {
      setError(moTaLoi(e, "Không tạo được sơ đồ kiến thức."));
    } finally {
      buildStartingRef.current = false;
      setStarting(false);
    }
  };

  const renderNode = useCallback(
    ({ nodeDatum, toggleNode }) => {
      const attrs = nodeDatum.attributes || {};
      const m = markOf(attrs.node_type);
      const isSel = selected && attrs.node_id === selected.node_id;
      const isMatch = attrs.node_id && tapKhopTim.has(attrs.node_id);
      const isActiveMatch = attrs.node_id && attrs.node_id === nodeIdChon;
      // Focus: không có focus nào ⇒ mọi node sáng bình thường (không phải mờ-hết-rồi-
      // không-ai-sáng). Có focus ⇒ chỉ tổ tiên/chính node/hậu duệ giữ độ sáng đầy đủ.
      const daMo = !focusInfo || focusInfo.all.has(attrs.node_id);
      // Cây mở sẵn ở tầng 1, nên MỘT cú bấm phải làm cả hai việc: chọn node để
      // đọc chi tiết, và bung/thu nhánh — VÀ (Phase 2 #4) focus nó, làm nổi bật
      // đường tổ tiên/hậu duệ — VÀ (Phase 4A.2) phát lên Study Context, để module
      // khác (khi cùng mở) biết node nào đang được xem. Bốn việc, một cử chỉ.
      //
      // Phase 4B #3, CỐ Ý KHÔNG làm: đóng thêm `selectTopic`/`selectEntity` khi bấm
      // node. `doc` ở trang này tới từ `getDocument()` → `/api/documents/<id>` →
      // `_doc_public()`, và `_doc_public()` KHÔNG có khối `knowledge` (đọc thẳng
      // main.py: khối đó "cần hai lượt đọc kho, chỉ /api/library mới đáng trả giá
      // đó") — nghĩa là trang này không có `doc.knowledge.topics` để đối chiếu tên
      // node với tên chủ đề. Suy chủ đề từ node ở ĐÂY cần một lượt gọi MỚI (cấm) hoặc
      // một trường BE mới (cấm). Không có ánh xạ thật thì không bịa — đúng yêu cầu
      // "if mappings do not exist, say so. Do NOT invent mappings."
      const hasBranch = Boolean(nodeDatum.children?.length || nodeDatum._children?.length);
      const hiddenChildCount = nodeDatum.__rd3t?.collapsed
        ? (nodeDatum.children?.length || nodeDatum._children?.length || 0)
        : 0;
      const labelLines = wrapStudyMapLabel(nodeDatum.name, { maxChars: m.maxChars, maxLines: 3 });
      // Product Experience Redesign, StudyMap "Start Here" — Spark Effect: an inert
      // map on load has nothing inviting the first click, so nothing sparks
      // exploration. A soft pulsing ring on the (real, always-present) root node
      // gives that entry point without touching layout or requiring new data.
      // Disappears the moment ANY node is picked — it is an invitation, not a badge.
      const isSparkRoot = !selected && attrs.node_type === "root";
      const onPick = () => {
        if (attrs.node_id) {
          setSelected(attrs);
          setFocusedId(attrs.node_id);
          selectNode(attrs.node_id, { source: "mindmap", label: nodeDatum.name });
        }
        if (hasBranch) toggleNode();
      };
      return (
        // Keyboard: the node is the page's main content, so it takes focus and Enter/Space do
        // what a click does. Without this the map could only be read with a pointer.
        <g onClick={onPick} data-map-role={attrs.node_type || "concept"}
           tabIndex={0} role="button" aria-label={nodeDatum.name}
           aria-pressed={isSel ? "true" : "false"}
           aria-expanded={hasBranch ? (nodeDatum.__rd3t?.collapsed ? "false" : "true") : undefined}
           onKeyDown={(e) => {
             if (e.key !== "Enter" && e.key !== " ") return;
             e.preventDefault();
             onPick();
           }}
           data-selected={isSel ? "true" : undefined}
           data-search-match={isMatch ? (isActiveMatch ? "active" : "match") : undefined}
           style={{ cursor: "pointer", opacity: daMo ? 1 : 0.22 }}>
          <circle r={22} fill="transparent" stroke="none" className="study-map__touch-target" />
          {isSel && (
            <circle r={m.r + 4} fill="none" stroke="var(--accent-subtle)" strokeWidth={3}
                    className="study-map__selection-aura" />
          )}
          <circle
            r={m.r}
            fill={m.fill}
            stroke={isActiveMatch ? "var(--accent)" : isSel ? "var(--accent)" : m.stroke}
            strokeWidth={isActiveMatch ? 3.5 : isSel ? 2.5 : m.strokeWidth}
            className="study-map__anchor"
          />
          {/* Khớp tìm kiếm (không phải kết quả đang chọn): vòng ngoài mảnh, để phân
              biệt "có khớp" khỏi "đang xem" (viền accent đậm ở trên). */}
          {isMatch && !isActiveMatch && (
            <circle r={m.r + 3} fill="none" stroke="var(--accent)" strokeWidth={1.2}
                    strokeDasharray="2 2" />
          )}
          {isSparkRoot && (
            // motion-safe: Tailwind variant — this project's reduced-motion rules are
            // per-class opt-outs (index.css), not global; raw animate-pulse would skip
            // prefers-reduced-motion entirely. Ring shape (not color alone) carries the
            // cue, so it still reads under color-vision deficiency with motion off.
            <circle r={m.r + 5} fill="none" stroke="var(--accent)" strokeWidth={1.5}
                    opacity={0.55} className="motion-safe:animate-pulse" />
          )}
          {/* Nhánh đang thu: chấm đặc bên trong = "còn nội dung bên dưới".
              Không có dấu này thì lá và nhánh đã thu trông y hệt nhau. */}
          {nodeDatum.__rd3t?.collapsed && (
            <>
              <circle r={Math.max(2, m.r - 3)} fill="var(--accent)" opacity="0.8"
                      className="study-map__collapse-dot" />
              {hiddenChildCount > 0 && (
                <text x={m.r + 5} y={m.r + 10} fontSize="9" fontWeight="600"
                      fill="var(--text-muted)" aria-hidden="true">+{hiddenChildCount}</text>
              )}
            </>
          )}
          <text
            x={m.r + 7}
            // Nhãn nằm TRÊN node, không nằm ngang: link `step` chạy ngang đúng
            // tầm tâm node nên chữ đặt ngang sẽ bị gạch xuyên qua.
            y={-9}
            style={{
              fontSize: m.text,
              fontWeight: m.weight,
              fill: "var(--text-primary)",
              // Viền cùng màu nền vẽ TRƯỚC chữ = quầng che nét link cắt ngang.
              fontFamily: "var(--font-display)",
              paintOrder: "stroke",
              stroke: "var(--bg-card)",
              strokeWidth: 3.5,
              strokeLinejoin: "round",
            }}
          >
            {labelLines.map((line, index) => (
              <tspan key={`${line}-${index}`} x={m.r + 7}
                     dy={index === 0 ? 0 : m.text * 1.25}>{line}</tspan>
            ))}
          </text>
        </g>
      );
    },
    [selected, focusInfo, tapKhopTim, nodeIdChon, selectNode],
  );

  const counts = useMemo(() => {
    const c = {};
    for (const n of map?.nodes || []) c[n.node_type] = (c[n.node_type] || 0) + 1;
    return c;
  }, [map]);

  return (
    <StudyShell
      practiceTo={!loading && !error && selected && map?.map_id
        ? `/app/study/quiz/new?${new URLSearchParams({ document: documentId, map: map.map_id, node: selected.node_id })}`
        : undefined}
      eyebrow="Bản đồ kiến thức"
      title={doc?.title || doc?.filename || "Bản đồ kiến thức"}
      subtitle={map ? null : "Hệ thống đọc tài liệu và dựng cây khái niệm để bạn thấy được cấu trúc."}
      backTo="/app/study"
      backLabel="Về Thư viện"
      breadcrumbDocumentLabel={doc?.title || doc?.filename}
      loading={loading}
      skeleton={<StudyMapViewSkeleton />}
      error={error && !map ? error : null}
      notFound={khongTimThay && Boolean(error)}
      onRetry={load}
      width="max-w-[1400px]"
      actions={
        <>
          {/* W5-2: found live at 390px -- "Hỏi tài liệu này" (longer than the
              old "Về nguồn") plus "Dựng lại", both `shrink-0` next to the
              back link, squeezed the title column to near-zero width (it
              wrapped letter-by-letter instead of truncating). Icon-only
              below `sm`, same as this app's other compact header controls
              (e.g. MainLayout's `.mobile-context`) -- `aria-label` keeps the
              accessible name regardless of the visually-hidden span. */}
          {linkHoiTaiLieu && (
            <Link to={linkHoiTaiLieu} className="btn-secondary text-small inline-flex items-center gap-1.5"
                  aria-label="Hỏi tài liệu này" title="Mở tài liệu này trong Phòng đọc để hỏi AI">
              <Icon name="MessageSquare" size={14} /> <span className="hidden sm:inline">Hỏi tài liệu này</span>
            </Link>
          )}
          {map && (
            <button
              type="button"
              className="btn-secondary text-small inline-flex items-center gap-1.5"
              disabled={starting || job.running}
              aria-label="Dựng lại"
              onClick={() => build({ force: true })}
            >
              {starting || job.running ? <Spinner size={13} /> : <Icon name="RotateCcw" size={14} />} <span className="hidden sm:inline">Dựng lại</span>
            </button>
          )}
        </>
      }
    >
      {job.jobId && job.running && (
        <section className="surface-card mb-5">
          <div className="flex items-center gap-2.5 mb-2.5">
            <Spinner size={14} />
            <span className="text-body text-text-secondary flex-1">
              {job.status?.current_node || "Đang dựng sơ đồ"} · {job.status?.progress ?? 0}%
            </span>
            <button type="button" className="btn-secondary text-small" onClick={job.cancel}>
              Huỷ
            </button>
          </div>
          <div className="progress-track">
            <div className="progress-fill" style={{ width: `${job.status?.progress ?? 0}%` }} />
          </div>
          <p className="text-small text-text-muted mt-2.5">
            Tài liệu dài mất vài phút. Bạn có thể rời trang, sơ đồ vẫn được dựng tiếp.
          </p>
        </section>
      )}

      {job.error && (
        <div className="surface-card !p-3.5 mb-5 flex items-center gap-2.5">
          <Icon name="AlertCircle" size={15} style={{ color: "var(--err)" }} />
          <span className="text-body flex-1" style={{ color: "var(--err)" }}>{job.error}</span>
          <button type="button" className="btn-secondary text-small" onClick={job.reset}>Đóng</button>
        </div>
      )}

      {loiXuat && (
        <div role="alert" className="surface-card !p-3.5 mb-5 flex items-center gap-2.5">
          <Icon name="AlertCircle" size={15} style={{ color: "var(--err)" }} />
          <span className="text-body flex-1" style={{ color: "var(--err)" }}>{loiXuat}</span>
          <button type="button" className="btn-secondary text-small" onClick={() => setLoiXuat(null)}>Đóng</button>
        </div>
      )}

      {!map && !job.running && dangDung ? (
        <EmptyState
          icon="Clock"
          title="Bản đồ kiến thức đang được dựng"
          hint="Một tiến trình dựng sơ đồ cho tài liệu này đang chạy (có thể từ tab khác). Bấm dựng thêm sẽ tạo job thứ hai tranh cùng một chỗ xử lý."
          action={
            <button type="button" className="btn-secondary text-small mt-1" onClick={load}>
              Kiểm tra lại
            </button>
          }
        />
      ) : !map && !job.running ? (
        <EmptyState
          icon="Network"
          title="Tài liệu này chưa có bản đồ kiến thức"
          hint="Bản đồ kiến thức tách tài liệu thành cây khái niệm, mỗi khái niệm neo về đúng đoạn văn sinh ra nó. Khác với sơ đồ tư duy (sắp xếp ý chính): tài liệu có sơ đồ tư duy vẫn cần dựng bản đồ này riêng."
          action={
            <button
              type="button"
              className="btn-seal text-small mt-1 inline-flex items-center gap-2"
              disabled={starting}
              onClick={() => build()}
            >
              {starting ? <><Spinner size={13} /> Đang bắt đầu…</> : "Dựng bản đồ kiến thức"}
            </button>
          }
        />
      ) : map ? (
        <>
          {/* Trình chiếu (Phase 2 #9): ẩn số liệu/thanh công cụ/bảng chi tiết, CHỈ còn
              sơ đồ. Không đụng tới chrome của StudyShell (tiêu đề/back/"Dựng lại") —
              đó là khung điều hướng dùng chung cho mọi trang study, không phải thứ
              trang này sở hữu để tắt riêng. */}
          {!trinhChieu && (
            <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 mb-4 font-mono text-caption text-text-muted">
              {["root", "section", "concept", "example"].map((t) =>
                counts[t] ? (
                  <span key={t} className="inline-flex items-center gap-1.5">
                    <span
                      className="inline-block rounded-full"
                      style={{
                        width: markOf(t).r * 1.6, height: markOf(t).r * 1.6,
                        background: markOf(t).fill,
                        boxShadow: `inset 0 0 0 1.5px ${markOf(t).stroke}`,
                      }}
                    />
                    {counts[t]} {NODE_TYPE_LABEL[t]?.toLowerCase()}
                  </span>
                ) : null,
              )}
              {map.edges?.length > 0 && <span>· {map.edges.length} liên kết ngang</span>}
            </div>
          )}

          {!trinhChieu && !selected && (
            <div className="surface-card !p-2.5 mb-3 inline-flex items-center gap-2 text-small text-text-secondary">
              <Icon name="MousePointerClick" size={14} className="text-accent flex-shrink-0" />
              Bắt đầu từ đây — bấm vào nút gốc (node lớn nhất) để xem chi tiết và mở nhánh.
            </div>
          )}

          {!trinhChieu && (
            <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
              <div className="hidden lg:block coord text-text-muted">
                Ctrl + lăn để phóng sơ đồ · lăn thường để cuộn trang · kéo để di chuyển
              </div>
              <div className="ml-auto flex flex-wrap items-center gap-2">
                <div className="flex items-center gap-0.5">
                  <button type="button" onClick={() => zoomBy(-ZOOM_STEP)}
                          aria-label="Thu nhỏ" title="Thu nhỏ (−)"
                          className="p-1.5 rounded hover:bg-[var(--bg-hover)] text-text-secondary">
                    <Icon name="ZoomOut" size={14} />
                  </button>
                  <button type="button" onClick={zoomReset}
                          aria-label="Đặt lại thu phóng" title="Đặt lại thu phóng (0)"
                          className="px-1 py-1 rounded hover:bg-[var(--bg-hover)] font-mono text-caption tabular-nums text-text-secondary min-w-[38px]">
                    {formatZoom(zoom)}
                  </button>
                  <button type="button" onClick={() => zoomBy(ZOOM_STEP)}
                          aria-label="Phóng to" title="Phóng to (+)"
                          className="p-1.5 rounded hover:bg-[var(--bg-hover)] text-text-secondary">
                    <Icon name="ZoomIn" size={14} />
                  </button>
                </div>
                {focusedId && (
                  <button type="button" onClick={boFocus}
                          className="pill-action !py-1 !text-caption inline-flex items-center gap-1">
                    <Icon name="X" size={12} /> Bỏ focus
                  </button>
                )}
                <div className="relative">
                  <Icon name="Search" size={13}
                        className="absolute left-2 top-1/2 -translate-y-1/2 text-text-muted" />
                  <input
                    type="text"
                    value={truyVan}
                    onChange={(e) => doiTruyVan(e.target.value)}
                    onKeyDown={xuLyPhimTim}
                    placeholder="Tìm theo tên khái niệm…"
                    aria-label="Tìm trong sơ đồ kiến thức"
                    className="rounded-[6px] border pl-7 pr-2 py-1 text-small bg-transparent w-[190px]"
                    style={{ borderColor: "var(--border-color)" }}
                  />
                </div>
                {truyVan && (
                  <span className="text-caption text-text-muted tabular-nums" aria-live="polite">
                    {ketQuaTim.total
                      ? `${ketQuaTim.activeIndex + 1}/${ketQuaTim.total}`
                      : "Không có kết quả"}
                  </span>
                )}
                <label className="flex items-center gap-1.5 text-small text-text-secondary">
                  Bố cục
                  <select
                    value={layoutId}
                    onChange={(e) => doiLayout(e.target.value)}
                    aria-label="Bố cục sơ đồ"
                    className="rounded-[6px] border px-2 py-1 text-small bg-transparent"
                    style={{ borderColor: "var(--border-color)" }}
                  >
                    {LAYOUT_IDS.map((id) => (
                      <option key={id} value={id}>{nhanLayout(id)}</option>
                    ))}
                  </select>
                </label>
                <div className="relative">
                  <button type="button" ref={xuatTriggerRef}
                          onClick={() => setXuatOpen((v) => !v)}
                          disabled={dangXuat}
                          aria-haspopup="menu" aria-expanded={xuatOpen} aria-controls="study-map-export-menu"
                          title="Xuất sơ đồ"
                          className="pill-action !py-1 !text-caption inline-flex items-center gap-1 disabled:opacity-50">
                    {dangXuat ? <Spinner size={11} /> : <Icon name="Download" size={12} />} Xuất
                    <Icon name="ChevronDown" size={12} />
                  </button>
                  {xuatOpen && (
                    <div ref={xuatMenuRef} id="study-map-export-menu" role="menu" aria-label="Xuất sơ đồ"
                         className="absolute right-0 top-full mt-1 z-20 min-w-[200px] rounded-[8px] border py-1 shadow-card-hover"
                         style={{ borderColor: "var(--border-color)", background: "var(--bg-elevated)" }}>
                      <button type="button" role="menuitem"
                              className="w-full text-left px-3 py-1.5 text-small text-text-primary hover:bg-[var(--bg-hover)] flex items-center gap-2"
                              onClick={() => { setXuatOpen(false); xuatAnh("png"); }}>
                        <Icon name="Download" size={13} /> PNG
                      </button>
                      <button type="button" role="menuitem"
                              className="w-full text-left px-3 py-1.5 text-small text-text-primary hover:bg-[var(--bg-hover)] flex items-center gap-2"
                              onClick={() => { setXuatOpen(false); xuatAnh("png", { transparent: true }); }}>
                        <Icon name="Download" size={13} /> PNG nền trong suốt
                      </button>
                      <button type="button" role="menuitem"
                              className="w-full text-left px-3 py-1.5 text-small text-text-primary hover:bg-[var(--bg-hover)] flex items-center gap-2"
                              onClick={() => { setXuatOpen(false); xuatAnh("svg"); }}>
                        <Icon name="Download" size={13} /> SVG
                      </button>
                    </div>
                  )}
                </div>
                <button type="button" onClick={() => doiTrinhChieu(true)}
                        title="Chế độ trình chiếu (Esc để thoát)"
                        className="pill-action !py-1 !text-caption inline-flex items-center gap-1">
                  <Icon name="Maximize" size={12} /> Trình chiếu
                </button>
              </div>
            </div>
          )}

          <div className={`flex gap-4 items-start ${trinhChieu ? "" : "flex-col lg:flex-row"}`}>
            <div
              ref={canvasRef}
              className="surface-card study-map-canvas !p-0 overflow-hidden w-full relative"
              style={{ height: trinhChieu ? "calc(100vh - 120px)" : "min(70vh, 640px)",
                       flex: trinhChieu ? "1 1 auto" : undefined,
                       backgroundColor: "var(--bg-base)",
                       backgroundImage: "radial-gradient(circle, color-mix(in srgb, var(--border-strong), transparent 68%) 1px, transparent 1px)",
                       backgroundSize: "24px 24px" }}
            >
              <style>{STUDY_MAP_LIVE_CSS}</style>
              {tree && (
                <Tree
                  data={tree}
                  orientation={rd3tProps.orientation}
                  translate={translate}
                  nodeSize={{ x: 300, y: 42 }}
                  separation={{ siblings: 1, nonSiblings: 1.25 }}
                  zoom={zoom}
                  scaleExtent={{ min: SCALE_MIN, max: SCALE_MAX }}
                  onUpdate={onTreeUpdate}
                  collapsible
                  // 44 node không vừa một khung 640px. Mở sẵn tới tầng chương
                  // mục thôi, người đọc bấm để bung nhánh mình quan tâm — hơn
                  // là đổ hết ra rồi bắt cuộn tìm.
                  initialDepth={1}
                  pathFunc={rd3tProps.pathFunc}
                  renderCustomNodeElement={renderNode}
                  pathClassFunc={({ target }) => {
                    const depth = target?.depth ?? target?.__rd3t?.depth ?? 1;
                    const tier = depth <= 1 ? "trunk" : depth === 2 ? "branch" : "leaf";
                    return `study-map__link study-map__link--${tier}`;
                  }}
                />
              )}
              {/* Luật mới phải nói ra: không ai đoán được "Ctrl + lăn". Chỉ hiện ở khổ
                  rộng — máy cảm ứng không có con lăn nên câu này vô nghĩa ở đó. */}
              {trinhChieu && (
                <button type="button" onClick={() => doiTrinhChieu(false)}
                        title="Thoát trình chiếu (Esc)"
                        aria-label="Thoát trình chiếu"
                        className="icon-btn absolute top-3 right-3 z-10"
                        style={{ background: "var(--bg-card)", border: "1px solid var(--border-color)" }}>
                  <Icon name="X" size={16} />
                </button>
              )}
            </div>

            {!trinhChieu && (
              <aside className="surface-card w-full lg:w-[340px] shrink-0">
                {selected ? (
                  <NodeDetail
                    node={selected}
                    chunks={chunks}
                    edges={edgesOf(selected.node_id)}
                    nodeById={nodeById}
                  />
                ) : (
                  <div className="text-center py-8">
                    <Icon name="Spline" size={20} className="text-text-muted mx-auto mb-2.5" />
                    <p className="text-body text-text-secondary">
                      Bấm một khái niệm trên sơ đồ để đọc tóm tắt và đoạn tài liệu sinh ra nó.
                      Bấm vào node có nhánh con để bung, kéo nền để di chuyển.
                    </p>
                  </div>
                )}
              </aside>
            )}
          </div>
        </>
      ) : null}
    </StudyShell>
  );
}

function NodeDetail({ node, chunks, edges, nodeById }) {
  const sources = (node.chunk_ids || []).map((id) => chunks.get(id)).filter(Boolean);
  return (
    <div>
      <div className="font-mono text-metadata uppercase text-text-muted mb-1.5">
        {NODE_TYPE_LABEL[node.node_type] || node.node_type} · tầng {node.level}
      </div>
      <h2 className="font-display text-h2 font-semibold text-text-primary">
        {node.title}
      </h2>
      {node.summary && (
        <p className="text-body text-text-secondary mt-2.5">{node.summary}</p>
      )}
      {/* M2.5 (Provenance Adoption) — deterministic source metadata
          (source_stems, BE/app/domains/studymap/repository.py). StudyMap is
          single-document today (see docs/PROVENANCE_CONTRACT.md) so this is
          always at most one stem — genuine metadata for this concept, not a
          claim of multi-document support. Absent (older map, or this
          concept's chunk_ids didn't resolve) renders nothing. */}
      {Array.isArray(node.source_stems) && node.source_stems.length > 0 && (
        <p className="text-caption text-text-muted mt-1.5">
          Nguồn: {node.source_stems.join(" · ")}
        </p>
      )}

      {edges.length > 0 && (
        <div className="mt-5">
          <div className="font-mono text-metadata uppercase text-text-muted mb-2">
            Liên kết ngang
          </div>
          <ul className="flex flex-col gap-1.5">
            {edges.map((e) => {
              const outgoing = e.source_node_id === node.node_id;
              const other = nodeById.get(outgoing ? e.target_node_id : e.source_node_id);
              return (
                <li key={e.edge_id} className="text-small text-text-primary">
                  <span className="font-mono text-caption" style={{ color: "var(--accent)" }}>
                    {outgoing ? "→" : "←"} {RELATION_LABEL[e.relation_type] || e.relation_type}
                  </span>{" "}
                  {other?.title || "(node đã bị xoá)"}
                </li>
              );
            })}
          </ul>
        </div>
      )}

      <div className="mt-5">
        <div className="font-mono text-metadata uppercase text-text-muted mb-2">
          Đoạn tài liệu nguồn
        </div>
        {sources.length === 0 ? (
          // Khái niệm không neo được về đoạn nào thì nói thẳng — im lặng để trống
          // khiến người đọc tưởng trang lỗi.
          <p className="text-small text-text-muted">
            {node.chunk_ids?.length
              ? "Không tải được nội dung đoạn nguồn."
              : "Khái niệm này không neo về đoạn văn cụ thể nào."}
          </p>
        ) : (
          <ul className="flex flex-col gap-2.5">
            {sources.map((c) => (
              <li key={c.chunk_id} className="cite-block">
                {c.heading && (
                  <div className="font-mono text-caption text-text-muted mb-1">
                    {c.heading}{c.page_number ? ` · trang ${c.page_number}` : ""}
                  </div>
                )}
                <p className="text-small text-text-secondary">
                  {String(c.text || "").slice(0, 320)}
                  {String(c.text || "").length > 320 ? "…" : ""}
                </p>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

function StudyMapViewSkeleton() {
  return (
    <div aria-hidden="true">
      <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 mb-4">
        {[84, 72, 92, 68].map((w, i) => (
          <SkeletonBar key={i} width={w} height={15} radius={999} />
        ))}
      </div>
      <SkeletonBar width={280} height={30} radius={6} className="mb-3" />
      <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
        <SkeletonBar width={310} height={14} className="hidden lg:block" />
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <SkeletonBar width={96} height={28} radius={6} />
          <SkeletonBar width={160} height={28} radius={6} />
          <SkeletonBar width={110} height={28} radius={6} />
        </div>
      </div>
      <div className="flex flex-col lg:flex-row gap-4 items-start">
        <div
          className="surface-card w-full flex items-center justify-center gap-8 px-6"
          style={{ height: "min(70vh, 640px)" }}
        >
          <SkeletonBar width={150} height={44} radius={10} />
          <div className="hidden sm:flex flex-col gap-6">
            <SkeletonBar width={170} height={38} radius={8} />
            <SkeletonBar width={190} height={38} radius={8} />
            <SkeletonBar width={155} height={38} radius={8} />
          </div>
          <div className="hidden md:flex flex-col gap-4">
            <SkeletonBar width={150} height={30} radius={8} />
            <SkeletonBar width={165} height={30} radius={8} />
            <SkeletonBar width={140} height={30} radius={8} />
            <SkeletonBar width={160} height={30} radius={8} />
          </div>
        </div>
        <div className="surface-card w-full lg:w-[340px] shrink-0 flex flex-col gap-3 py-6">
          <SkeletonBar width="68%" height={18} />
          <SkeletonBar width="100%" height={14} />
          <SkeletonBar width="88%" height={14} />
          <SkeletonBar width="74%" height={14} />
          <SkeletonBar width="92%" height={84} radius={8} className="mt-2" />
        </div>
      </div>
    </div>
  );
}
