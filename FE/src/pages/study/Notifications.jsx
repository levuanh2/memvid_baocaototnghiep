import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import StudyShell, { EmptyState } from "../../components/study/StudyShell";
import { Icon } from "../../components/ui/Icon";
import { toast } from "../../components/ui/Toaster";
import { getNotifications, markAllNotificationsRead, markNotificationRead } from "../../utils/v7Api";
import { moTaLoi } from "../../utils/studyApi";
import { NOTIFICATIONS_CHANGED } from "../../study/useUnreadNotifications";
import "./dashboard.css";
import "./reviewSchedule.css";

// V7 Thông báo (owner, 2026-12-07): real events only (document processed or failed, summary /
// mind map finished or failed, review due), from /api/notifications.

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

export default function Notifications() {
  const [chiChuaDoc, setChiChuaDoc] = useState(false);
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

  const conChuaDoc = ds.items.some((i) => !i.read_at);

  return (
    <StudyShell
      eyebrow="Cập nhật từ không gian học"
      title="Thông báo"
      subtitle="Tài liệu xử lý xong, sơ đồ và tóm tắt đã tạo, và những mục đến hạn ôn."
      backTo="/app/study/dashboard"
      backLabel="Tổng quan"
      loading={ds.dangTai}
      error={ds.loi}
      onRetry={() => tai(chiChuaDoc)}
      actions={conChuaDoc && (
        <button type="button" className="btn-secondary" onClick={docHet}>
          <Icon name="CheckCheck" size={16} aria-hidden="true" /> Đánh dấu tất cả đã đọc
        </button>
      )}
    >
      <div className="nt-filter mb-5" role="group" aria-label="Lọc thông báo">
        <button type="button" aria-pressed={!chiChuaDoc} onClick={() => setChiChuaDoc(false)}>Tất cả</button>
        <button type="button" aria-pressed={chiChuaDoc} onClick={() => setChiChuaDoc(true)}>Chưa đọc</button>
      </div>
      {!ds.items.length ? (
        <EmptyState icon="Bell" title={chiChuaDoc ? "Không còn thông báo chưa đọc" : "Chưa có thông báo nào"}
          hint="Thông báo xuất hiện khi tài liệu xử lý xong, khi sơ đồ hoặc tóm tắt đã sẵn sàng, và khi có mục đến hạn ôn."
          action={<Link to="/app/study" className="btn-secondary text-small mt-1">Mở thư viện</Link>} />
      ) : (
        <ul className="rv-card nt-list">
          {ds.items.map((n) => (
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
