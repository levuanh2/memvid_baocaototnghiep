import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import StudyShell, { EmptyState } from "../../components/study/StudyShell";
import { SkeletonBar } from "../../components/study/StudySkeleton";
import { Icon } from "../../components/ui/Icon";
import { toast } from "../../components/ui/Toaster";
import { getNotifications, markAllNotificationsRead, markNotificationRead } from "../../utils/v7Api";
import { moTaLoi } from "../../utils/studyApi";
import { NOTIFICATIONS_CHANGED } from "../../study/useUnreadNotifications";
import "./dashboard.css";
import "./reviewSchedule.css";

// V7 Thông báo (owner, 2026-12-07) + V7 gap F2: lọc category Học tập / Hệ thống và nút Tùy chọn thông báo.

const ICON = {
  review_due: "Repeat",
  ingest_completed: "CheckCircle2", ingest_failed: "AlertCircle",
  mindmap_completed: "Network", mindmap_failed: "AlertCircle",
  summary_completed: "ScrollText", summary_failed: "AlertCircle",
};

const nhanLuc = (iso) => {
  const t = new Date(iso);
  return Number.isNaN(t.getTime()) ? "" : t.toLocaleString("vi-VN", { hour: "2-digit", minute: "2-digit", day: "numeric", month: "numeric" });
};
const baoDoi = () => window.dispatchEvent(new Event(NOTIFICATIONS_CHANGED));
const phanLoai = (item) => item?.category || (String(item?.kind || "").startsWith("ingest_") ? "system" : "study");

