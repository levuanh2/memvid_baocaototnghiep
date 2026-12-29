import { useEffect, useRef } from "react";
import { Link, useLocation } from "react-router-dom";
import { Icon } from "../ui/Icon";
import Spinner from "../ui/Spinner";
import StudyBreadcrumb from "./StudyBreadcrumb";
import AppNav from "./AppNav";
import AppFrame from "./AppFrame";
import AppTopbar from "./AppTopbar";

/**
 * Khung chung cho các trang StudyMap.
 *
 * Cùng bảng màu / chữ với phòng đọc (chat) — StudyMap là một gian khác của cùng
 * toà nhà, không phải sản phẩm thứ hai. Eyebrow mono giữ nguyên vai trò cũ: nói
 * người đọc đang ở đâu.
 */
export default function StudyShell({
  eyebrow = "StudyMap",
  backTo = "/app/study",
  backLabel = "Tài liệu",
  loading = false,
  error = null,
  onRetry = null,
  // V93-F5 (P2): 403/404 for the page's item. Shows the not-found / no-access state: no retry,
  // a way back, nothing about the item itself.
  notFound = false,
  // V93-F7 (P11): put focus on the page title once the content is in (e.g. a quiz result after
  // hand-in), so keyboard and screen-reader users start at the top of the new page. Pass the item's
  // id: the router reuses this page when only the id changes, and a new id takes focus again.
  focusTitle = null,
  children,
  width = "max-w-[1180px]",
  skeleton = null,
  stackActionsOnMobile = false,
  // W5-2: thin pass-through so a page that knows the document's real title
  // (StudyMapView — Study Context only has the stem) can fix the breadcrumb's
  // first segment. Undefined for every other caller keeps StudyBreadcrumb's
  // existing stem-based default exactly as it was.
  breadcrumbDocumentLabel: breadcrumbLabelProp,
  title: titleProp,
  actions: actionsProp = null,
  subtitle: subtitleProp,
  // V7: the top bar names the page; defaults to the title (Tổng quan passes a short name).
  practiceTo,
  crumb,
}) {
  // #233 review (Codex P2): on the not-found / no-access state nothing of a previous item stays on
  // screen after client-side navigation: no title, actions, subtitle or breadcrumb label.
  const title = notFound ? "Không tìm thấy nội dung" : titleProp;
  const actions = notFound ? null : actionsProp;
  const subtitle = notFound ? null : subtitleProp;
  const breadcrumbDocumentLabel = notFound ? undefined : breadcrumbLabelProp;
  const titleRef = useRef(null);
  const titleFocusedFor = useRef(null);
  useEffect(() => {
    if (!focusTitle || loading || error || notFound || titleFocusedFor.current === focusTitle) return;
    titleFocusedFor.current = focusTitle;
    titleRef.current?.focus({ preventScroll: true });
  }, [focusTitle, loading, error, notFound]);
  const headerLayout = stackActionsOnMobile
    ? "flex flex-wrap items-center gap-x-4 gap-y-3 md:flex-nowrap md:gap-4"
    // Wraps instead of squeezing: with several actions at 390px the title used to shrink
    // to one letter and an ellipsis ("K…"). The title keeps a readable minimum width and
    // the actions move to a second row when both do not fit.
    : "flex flex-wrap items-center gap-x-4 gap-y-2";
  const actionsLayout = stackActionsOnMobile
    ? "flex w-full flex-col items-stretch gap-2 md:w-auto md:flex-row md:items-center"
    : "flex items-center gap-2";

  // V9.3 (docs 03): after a route change, focus goes to main, unless the page already
  // placed it (a quiz focuses its question): only when it fell to body.
  const mainRef = useRef(null);
  const { pathname } = useLocation();
  useEffect(() => {
    const active = document.activeElement;
    if (!active || active === document.body) mainRef.current?.focus({ preventScroll: true });
  }, [pathname]);

  // V7 (owner, 2026-12-07): the reference design's frame. Sidebar left, top bar with
  // breadcrumb/search/notifications/account, then the page heading (eyebrow, big title,
  // subtitle, actions on the right) and the content.
  return (
    <AppFrame practiceTo={practiceTo} className="study-shell">
      {({ openMenu, menuOpen, menuControls, unread }) => (
    <div className="app-page min-h-screen" style={{ background: "var(--bg-base)" }}>
      <a href="#main-content" className="skip-link">Bỏ qua đến nội dung chính</a>
      <header className="app-page__topbar">
        <AppTopbar crumb={notFound ? null : (crumb ?? title)} onMenu={openMenu} menuOpen={menuOpen}
          menuControls={menuControls} unread={unread} />
      </header>

      <main id="main-content" ref={mainRef} tabIndex={-1} aria-busy={loading || undefined}
        className={`app-main ${width} mx-auto px-5 lg:px-9 py-7 lg:py-10`}>
        <div className={`app-page__head ${headerLayout}`}>
          <div className="flex-1 min-w-[min(100%,13rem)]">
            {/* Below 1024px only (the sidebar is a drawer there). Not on not-found: its card
                carries the way back. */}
            {backTo && !notFound && (
              <Link to={backTo} className="app-page__back">
                <Icon name="ArrowLeft" size={14} aria-hidden="true" />{backLabel}
              </Link>
            )}
            <div className="app-page__eyebrow">{eyebrow}</div>
            <h1 ref={titleRef} tabIndex={focusTitle ? -1 : undefined} className="app-page__title">
              {title}
            </h1>
            {subtitle && <p className="app-page__subtitle">{subtitle}</p>}
            {/* Phase 4B #8: only when the Study Context really has a selection. */}
            {!notFound && <StudyBreadcrumb className="mt-2" documentLabel={breadcrumbDocumentLabel} />}
          </div>
          <div className={`${actionsLayout} shrink-0`}>{actions}</div>
        </div>

        {loading ? (
          // Có khung xương thì dùng khung xương: nó giữ NGUYÊN chỗ mà nội dung sắp
          // chiếm, nên lúc dữ liệu về không có cú nhảy. Dòng "Đang tải…" một hàng thì
          // ngược lại — trang cao 1 dòng rồi bung ra cả màn hình.
          skeleton ? (
            <div role="status">
              <span className="sr-only">Đang tải…</span>
              {skeleton}
            </div>
          ) : (
            <div role="status" className="flex items-center gap-2.5 text-body text-text-secondary py-10">
              <Spinner size={15} /> Đang tải…
            </div>
          )
        ) : notFound ? (
          <div className="surface-card flex flex-col items-start gap-3" role="alert">
            <h2 className="font-display text-title font-semibold text-text-primary">Không mở được nội dung này</h2>
            <p className="text-body text-text-secondary">Nội dung không tồn tại, đã bị xoá, hoặc thuộc tài khoản khác.</p>
            <Link to={backTo} className="btn-secondary text-small">{backLabel}</Link>
          </div>
        ) : error ? (
          <div className="surface-card flex flex-col items-start gap-3">
            <div role="alert" className="flex items-center gap-2 text-body" style={{ color: "var(--err)" }}>
              <Icon name="AlertCircle" size={15} /> {error}
            </div>
            {onRetry && (
              <button type="button" className="btn-secondary text-small" onClick={onRetry}>
                Thử lại
              </button>
            )}
          </div>
        ) : (
          children
        )}
      </main>
      <AppNav practiceTo={practiceTo} />
    </div>
      )}
    </AppFrame>
  );
}

