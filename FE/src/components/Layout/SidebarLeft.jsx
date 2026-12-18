import { useState, useEffect, useLayoutEffect, useRef, useCallback, useMemo } from "react";
import { uploadFocusHandoffRef } from "../../utils/uploadFocusHandoff";
import { apiFetch, _appError, isUnauthorizedError, isNotFoundOrForbiddenError, getUserFriendlyApiError } from "../../utils/api";
import { Icon } from "../ui/Icon";
import Badge from "../ui/Badge";
import Spinner from "../ui/Spinner";
import OperationUsage from "./OperationUsage";
import DestructiveConfirmDialog from "../ui/DestructiveConfirmDialog";
import { nguonConDangXuLy, nhoNguon, quenNguon } from "../../utils/nguonDangXuLy";
import { taoBoTheoDoiNguon } from "../../utils/theoDoiNguon";
import { mergeSources, reconcileSelectedSources, formatFileName } from "../../utils/sourceReconciliation";
import { captureOpener, restoreFocusTo } from "../../utils/dialogOpener";

/** Phase sau FAISS: memory tree. memory_tree_ready = đã xong — không hiện « đang tối ưu ». */
const SUBSTATUS_OPTIMIZING = new Set(["faiss_ready", "building_memory_tree"]);

// ── Status config ──────────────────────────────────────
const getStatusConfig = (status, substatus, canQuery, quotaStopped) => {
  if (canQuery === true) {
    return {
      mainText: "Sẵn sàng tra cứu",
      subText: SUBSTATUS_OPTIMIZING.has(substatus)
        ? (quotaStopped && status !== "error" ? "Đã dừng tạo cây trí nhớ do hết hạn mức." : "Đang hoàn thiện cây trí nhớ…")
        : null,
      showProgress: false,
      checkboxEnabled: true,
      badgeText: "Sẵn sàng",
      tone: "ready",
    };
  }
  switch (status) {
    case "processing":
      return { mainText: "Đang phân tích tài liệu…", showProgress: true, checkboxEnabled: false, badgeText: "Đang xử lý", tone: "processing" };
    case "index_ready":
      return { mainText: "Đang xử lý…", subText: "Đang tối ưu thêm nội dung", badgeText: "Đang xử lý", showProgress: true, checkboxEnabled: false, tone: "processing" };
    case "ready":
      return { mainText: "Đang xử lý…", badgeText: "Đang xử lý", showProgress: true, checkboxEnabled: false, tone: "processing" };
    case "error":
      return { mainText: "Lỗi xử lý tài liệu", showProgress: false, checkboxEnabled: false, badgeText: "Lỗi", tone: "error", showErrorIcon: true };
    default:
      return { mainText: "Không xác định", showProgress: false, checkboxEnabled: false, badgeText: null, tone: "ready" };
  }
};


