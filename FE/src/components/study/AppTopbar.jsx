import { Link, useNavigate } from "react-router-dom";
import { Icon } from "../ui/Icon";
import AccountMenu from "../Layout/AccountMenu";
import { useOptionalAuth as useAuth } from "../../auth/useOptionalAuth";
import { useTheme } from "../../hooks/useTheme";
import { openCommandPalette } from "../../utils/commandPaletteBus";

const isMac = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform || "");

/**
 * V7 top bar of every signed-in page: where you are, search, notifications, account.
 * `crumb` is the current page's name; `onMenu` opens the sidebar drawer below 1024px.
 */
export default function AppTopbar({ crumb, onMenu, menuOpen = false, menuControls, unread = 0, user: userProp, onLogout, onShowShortcuts }) {
  // The workspace passes its own user and logout (it owns the forced-logout flow).
  const auth = useAuth();
  const user = userProp ?? auth.user;
  const logout = auth.logout;
  const navigate = useNavigate();
  const { isDark, toggleTheme } = useTheme();
  // Same rule as the workspace: a forced logout (password changed) says why on the login page.
  const handleLogout = async (tuyChon) => {
    await logout();
    const ma = tuyChon?.lyDo;
    if (ma) navigate(`/login?tb=${encodeURIComponent(ma)}`, { replace: true });
    else navigate("/");
  };

  return (
    <div className="app-topbar">
      {onMenu && (
        <button type="button" className="app-topbar__menu icon-btn" onClick={onMenu}
          aria-label="Mở menu điều hướng" aria-expanded={menuOpen} aria-controls={menuControls}>
          <Icon name="Menu" size={20} aria-hidden="true" />
        </button>
      )}
      <nav aria-label="Vị trí" className="app-topbar__crumbs">
        <Link to="/app/study/dashboard">Không gian cá nhân</Link>
        {crumb && (
          <>
            <span aria-hidden="true">/</span>
            <span aria-current="page" className="app-topbar__crumb-current">{crumb}</span>
          </>
        )}
      </nav>
      <div className="app-topbar__actions">
        <button type="button" className="app-topbar__search" onClick={openCommandPalette}
          aria-label="Tìm trong không gian học" aria-keyshortcuts={isMac ? "Meta+K" : "Control+K"}>
          <Icon name="Search" size={16} aria-hidden="true" />
          <span className="app-topbar__search-label">Tìm trong không gian học…</span>
          <kbd>{isMac ? "⌘K" : "Ctrl K"}</kbd>
        </button>
        <button type="button" onClick={toggleTheme} className="icon-btn app-topbar__icon"
          aria-label={isDark ? "Chuyển sang nền sáng" : "Chuyển sang nền tối"}
          title={isDark ? "Chuyển sang nền sáng" : "Chuyển sang nền tối"}>
          <Icon name={isDark ? "Sun" : "Moon"} size={18} aria-hidden="true" />
        </button>
        <Link to="/app/notifications" className="icon-btn app-topbar__icon app-topbar__bell"
          aria-label={unread > 0 ? `Thông báo, ${unread} chưa đọc` : "Thông báo"}>
          <Icon name="Bell" size={18} aria-hidden="true" />
          {unread > 0 && <span className="app-topbar__dot" aria-hidden="true" />}
        </Link>
        {user && <AccountMenu user={user} onLogout={onLogout || handleLogout} onShowShortcuts={onShowShortcuts} />}
      </div>
    </div>
  );
}
