// V93-F5 (P2): an unknown address shows this page instead of a silent redirect to the landing page.
import { useEffect } from "react";
import { Link, useLocation } from "react-router-dom";

export default function NotFoundPage({ signedIn = false }) {
  const { pathname } = useLocation();
  useEffect(() => { document.title = "Không tìm thấy trang · StudyMap"; }, []);
  return (
    <main id="main-content" tabIndex={-1} className="min-h-screen flex items-center justify-center px-5 py-12 bg-surface-base">
      <div className="max-w-[520px] w-full surface-card">
        <p className="font-mono text-metadata uppercase text-text-muted mb-2">Lỗi 404</p>
        <h1 className="font-display text-h2 font-semibold text-text-primary mb-2">Không tìm thấy trang này</h1>
        <p className="text-body text-text-secondary mb-1">StudyMap không có địa chỉ này. Liên kết có thể đã cũ hoặc bị gõ sai.</p>
        <p className="text-small text-text-muted mb-5 break-all"><code>{pathname}</code></p>
        <div className="flex flex-wrap gap-2">
          {signedIn && <Link to="/app" className="btn-primary">Mở không gian học</Link>}
          <Link to="/" className={signedIn ? "btn-secondary" : "btn-primary"}>Về trang chủ</Link>
        </div>
      </div>
    </main>
  );
}
