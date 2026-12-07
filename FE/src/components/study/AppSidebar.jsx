import { Link } from "react-router-dom";
import { Icon } from "../ui/Icon";
import BrandMark from "../ui/BrandMark";
import Avatar from "../ui/Avatar";
import { dungHoSo } from "../../auth/hoSoNguoiDung";
import "./appShell.css";

// V7 (owner, 2026-12-07): one left sidebar for every signed-in page, as in the reference
// design. Each `match` claims disjoint paths so exactly one item is current.
// eslint-disable-next-line react-refresh/only-export-components
export const SIDEBAR_GROUPS = [
  {
    label: "Học tập",
    items: [
      { key: "dashboard", label: "Tổng quan", to: "/app/study/dashboard", icon: "Home",
        match: (p) => p === "/app/study/dashboard" },
      { key: "library", label: "Thư viện", to: "/app/study", icon: "BookOpen",
        match: (p) => p === "/app/study" || p.startsWith("/app/study/map/") },
      { key: "workspace", label: "Không gian học", to: "/app", icon: "MessageCircle",
        match: (p) => p === "/app" },
      { key: "practice", label: "Luyện tập", to: "/app/study/quiz/new", icon: "ClipboardCheck",
        match: (p) => /^\/app\/study\/(quiz|result|practice)(\/|$)/.test(p) },
      { key: "review", label: "Ôn tập", to: "/app/study/review", icon: "Repeat", badge: "review",
        // The review guide of an attempt (/app/study/review/<id>) is part of Ôn tập too.
        match: (p) => p === "/app/study/review" || p.startsWith("/app/study/review/") },
      { key: "progress", label: "Tiến độ", to: "/app/study/progress", icon: "LineChart",
        match: (p) => p === "/app/study/progress" },
    ],
  },
  {
    label: "Cá nhân",
    items: [
      { key: "notifications", label: "Thông báo", to: "/app/notifications", icon: "Bell", badge: "notifications",
        match: (p) => p === "/app/notifications" },
      { key: "settings", label: "Cài đặt", to: "/app/profile", icon: "Settings",
        match: (p) => p === "/app/profile" },
    ],
  },
];

export function normalisePath(pathname) {
  return pathname.length > 1 ? pathname.replace(/\/+$/, "") : pathname;
}

/** Pure sidebar body, so tests can render it with a fixed path and counts. */
export default function AppSidebarView({ pathname, user, counts = {}, id }) {
  const path = normalisePath(pathname);
  const hoSo = user ? dungHoSo(user) : null;
  return (
    <aside id={id} className="app-sidebar" aria-label="Điều hướng ứng dụng">
      <Link to="/app/study/dashboard" className="app-sidebar__brand" aria-label="StudyMap — trang chủ">
        <BrandMark size={38} />
        <span className="app-sidebar__wordmark">StudyMap</span>
      </Link>

      {hoSo && (
        <Link to="/app/profile" className="app-sidebar__space">
          <Avatar src={hoSo.avatar} chuCai={hoSo.chuCai} size={32} />
          <span className="min-w-0">
            <span className="app-sidebar__space-title">{hoSo.ten || "Góc học của bạn"}</span>
            <span className="app-sidebar__space-sub">Không gian cá nhân</span>
          </span>
        </Link>
      )}

      <nav aria-label="Điều hướng chính" className="app-sidebar__nav">
        {SIDEBAR_GROUPS.map((g) => (
          <div key={g.label} className="app-sidebar__group">
            <h2 className="app-sidebar__group-label">{g.label}</h2>
            <ul>
              {g.items.map((item) => {
                const current = item.match(path);
                const count = item.badge ? counts[item.badge] : 0;
                return (
                  <li key={item.key}>
                    <Link to={item.to} className="app-sidebar__link"
                      aria-current={current ? "page" : undefined}>
                      <Icon name={item.icon} size={18} aria-hidden="true" />
                      <span className="flex-1">{item.label}</span>
                      {count > 0 && (
                        <span className="app-sidebar__count">
                          {count > 99 ? "99+" : count}
                          <span className="sr-only">
                            {item.badge === "review" ? " mục cần ôn" : " thông báo chưa đọc"}
                          </span>
                        </span>
                      )}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>

      <div className="app-sidebar__tip">
        <Icon name="Lightbulb" size={18} aria-hidden="true" />
        <p className="app-sidebar__tip-title">Học có dẫn chứng</p>
        <p className="app-sidebar__tip-body">
          Mở một tài liệu ở Không gian học để hỏi, đọc nguồn, tóm tắt và xem sơ đồ cùng một chỗ.
        </p>
        <Link to="/app" className="app-sidebar__tip-link">Mở không gian học</Link>
      </div>
    </aside>
  );
}