export default function SidebarLeft({ selectedSources, setSelectedSources, onSourcesChange, onClose, collapsible = false, onTransientSurfaceOpen, railMode = false, onUploadReady, initialSources, onSourcesSettled }) {
  // This component remounts on every 768px / 1280px crossing. `initialSources` is the layout's
  // last known list, read ONCE at mount: it keeps the rows on screen until `/list-indexed`
  // answers, and gives selection reconciliation the old filename it needs to follow a rename
  // (same file, new stem). Never sync it in an effect: the layout's copy lags uploads and deletes.
  const [sources, setSources] = useState(() => (Array.isArray(initialSources) ? initialSources : []));
  const [daTaiDanhSach, setDaTaiDanhSach] = useState(false);
  // Round 9 fix: mirrors `sources` for `fetchSourcesFromBackend` below to read
  // as "the previous sources" WITHOUT depending on execution-order between
  // two separate `setState` calls (see that function's own comment for the
  // bug this replaces) and WITHOUT risking a stale closure — `fetchSources
  // FromBackend`'s `.then()` can fire long after the render that created it
  // (e.g. via `onKetThuc`'s `setTimeout`, itself captured at upload time),
  // so reading the plain `sources` closure variable directly would silently
  // go stale; a ref stays current as of the latest commit regardless of
  // which render's closure eventually reads it.
  const sourcesRef = useRef(sources);
  useEffect(() => { sourcesRef.current = sources; }, [sources]);
  const [menuOpen, setMenuOpen] = useState(null);
  const menuTriggerRefs = useRef({});
  // Sprint H: "..." menu had no dismiss path except its own Xóa button or
  // re-clicking the toggle — click elsewhere / Escape left it floating open
  // indefinitely. Same outside-click shape as `DoiTenTaiCho` below.
  useEffect(() => {
    if (menuOpen === null) return;
    // Bấm bên TRONG khối menu (kể cả nút "...") không tính là "ngoài" — chỉ
    // check containment mới tránh được vòng lặp đóng-rồi-mở lại ngay do
    // mousedown chạy trước click và React re-render xen giữa hai sự kiện đó.
    const ngoai = (e) => { if (!e.target.closest(".sidebar-source-menu")) setMenuOpen(null); };
    const phimEsc = (e) => {
      if (e.key !== "Escape") return;
      const trigger = menuTriggerRefs.current[menuOpen];
      setMenuOpen(null);
      trigger?.focus();
    };
    document.addEventListener("mousedown", ngoai);
    document.addEventListener("keydown", phimEsc);
    return () => {
      document.removeEventListener("mousedown", ngoai);
      document.removeEventListener("keydown", phimEsc);
    };
  }, [menuOpen]);
  const [uploading, setUploading] = useState(false);
  const [deletingFile, setDeletingFile] = useState(null);
  // The source to hard-delete, once the learner chose "Xóa" (owner decision 2026-11-19).
  const [nguonCanXoa, setNguonCanXoa] = useState(null);
  const [loiTai, setLoiTai] = useState(null);
  // First load of this mount with nothing to show yet: neither rows nor an error.
  const dangTaiLanDau = !daTaiDanhSach && !loiTai && sources.length === 0;
  const [loiUpload, setLoiUpload] = useState(null);
  const [query, setQuery] = useState("");
  const [filterOpen, setFilterOpen] = useState(false);
  const [draftFilters, setDraftFilters] = useState({ type: "", status: "", date: "" });
  const [appliedFilters, setAppliedFilters] = useState({ type: "", status: "", date: "" });
  const fileInputRef = useRef(null);
  const filterTriggerRef = useRef(null);
  // Rail "+" and desktop panel upload button unmount when the layout crosses 768px / 1280px;
  // a focused one hands focus to the upload control of the new layout (not <body>).
  const railUploadFocusRef = useMemo(uploadFocusHandoffRef, []);
  const panelUploadFocusRef = useMemo(uploadFocusHandoffRef, []);
  const fileChooserOpenRef = useRef(false);
  // A11Y-5: the control that opened the chooser gets focus back when it closes (Safari/WebKit
  // never focused it on click, so focus would otherwise stay on <body>).
  const chooserOpenerRef = useRef(null);
  const pollersRef = useRef({});
  const [quotaStoppedSources, setQuotaStoppedSources] = useState(() => new Set());
  const markQuotaStopped = (sourceId, stopped) => setQuotaStoppedSources((previous) => {
    if (previous.has(sourceId) === stopped) return previous;
    const next = new Set(previous);
    if (stopped) next.add(sourceId);
    else next.delete(sourceId);
    return next;
  });
  const completionRefreshTimerRef = useRef(null);
  const settleFileChooser = useCallback(() => {
    fileChooserOpenRef.current = false;
    const opener = chooserOpenerRef.current;
    chooserOpenerRef.current = null;
    // Restore only if focus is lost: on <body>, or on an ancestor of the opener (WebKit focuses
    // <main tabIndex={-1}> when a CTA inside it is clicked).
    const active = document.activeElement;
    if (!active || active === document.body || active.contains(opener)) restoreFocusTo(opener);
  }, []);
  const registerFileInput = useCallback((node) => {
    fileInputRef.current?.removeEventListener("cancel", settleFileChooser);
    fileInputRef.current = node;
    node?.addEventListener("cancel", settleFileChooser);
  }, [settleFileChooser]);
  const openFileChooser = useCallback(() => {
    const input = fileInputRef.current;
    if (!input || fileChooserOpenRef.current) return false;
    fileChooserOpenRef.current = true;
    chooserOpenerRef.current = captureOpener();
    input.click();
    return true;
  }, []);
  // W1-4: lets a CENTRE empty state trigger this exact same hidden input.
  // Layout cleanup clears the owner before an unmounted input can receive a
  // click; registration can then consume one pending intent in MainLayout.
  useLayoutEffect(() => {
    onUploadReady?.(openFileChooser);
    return () => onUploadReady?.(null);
  }, [onUploadReady, openFileChooser]);

  // ── Polling ────────────────────────────────────────
  // Một cú 502 của gateway KHÔNG phải là ingest hỏng: logic chịu-lỗi nằm trong
  // `taoBoTheoDoiNguon` (thuần, test ở env node), ở đây chỉ nối callback vào state.
  const layTrangThai = async (sourceId) => {
    const res = await apiFetch(`/sources/${sourceId}/status`);
    if (!res.ok) throw await _appError(res);   // `.status` → poller phân loại tạm thời/không
    return res.json();
  };

  const pollSourceStatus = (sourceId) => {
    if (!conSongRef.current || pollersRef.current[sourceId]) return;   // đang theo dõi rồi, đừng dựng bộ thứ hai
    markQuotaStopped(sourceId, false);
    const bo = taoBoTheoDoiNguon({
      layTrangThai,
      onTrangThai: (data) => {
        markQuotaStopped(sourceId, data.usage?.status === "overage" && data.can_query === true
          && SUBSTATUS_OPTIMIZING.has(data.substatus) && data.status !== "error");
        setSources((prev) => prev.map((s) => s.source_id === sourceId ? { ...s, status: data.status, progress: data.progress ?? s.progress, substatus: data.substatus, capabilities: data.capabilities, can_query: data.can_query === true, video_stem: data.video_stem ?? s.video_stem, error: data.error, usage: data.usage ?? s.usage, trucTracTamThoi: false, matDauVet: false } : s));
      },
      onKetThuc: (data) => {
        stopPolling(sourceId);
        quenNguon(sourceId);
        if (data.status === "ready") {
          clearTimeout(completionRefreshTimerRef.current);
          completionRefreshTimerRef.current = setTimeout(() => {
            completionRefreshTimerRef.current = null;
            if (conSongRef.current) fetchSourcesFromBackend();
          }, 500);
        }
      },
      // Vẫn đang thử lại — thẻ giữ nguyên trạng thái xử lý, chỉ thêm một dòng nhỏ.
      onTrucTrac: () => {
        setSources((prev) => prev.map((s) =>
          s.source_id === sourceId ? { ...s, trucTracTamThoi: true } : s));
      },
      onMatKetNoi: (soLanHong, err) => {
        console.error(`Mất liên lạc khi theo dõi ${sourceId} (hỏng ${soLanHong} lần):`, err);
        stopPolling(sourceId);
        danhDauMatDau(sourceId);
      },
    });
    pollersRef.current[sourceId] = bo;
    bo.start(sourceId);
  };

  // Hết ngân sách thử lại: thẻ nói rõ là ĐÃ NGỪNG THEO DÕI, không phải tài liệu hỏng —
  // ingest vẫn có thể đang chạy ở server. Kèm đường bấm lại.
  const danhDauMatDau = (sourceId) => {
    setSources((prev) => prev.map((s) =>
      s.source_id === sourceId && s.status !== "ready" && s.status !== "error"
        ? { ...s, matDauVet: true, trucTracTamThoi: false }
        : s));
  };

  const stopPolling = (sourceId) => {
    const bo = pollersRef.current[sourceId];
    if (bo) { bo.stop(); delete pollersRef.current[sourceId]; }
  };

  // Only the latest request of a mounted panel may publish. Without this, a response that lands
  // after the panel unmounted (collapsed, or a breakpoint crossing) still told the layout "the list
  // has loaded" and reconciled the selection against rows that were never committed; and an older
  // request (mount) finishing after a newer one ("Thử lại") overwrote its result.
  const conSongRef = useRef(false);
  const luotTaiRef = useRef(0);
  useEffect(() => { conSongRef.current = true; return () => { conSongRef.current = false; }; }, []);

  const fetchSourcesFromBackend = () => {
    const luot = ++luotTaiRef.current;
    const conHieuLuc = () => conSongRef.current && luot === luotTaiRef.current;
    apiFetch(`/list-indexed`)
      .then(async (res) => {
        // `.json()` trên một 500/401 vẫn "thành công" (body lỗi cũng là JSON), rồi
        // `data.sources || []` biến nó thành danh sách rỗng: màn hình báo "Chưa có tài
        // liệu nào" cho một người có đủ tài liệu, và dòng lọc bên dưới XOÁ LUÔN lựa
        // chọn nguồn của họ. Mất mạng không phải là "chưa có gì".
        if (!res.ok) throw await _appError(res);
        return res.json();
      })
      .then((data) => {
        const backendSources = data.sources || [];
        // Merge + selection reconciliation both live in utils/sourceReconciliation.js
        // (testable, see its own file for the investigation this hardening is
        // based on). `prevSnapshot` needs to be "the sources as of just before
        // this merge" for the selection reconciliation to look up a selected
        // stem's *filename* on a rename.
        //
        // Round 9 fix: this used to capture `prevSnapshot` as a SIDE EFFECT
        // inside the `setSources` updater above, then read it from the
        // separate `setSelectedSources` call below — relying on an
        // unspecified execution-order detail between two independent
        // dispatches (React's own contract only guarantees an updater is
        // pure and sees the latest state, not WHEN relative to surrounding
        // statements it runs). `sourcesRef` gives the same "latest committed
        // sources" value directly, with no dependency on setSources's own
        // internal timing — `setSources` itself stays a functional updater
        // (kept, not simplified away: two `fetchSourcesFromBackend()` calls
        // CAN race — e.g. the mount effect and a manual "Thử lại" retry — and
        // the functional form is what keeps a second merge from clobbering
        // the first instead of building on it).
        if (!conHieuLuc()) return;
        const prevSnapshot = sourcesRef.current;
        setSources((prev) => mergeSources(prev, backendSources, formatFileName));
        setSelectedSources((prevSel) => reconcileSelectedSources(prevSnapshot, backendSources, prevSel));
        setDaTaiDanhSach(true);
        setLoiTai(null);
        onSourcesSettled?.(true);
      })
      .catch((err) => {
        if (!conHieuLuc()) return;
        console.error("Error fetching sources:", err);
        setLoiTai(getUserFriendlyApiError(err));
        onSourcesSettled?.(false);
      });
  };

  // Initial load only; later refreshes are driven by upload/poll completion.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { fetchSourcesFromBackend(); }, []);

  // Dựng lại thẻ cho những tài liệu còn đang xử lý và theo dõi tiếp. `/list-indexed`
  // không biết chúng tồn tại; danh sách này là thứ duy nhất còn lại sau F5.
  useEffect(() => {
    for (const n of nguonConDangXuLy()) {
      setSources((prev) => prev.some((s) => s.source_id === n.sourceId) ? prev : [{
        source_id: n.sourceId, filename: n.filename || "Tài liệu đang xử lý",
        video_stem: null, status: "processing", progress: 0, can_query: false,
      }, ...prev]);
      pollSourceStatus(n.sourceId);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Thu cột trái lại là component này unmount thật (MainLayout thay nó bằng PanelSpine),
  // nhưng mọi interval 1.5s vẫn chạy tiếp — mãi mãi, cho mỗi tài liệu từng ở trạng thái
  // đang xử lý. Dọn hết khi rời đi.
  useEffect(() => () => {
    Object.values(pollersRef.current).forEach((bo) => bo.stop());
    pollersRef.current = {};
    clearTimeout(completionRefreshTimerRef.current);
    completionRefreshTimerRef.current = null;
  }, []);
  // This component remounts whenever the layout crosses 768px / 1280px (rail, shelf, drawer and
  // panel are different mounts). A fresh mount starts with `sources = []`; reporting that before
  // `/list-indexed` answers wiped MainLayout's list, so the chat flashed its "no documents" state
  // (and its upload CTA) on every breakpoint crossing. Report only real data: the fetched list, or
  // in-progress uploads rebuilt from local storage. Once this mount has reported a list, later
  // changes (including back to []) are reported too, even if the fetch failed.
  const daBaoDanhSachRef = useRef(false);
  useEffect(() => {
    if (!onSourcesChange || !(daTaiDanhSach || sources.length > 0 || daBaoDanhSachRef.current)) return;
    daBaoDanhSachRef.current = true;
    onSourcesChange(sources);
  }, [sources, daTaiDanhSach, onSourcesChange]);

  useEffect(() => {
    if (!filterOpen) return undefined;
    const onKeyDown = (event) => {
      if (event.key !== "Escape") return;
      setFilterOpen(false);
      filterTriggerRef.current?.focus();
    };
    const onPointerDown = (event) => {
      if (!event.target.closest?.(".source-filter-popover, .source-filter-trigger")) setFilterOpen(false);
    };
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("mousedown", onPointerDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("mousedown", onPointerDown);
    };
  }, [filterOpen]);

  // ── Upload logic (unchanged) ───────────────────────
  const handleAddFiles = async (e) => {
    settleFileChooser();
    const files = Array.from(e.target.files || []);
    if (!files.length) return;
    setUploading(true);
    setLoiUpload(null);
    try {
      for (const file of files) {
        const fd = new FormData();
        fd.append("file", file);
        const res = await apiFetch("/upload", { method: "POST", body: fd });
        if (!res.ok) {
          // Panel gone (collapsed, breakpoint crossed): nothing to show the error on. Keep
          // going, so the rest of a multi-file batch is still uploaded.
          if (!conSongRef.current) continue;
          const err = await _appError(res);
          if (!conSongRef.current) continue;
          console.error("Upload failed:", err.code);
          // Trước đây chỉ 401/403/404 mới báo; 413 (file quá lớn), 415 (định dạng
          // không đọc được) và 500 thì `continue` trong im lặng — nút hết quay, danh
          // sách không thêm gì, không một chữ nào. Người dùng đọc là "bấm không ăn".
          setLoiUpload(`${file.name}: ${getUserFriendlyApiError(err)}`);
          if (isUnauthorizedError(err) || isNotFoundOrForbiddenError(err)) alert(getUserFriendlyApiError(err));
          continue;
        }
        const data = await res.json();
        if (!conSongRef.current) {
          // The server accepted the file after this panel was gone. REMEMBER it, so the
          // next mount shows and follows it (`/list-indexed` only lists finished documents);
          // start no poller and touch no state from here.
          if (data.source_id) nhoNguon({ sourceId: data.source_id, filename: formatFileName(file.name) });
          continue;
        }
        const newSource = { source_id: data.source_id, filename: formatFileName(file.name), video_stem: data.video_stem, status: data.status || "processing", progress: 0, can_query: false };
        setSources((prev) => [newSource, ...prev]);
        if (data.source_id) {
          // Nhớ ngay khi nhận được id: thu cột trái là component này unmount thật, và
          // `/list-indexed` chỉ trả về tài liệu đã xong — không nhớ thì thẻ biến mất và
          // người dùng đọc là upload hỏng.
          nhoNguon({ sourceId: data.source_id, filename: formatFileName(file.name) });
          pollSourceStatus(data.source_id);
        }
      }
    } finally {
      if (conSongRef.current) {
        setUploading(false);
        if (fileInputRef.current) fileInputRef.current.value = "";
      }
    }
  };

  // A HARD delete: the document and everything made from it (quizzes, review plans,
  // practice quizzes and results, archived topics included). Ask in the shared
  // permanent-delete dialog, in words (owner decision 2026-11-19, item 4).
  const handleDeleteSource = (src) => {
    setMenuOpen(null);
    setNguonCanXoa(src);
  };

  const xoaNguonVinhVien = async (src) => {
    const key = src.video_stem || src.video;
    setDeletingFile(key);
    try {
      let res;
      if (src.source_id) {
        res = await apiFetch(`/sources/${encodeURIComponent(src.source_id)}`, { method: "DELETE" });
      } else {
        res = await apiFetch(`/delete-source`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ video: String(key || "") }) });
      }
      if (!res.ok) throw await _appError(res);
      setSources((prev) => prev.filter((s) => (s.video_stem || s.video) !== key));
      setSelectedSources((prev) => prev.filter((p) => p !== key));
    } catch (err) {
      console.error("Delete source error:", err);
      // The dialog shows this and stays open.
      throw new Error((isUnauthorizedError(err) || isNotFoundOrForbiddenError(err))
        ? getUserFriendlyApiError(err)
        : "Không xóa được tài liệu. Thử lại sau ít phút.");
    } finally { setDeletingFile(null); }
  };

  const toggleSelect = (src) => {
    const key = src.video_stem || src.video;
    setSelectedSources((prev) => prev.includes(key) ? prev.filter((p) => p !== key) : [...prev, key]);
  };

  const handleSelectAll = (checked) => {
    if (checked) setSelectedSources(sources.filter((s) => s.can_query).map((s) => s.video_stem || s.video));
    else setSelectedSources([]);
  };

  const readySources = sources.filter((s) => s.can_query);
  const allSelected = readySources.length > 0 && readySources.every((s) => selectedSources.includes(s.video_stem || s.video));

  // ── Client-side search filter ──────────────────────
  const q = query.trim().toLowerCase();
  const sourceType = (source) => {
    const name = source.filename || source.video || source.video_stem || "";
    return String(name).split(".").pop()?.toLowerCase() || "khác";
  };
  const matchesDate = (source) => {
    if (!appliedFilters.date) return true;
    const uploaded = new Date(source.created_at || source.createdAt || source.uploaded_at || 0).getTime();
    if (!uploaded) return false;
    const age = Date.now() - uploaded;
    if (appliedFilters.date === "older") return age > 30 * 86400000;
    const days = appliedFilters.date === "7" ? 7 : 30;
    return age <= days * 86400000;
  };
  const visibleSources = sources.filter((source) => {
    const name = (source.filename || formatFileName(source.video || source.video_stem || "")).toLowerCase();
    return (!q || name.includes(q))
      && (!appliedFilters.type || sourceType(source) === appliedFilters.type)
      && (!appliedFilters.status || (appliedFilters.status === "ready" ? source.can_query === true : source.status === appliedFilters.status))
      && matchesDate(source);
  });
  const activeFilterCount = Object.values(appliedFilters).filter(Boolean).length;
  const applyFilters = () => { setAppliedFilters(draftFilters); setFilterOpen(false); };
  const clearFilters = () => {
    const empty = { type: "", status: "", date: "" };
    setDraftFilters(empty);
    setAppliedFilters(empty);
    setFilterOpen(false);
  };

  if (railMode) {
    return (
      <div className="source-rail" data-testid="tablet-source-rail">
        <button type="button" className="source-rail__toggle" onClick={() => onClose?.()}
          aria-label="Mở rộng thư mục nguồn" title="Mở rộng thư mục nguồn">
          <Icon name="Library" size={17} />
          <span aria-label={`${sources.length} tài liệu`}>{sources.length}</span>
        </button>
        <div className="source-rail__divider" aria-hidden />
        <div className="source-rail__files" aria-label="Nguồn tài liệu">
          {sources.map((src, idx) => {
            const key = src.video_stem || src.video;
            const displayName = src.filename || formatFileName(src.video || "") || `Tài liệu ${idx + 1}`;
            const selected = selectedSources.includes(key);
            const selectable = src?.can_query === true;
            return (
              <button type="button" key={src.source_id || key || idx}
                className={`source-rail__file${selected ? " is-selected" : ""}`}
                onClick={() => selectable && toggleSelect(src)} disabled={!selectable}
                aria-pressed={selectable ? selected : undefined}
                aria-label={`${selected ? "Bỏ chọn" : "Chọn"} nguồn ${displayName}`}
                title={displayName}>
                {displayName.trim().charAt(0).toUpperCase() || "•"}
              </button>
            );
          })}
        </div>
        <button type="button" ref={railUploadFocusRef} data-upload-cta className={`source-rail__add${uploading ? " is-busy" : ""}`}
          onClick={() => openFileChooser()} disabled={uploading}
          aria-label={uploading ? "Đang tải tài liệu" : "Tải tài liệu lên"}
          title={uploading ? "Đang tải tài liệu" : "Tải tài liệu lên"}>
          {uploading ? <Spinner size={16} /> : <Icon name="Plus" size={17} />}
        </button>
        <input ref={registerFileInput} type="file" multiple className="hidden" onChange={handleAddFiles} disabled={uploading} />
      </div>
    );
  }

  // ── Render ─────────────────────────────────────────
  return (
    <div className="relative flex flex-col h-full" style={{ background: "var(--bg-sidebar)" }}>

      {/* Header */}
      <div className="px-4 pt-4 pb-3 border-b border-border flex items-center justify-between flex-shrink-0">
        <div className="min-w-0">
          <div className="text-small font-semibold text-text-primary flex items-center gap-1.5">
            <Icon name="Library" size={14} className="text-accent" /> Thư mục nguồn
          </div>
          <div className="text-caption text-text-muted mt-1 font-mono">
            {dangTaiLanDau ? "Đang tải…" : <>{sources.length} tài liệu · <span className="text-accent">{selectedSources.length} đang chọn</span></>}
          </div>
        </div>
        {/* Khổ hẹp: đóng ngăn kéo. Khổ rộng: thu cột về gáy sách. */}
        <button onClick={onClose}
          className={`icon-btn tap-target w-8 h-8${collapsible ? "" : " md:hidden"}`}
          aria-label={collapsible ? "Thu gọn cột" : "Đóng"}
          title={collapsible ? "Thu gọn cột" : "Đóng"}>
          <Icon name="X" size={16} />
        </button>
      </div>

      {/* Controls */}
      <div className="px-3 pt-3 pb-2 flex-shrink-0 flex flex-col gap-2">
        {/* Upload — Sprint K: the heavy ink-fill `.btn-primary` treatment
            earns its weight when the shelf is empty (it's the one thing to
            do); once there are sources, "add another" is a routine action
            that doesn't need to out-shout the shelf itself every visit. */}
        <button type="button" ref={panelUploadFocusRef} data-upload-cta onClick={openFileChooser} disabled={uploading} className={["select-none w-full inline-flex items-center justify-center gap-2",
          uploading ? "btn-secondary cursor-not-allowed opacity-70"
            : sources.length > 0 ? "btn-secondary cursor-pointer"
            : "btn-primary cursor-pointer"].join(" ")}>
          {uploading ? (<><Spinner size={15} /> Đang tải lên…</>) : (<><Icon name="Plus" size={16} strokeWidth={2} /> Tải tài liệu lên</>)}
        </button>
        <input ref={registerFileInput} type="file" multiple className="hidden" onChange={handleAddFiles} disabled={uploading} />

        <div className="source-search-row">
          <Icon name="Search" size={14} className="text-text-muted flex-shrink-0" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Tìm trong tài liệu…"
            aria-label="Tìm trong tài liệu"
            className="bg-transparent outline-none text-small text-text-primary placeholder:text-text-muted w-full"
          />
          {query && (
            <button onClick={() => setQuery("")} className="text-text-muted hover:text-text-primary" aria-label="Xoá bộ lọc">
              <Icon name="X" size={13} />
            </button>
          )}
          <button type="button" ref={filterTriggerRef} className={"source-filter-trigger" + (activeFilterCount ? " is-active" : "")}
            onClick={() => { onTransientSurfaceOpen?.(); setFilterOpen((value) => !value); }}
            aria-expanded={filterOpen} aria-haspopup="dialog"
            aria-label={activeFilterCount ? "Bộ lọc, " + activeFilterCount + " đang áp dụng" : "Mở bộ lọc nâng cao"}
            title="Bộ lọc nâng cao">
            <Icon name="Filter" size={14} />
            {activeFilterCount > 0 && <span>{activeFilterCount}</span>}
          </button>
        </div>

        {filterOpen && (
          <div className="source-filter-popover" role="dialog" aria-label="Bộ lọc nâng cao">
            <div className="source-filter-popover__head"><strong>Bộ lọc nâng cao</strong><button type="button" className="icon-btn w-8 h-8" onClick={() => setFilterOpen(false)} aria-label="Đóng bộ lọc"><Icon name="X" size={14} /></button></div>
            <label>Loại tài liệu
              <select value={draftFilters.type} onChange={(event) => setDraftFilters((prev) => ({ ...prev, type: event.target.value }))}>
                <option value="">Tất cả loại</option><option value="pdf">PDF</option><option value="docx">DOCX</option><option value="md">Markdown</option><option value="txt">TXT</option>
              </select>
            </label>
            <label>Trạng thái
              <select value={draftFilters.status} onChange={(event) => setDraftFilters((prev) => ({ ...prev, status: event.target.value }))}>
                <option value="">Tất cả trạng thái</option><option value="ready">Sẵn sàng</option><option value="processing">Đang xử lý</option><option value="error">Lỗi</option>
              </select>
            </label>
            <label>Ngày tải lên
              <select value={draftFilters.date} onChange={(event) => setDraftFilters((prev) => ({ ...prev, date: event.target.value }))}>
                <option value="">Mọi thời điểm</option><option value="7">7 ngày qua</option><option value="30">30 ngày qua</option><option value="older">Cũ hơn</option>
              </select>
            </label>
            <div className="source-filter-popover__foot">
              <button type="button" className="text-small text-text-muted hover:text-text-primary" onClick={clearFilters}>Xóa lọc</button>
              <button type="button" className="btn-primary !py-1.5 !px-3 text-small" onClick={applyFilters}>Áp dụng</button>
            </div>
          </div>
        )}

        {/* Select all — Sprint Omega: was always rendered, even with zero or
            one ready source, where "bulk"-select has nothing to act on. Gate
            reuses the SAME `readySources` (can_query===true) the checkbox
            logic already computes above — not a new eligibility rule, the
            existing one, just also used to decide whether this row earns
            its place. Real conditional render (unmounts, not just hidden),
            so it's correctly out of both the Tab order and the a11y tree
            when absent — no orphaned focus target. */}
        {readySources.length > 1 && (
          <label className="flex items-center gap-2 cursor-pointer px-1 py-0.5">
            <input type="checkbox" checked={allSelected} onChange={(e) => handleSelectAll(e.target.checked)} className="w-3.5 h-3.5 accent-accent cursor-pointer rounded" />
            <span className="text-small text-text-secondary font-medium">Chọn tất cả tài liệu sẵn sàng</span>
          </label>
        )}
      </div>

      {/* Sources list */}
      {/* `min-h-0` BẮT BUỘC: trong flex column, con mặc định không co xuống dưới chiều
          cao nội dung, nên `overflow-y-auto` không bao giờ kích và phần dư bị cha
          (`overflow-hidden` ở MainLayout) cắt im lặng. SidebarRight đã có, đây thì
          chưa — đúng loại bất đối xứng chỉ lộ ra khi danh sách đủ dài. */}
      <div className="flex-1 min-h-0 overflow-y-auto co-the-cuon-them px-3 pb-3 flex flex-col gap-1.5">
        {loiUpload && (
          <div className="text-small flex items-start gap-1.5 px-1 py-2" style={{ color: "var(--err)" }}>
            <Icon name="AlertCircle" size={13} className="mt-0.5 shrink-0" />
            <span className="flex-1">{loiUpload}</span>
          </div>
        )}
        {loiTai ? (
          <div className="text-center py-12 px-4">
            <Icon name="AlertCircle" size={30} className="mx-auto mb-3" style={{ color: "var(--err)" }} />
            <p className="text-small font-semibold text-text-secondary">{loiTai}</p>
            <button type="button" className="text-small underline text-text-muted mt-2"
              // Clearing the error puts the panel back in its loading state, so the retry is
              // visibly pending and cannot be pressed twice.
              onClick={() => { setLoiTai(null); fetchSourcesFromBackend(); }}>
              Thử lại
            </button>
          </div>
        ) : dangTaiLanDau ? (
          // Not "empty": the list has not answered yet. Saying "Chưa có tài liệu nào" here told
          // people with a full library that it was empty for as long as the request took.
          <div className="py-10 px-4 flex flex-col items-center" role="status">
            <Spinner size={16} />
            <p className="text-small text-text-muted mt-3">Đang tải danh sách tài liệu…</p>
          </div>
        ) : sources.length === 0 && (
          <div className="text-center py-12 px-4">
            <Icon name="FolderOpen" size={30} className="mx-auto mb-3 text-text-muted opacity-60" />
            <p className="text-small font-semibold text-text-secondary">Chưa có tài liệu nào.</p>
            <p className="text-small text-text-muted mt-1">Nhấn “Tải tài liệu lên” để bắt đầu.</p>
          </div>
        )}
        {sources.length > 0 && visibleSources.length === 0 && (
          <div className="text-center py-10 px-4 text-small text-text-muted">Không có tài liệu khớp “{query}”.</div>
        )}

        {visibleSources.map((src, idx) => {
          const displayName = src.filename || formatFileName(src.video || "");
          const isDeleting = deletingFile === (src.video_stem || src.video);
          const isSelected = selectedSources.includes(src.video_stem || src.video);
          const isSelectable = src?.can_query === true;
          const statusConfig = getStatusConfig(src.status, src.substatus, isSelectable, quotaStoppedSources.has(src.source_id));
          const checkboxEnabled = statusConfig.checkboxEnabled && isSelectable && !isDeleting;

          return (
            <div
              key={src.source_id || src.video_stem || idx}
              onClick={() => checkboxEnabled && toggleSelect(src)}
              className={[
                // Wave 3: was a 4-side bordered box + shadow-glow + bg tint (3
                // signals for one state) on every card, always — replaced with
                // a flat list row (bottom hairline only, like .disclosure) and
                // a single selection signal: a left accent bar + bg tint,
                // matching the app's OWN existing left-rule convention
                // (Toaster, .cite-block) instead of inventing a new one.
                "px-3 py-2.5 border-b border-border transition-all duration-150 transition-theme",
                checkboxEnabled ? "cursor-pointer" : "cursor-default",
                !isSelected && "hover:bg-surface-hover",
                isDeleting ? "opacity-50" : "",
              ].join(" ")}
              style={isSelected
                ? { background: "color-mix(in srgb, var(--accent) 6%, var(--bg-card))", borderLeft: "3px solid var(--accent)", marginLeft: "-3px" }
                : { borderLeft: "3px solid transparent" }}
            >
              <div className="flex items-start gap-2.5">
                <input
                  type="checkbox"
                  checked={isSelected}
                  // `change` and `click` are two separate native events on a checkbox —
                  // stopPropagation() on `change` alone still lets `click` bubble to the
                  // row's own onClick below, firing toggleSelect a SECOND time and
                  // cancelling the first (net: the box never visibly toggles on click).
                  onClick={(e) => e.stopPropagation()}
                  onChange={(e) => { e.stopPropagation(); toggleSelect(src); }}
                  disabled={!checkboxEnabled}
                  aria-label={`Chọn ${displayName}`}
                  className="mt-0.5 w-3.5 h-3.5 accent-accent flex-shrink-0 cursor-pointer"
                />
                <Icon name="FileText" size={14} className={`flex-shrink-0 mt-0.5 ${isSelected ? "text-accent" : "text-text-muted"}`} />

                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-1.5">
                    <span className="text-small font-semibold text-text-primary truncate flex-1" title={displayName}>{displayName}</span>
                    {statusConfig.showErrorIcon && <Icon name="AlertCircle" size={13} className="flex-shrink-0 text-[var(--err)]" />}
                  </div>

                  <div className="flex items-center gap-2 mt-1.5">
                    {isSelectable && src.num_chunks ? (
                      <span className="text-caption text-text-muted font-mono">{src.num_chunks} đoạn</span>
                    ) : null}
                    {statusConfig.badgeText === "Sẵn sàng" ? (
                      <span
                        className="inline-flex items-center text-[var(--ok)] flex-shrink-0"
                        title="Sẵn sàng"
                        aria-label="Sẵn sàng"
                      >
                        <Icon name="CheckCircle2" size={15} className="text-[var(--ok)]" />
                      </span>
                    ) : (
                      statusConfig.badgeText && <Badge tone={statusConfig.tone}>{statusConfig.badgeText}</Badge>
                    )}
                  </div>
                  <OperationUsage usage={src.usage} className="block mt-1" />

                  {statusConfig.subText && <div className="text-caption text-text-muted mt-1">{statusConfig.subText}</div>}

                  {statusConfig.showProgress && !src.matDauVet && (
                    <div className="mt-1.5">
                      <div className="progress-track"><div className="progress-fill" style={{ width: `${(src.progress || 0) * 100}%` }} /></div>
                    </div>
                  )}

                  {/* Trục trặc đường truyền, VẪN đang thử lại. Màu cảnh báo chứ không phải
                      màu lỗi: tài liệu không hỏng, chỉ là tạm thời không hỏi được. */}
                  {src.trucTracTamThoi && !src.matDauVet && (
                    <div className="text-caption mt-1.5" style={{ color: "var(--warn)" }}>
                      Không thể kết nối tạm thời. Đang thử theo dõi lại...
                    </div>
                  )}

                  {src.matDauVet && (
                    <div className="text-caption mt-1.5" style={{ color: "var(--err)" }}>
                      Không thể kết nối tới máy chủ để theo dõi tiến trình. Tài liệu có thể vẫn đang được xử lý.{" "}
                      <button type="button" className="underline"
                        onClick={() => { setSources((prev) => prev.map((s) => s.source_id === src.source_id ? { ...s, matDauVet: false, trucTracTamThoi: false } : s)); pollSourceStatus(src.source_id); }}>
                        Thử lại
                      </button>
                    </div>
                  )}

                  {src.status === "error" && (
                    <div className="text-caption mt-1.5 rounded-[6px] px-2 py-1 whitespace-pre-wrap break-words"
                      style={{ color: "var(--err)", background: "color-mix(in srgb, var(--err) 10%, transparent)", border: "1px solid color-mix(in srgb, var(--err) 25%, transparent)" }}>
                      {String(src.error ?? "").trim() || "Không có chi tiết lỗi — xem log backend."}
                    </div>
                  )}
                </div>

                <div className="relative flex-shrink-0 sidebar-source-menu" onClick={(e) => e.stopPropagation()}>
                  {isDeleting ? (
                    <Spinner size={16} className="text-text-muted" />
                  ) : (
                    <>
                      <button ref={(node) => { menuTriggerRefs.current[idx] = node; }} onClick={() => setMenuOpen(menuOpen === idx ? null : idx)} className="tap-target w-7 h-7 rounded-control inline-flex items-center justify-center text-text-muted hover:text-text-primary hover:bg-surface-elevated transition-colors" aria-label="Tuỳ chọn" aria-haspopup="true" aria-expanded={menuOpen === idx}>
                        <Icon name="MoreVertical" size={14} />
                      </button>
                      {menuOpen === idx && (
                        <div role="menu" className="absolute right-0 top-8 z-20 min-w-[120px] border border-border rounded-[8px] overflow-hidden animate-fadeIn" style={{ background: "var(--bg-card)", boxShadow: "var(--shadow-card-hover)" }}>
                          <button role="menuitem" onClick={() => handleDeleteSource(src)} className="w-full text-left px-3 py-2 text-small font-semibold inline-flex items-center gap-2 hover:bg-surface-elevated transition-colors" style={{ color: "var(--err)" }}>
                            <Icon name="Trash2" size={13} /> Xóa
                          </button>
                        </div>
                      )}
                    </>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>

      <style>{`@media (min-width: 768px) { .md\\:hidden { display: none !important; } }`}</style>
      <DestructiveConfirmDialog
        open={Boolean(nguonCanXoa)}
        title="Xoá tài liệu vĩnh viễn?"
        targetName={nguonCanXoa?.filename || "Tài liệu"}
        consequenceText="Tài liệu cùng mọi quiz, kế hoạch ôn tập, bài luyện tập và kết quả làm bài tạo từ nó sẽ bị xoá vĩnh viễn, kể cả các chủ đề đã lưu trữ. Không thể hoàn tác."
        confirmLabel="Xoá vĩnh viễn"
        onCancel={() => setNguonCanXoa(null)}
        onConfirm={async () => {
          await xoaNguonVinhVien(nguonCanXoa);
          setNguonCanXoa(null);
        }}
      />
    </div>
  );
}