/** Trạng thái rỗng — luôn kèm một việc làm được ngay, không phải câu than. */
export function EmptyState({ icon = "FileText", title, hint, action }) {
  return (
    <div className="surface-card flex flex-col items-center text-center py-12 gap-3">
      <Icon name={icon} size={26} className="text-text-muted" />
      <div className="font-display text-body-lg font-semibold text-text-primary">{title}</div>
      {hint && <p className="text-small text-text-secondary max-w-[380px]">{hint}</p>}
      {action}
    </div>
  );
}

export function StatusTag({ status }) {
  if (status === "ready") {
    return (
      <span
        className="inline-flex items-center text-[var(--ok)]"
        title="Sẵn sàng"
        aria-label="Sẵn sàng"
      >
        <Icon name="CheckCircle2" size={15} className="text-[var(--ok)] flex-shrink-0" />
      </span>
    );
  }
  const map = {
    completed: ["badge-ready", "Đã xử lý"],
    graded: ["badge-ready", "Đã chấm"],
    processing: ["badge-processing", "Đang xử lý"],
    index_ready: ["badge-processing", "Đang xử lý"],
    uploaded: ["badge-processing", "Chờ xử lý"],
    submitted: ["badge-processing", "Đã nộp"],
    in_progress: ["badge-processing", "Đang làm"],
    failed: ["badge-error", "Thất bại"],
    error: ["badge-error", "Lỗi"],
    deleted: ["badge-error", "Đã xoá"],
  };
  const [cls, text] = map[status] || ["badge-processing", status || "—"];
  return <span className={cls}>{text}</span>;
}