export default function Notifications() {
  const [chiChuaDoc, setChiChuaDoc] = useState(false);
  const [danhMuc, setDanhMuc] = useState("all");
  const [ds, setDs] = useState({ dangTai: true, loi: null, items: [] });
  // Only the latest request may write: switching filters quickly must not show an older list.
  const luot = useRef(0);

  const tai = useCallback(async (unreadOnly) => {
    const l = ++luot.current;
    setDs((d) => ({ ...d, dangTai: true, loi: null }));
    try {
      const items = await getNotifications({ unreadOnly });
      if (l === luot.current) setDs({ dangTai: false, loi: null, items });
    } catch (e) {
      if (l === luot.current) setDs({ dangTai: false, loi: moTaLoi(e, "Không tải được thông báo."), items: [] });
    }
  }, []);
  useEffect(() => { tai(chiChuaDoc); }, [tai, chiChuaDoc]);

  const daDoc = async (n) => {
    try {
      const moi = await markNotificationRead(n.id);
      setDs((d) => ({ ...d, items: chiChuaDoc ? d.items.filter((i) => i.id !== n.id) : d.items.map((i) => (i.id === n.id ? moi : i)) }));
      baoDoi();
    } catch (e) {
      toast(moTaLoi(e, "Chưa đánh dấu được. Thử lại."), { type: "error" });
    }
  };

  const docHet = async () => {
    try {
      const { updated } = await markAllNotificationsRead();
      const luc = new Date().toISOString();
      setDs((d) => ({ ...d, items: chiChuaDoc ? [] : d.items.map((i) => ({ ...i, read_at: i.read_at || luc })) }));
      baoDoi();
      toast(updated ? `Đã đánh dấu ${updated} thông báo là đã đọc.` : "Không còn thông báo chưa đọc.", { type: "success" });
    } catch (e) {
      toast(moTaLoi(e, "Chưa đánh dấu được. Thử lại."), { type: "error" });
    }
  };

  const hienThi = useMemo(() => {
    if (danhMuc === "all") return ds.items;
    return ds.items.filter((item) => phanLoai(item) === danhMuc);
  }, [ds.items, danhMuc]);

  const conChuaDoc = ds.items.some((i) => !i.read_at);

  const emptyTitle = ds.items.length > 0 && danhMuc !== "all"
    ? (danhMuc === "study" ? "Không có thông báo học tập" : "Không có thông báo hệ thống")
    : (chiChuaDoc ? "Không còn thông báo chưa đọc" : "Chưa có thông báo nào");

  return (
    <StudyShell
      eyebrow="Cập nhật từ không gian học"
      title="Thông báo"
      subtitle="Tài liệu xử lý xong, sơ đồ và tóm tắt đã tạo, và những mục đến hạn ôn."
      backTo="/app/study/dashboard"
      backLabel="Tổng quan"
      loading={ds.dangTai}
      skeleton={<NotificationsSkeleton />}
      error={ds.loi}
      onRetry={() => tai(chiChuaDoc)}
      stackActionsOnMobile
      actions={(
        <>
          <Link to="/app/profile?tab=thong-bao" className="btn-secondary min-h-[44px] inline-flex items-center gap-2">
            <Icon name="Settings" size={16} aria-hidden="true" /> Tùy chọn thông báo
          </Link>
          {conChuaDoc && (
            <button type="button" className="btn-secondary" onClick={docHet}>
              <Icon name="CheckCheck" size={16} aria-hidden="true" /> Đánh dấu tất cả đã đọc
            </button>
          )}
        </>
      )}
    >
      <div className="nt-toolbar mb-5">
        <div className="nt-filter" role="group" aria-label="Phân loại thông báo">
          <button type="button" aria-pressed={danhMuc === "all"} onClick={() => setDanhMuc("all")}>Tất cả</button>
          <button type="button" aria-pressed={danhMuc === "study"} onClick={() => setDanhMuc("study")}>Học tập</button>
          <button type="button" aria-pressed={danhMuc === "system"} onClick={() => setDanhMuc("system")}>Hệ thống</button>
        </div>
        <button
          type="button"
          className="nt-unread-toggle"
          aria-pressed={chiChuaDoc}
          onClick={() => setChiChuaDoc((v) => !v)}
        >
          Chưa đọc
        </button>
      </div>

      {!hienThi.length ? (
        <EmptyState
          icon="Bell"
          title={emptyTitle}
          hint="Thông báo xuất hiện khi tài liệu xử lý xong, khi sơ đồ hoặc tóm tắt đã sẵn sàng, và khi có mục đến hạn ôn."
          action={ds.items.length > 0 && danhMuc !== "all" ? (
            <button type="button" className="btn-secondary text-small mt-1" onClick={() => setDanhMuc("all")}>
              Xem tất cả thông báo
            </button>
          ) : (
            <Link to="/app/study" className="btn-secondary text-small mt-1">Mở thư viện</Link>
          )}
        />
      ) : (
        <ul className="rv-card nt-list">
          {hienThi.map((n) => (
            <li key={n.id} className="nt-item" data-unread={!n.read_at ? "true" : undefined}>
              <span className="nt-item__icon"><Icon name={ICON[n.kind] || "Bell"} size={16} aria-hidden="true" /></span>
              <div className="nt-item__body">
                <p className="nt-item__title">
                  {!n.read_at && <span className="sr-only">Chưa đọc: </span>}{n.title}
                </p>
                {n.body && <p className="nt-item__text">{n.body}</p>}
                <p className="nt-item__at">{nhanLuc(n.created_at)}</p>
                <div className="nt-item__actions">
                  {n.link?.startsWith("/app") && (
                    <Link to={n.link} className="btn-secondary text-small" onClick={() => { if (!n.read_at) daDoc(n); }}>Mở</Link>
                  )}
                  {!n.read_at && (
                    <button type="button" className="dash-link text-small" onClick={() => daDoc(n)}>
                      Đánh dấu đã đọc<span className="sr-only"> {n.title}</span>
                    </button>
                  )}
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
    </StudyShell>
  );
}

function NotificationsSkeleton() {
  return (
    <div aria-hidden="true">
      <div className="nt-toolbar mb-5">
        <SkeletonBar width={224} height={48} radius={10} />
        <SkeletonBar width={92} height={40} radius={10} />
      </div>
      <div className="rv-card nt-list">
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="nt-item border-t first:border-t-0" style={{ borderColor: "var(--border-color)" }}>
            <SkeletonBar width={38} height={38} radius={8} className="shrink-0" />
            <div className="nt-item__body flex flex-col gap-2">
              <SkeletonBar width={`${46 + i * 9}%`} height={15} />
              <SkeletonBar width="78%" height={14} />
              <SkeletonBar width={96} height={12} />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
