import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import AppSidebarView from "./AppSidebar";
import { useOptionalAuth } from "../../auth/useOptionalAuth";
import { useUnreadNotifications } from "../../study/useUnreadNotifications";
import { useReviewQueueCount } from "../../study/useReviewQueueCount";
import "./appShell.css";

const SIDEBAR_ID = "app-sidebar";

/**
 * V7 frame for every signed-in page: the sidebar on the left (a drawer below 1024px) and the
 * page beside it. `children` is a render function getting
 * `{ openMenu, menuOpen, menuControls, unread }` so the page's own top bar can carry the menu
 * button and the notification dot. Counts load once here, only when signed in.
 */
export default function AppFrame({ practiceTo, children, className = "", navLocked = false }) {
  const [menuOpen, setMenuOpen] = useState(false);
  const { pathname } = useLocation();
  const { user } = useOptionalAuth();
  const unread = useUnreadNotifications(Boolean(user));
  const review = useReviewQueueCount(Boolean(user));

  // Navigating closes the drawer (state is reset during render, not in an effect).
  const [lastPath, setLastPath] = useState(pathname);
  if (lastPath !== pathname) { setLastPath(pathname); setMenuOpen(false); }

  useEffect(() => {
    if (!menuOpen) return undefined;
    const onKey = (e) => { if (e.key === "Escape") setMenuOpen(false); };
    window.addEventListener("keydown", onKey);
    // Drawer: focus moves into it (the page behind is inert), and returns to where it was
    // (the menu button) on close, unless the user already moved it somewhere else.
    const truoc = document.activeElement;
    const nav = document.getElementById(SIDEBAR_ID);
    nav?.querySelector("a[href], button:not([disabled])")?.focus();
    return () => {
      window.removeEventListener("keydown", onKey);
      const hienTai = document.activeElement;
      const lac = !hienTai || hienTai === document.body || nav?.contains(hienTai);
      if (lac && truoc instanceof HTMLElement && truoc.isConnected) truoc.focus();
    };
  }, [menuOpen]);

  return (
    <div className={`app-frame ${className}`.trim()} data-menu-open={menuOpen ? "true" : undefined}>
      {/* `navLocked`: a page mid-save (profile) keeps the user from navigating away. */}
      <div style={{ display: "contents" }} inert={navLocked ? "" : undefined}>
      <AppSidebarView practiceTo={practiceTo} id={SIDEBAR_ID} pathname={pathname} user={user}
        counts={{ notifications: unread, review }} />
      </div>
      {menuOpen && <div className="app-frame__scrim" onClick={() => setMenuOpen(false)} aria-hidden="true" />}
      <div className="app-frame__page" inert={menuOpen ? "" : undefined}>
        {children({ openMenu: () => setMenuOpen((v) => !v), menuOpen, menuControls: SIDEBAR_ID, unread })}
      </div>
    </div>
  );
}
