import { Fragment, lazy, Suspense, useEffect } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "./useAuth";
import { getAuthRedirectState } from "./authRedirect";
import { getToken } from "./tokenStore";
import Spinner from "../components/ui/Spinner";
import { prefetchRoute } from "../routePrefetch";

// Lazy: the frame is a shared chunk every framed page needs anyway, so fetching it here only
// moves it earlier; importing it statically would add ~12 kB to the entry that Landing pays.
const AppFrame = lazy(() => import("../components/study/AppFrame"));

// Pages drawn inside the V7 app frame. While the session is restored they get the empty frame
// (sidebar and an empty page, nothing about the account) instead of a full-screen spinner, so the
// frame does not jump in later. The workspace (/app) keeps the spinner: its layout differs.
const FRAMED = /^\/app\/(study|notifications|profile|guide)(\/|$)/;

// Gate for /app: while the session is being restored it shows a neutral placeholder and
// prefetches the page's chunk and data (memory only, drawn after the gate; see routePrefetch.js),
// redirects unauthenticated users to /login?next=<path>, else renders the page.
export default function ProtectedRoute({ children }) {
  const { user, loading, kiemLai } = useAuth();
  const location = useLocation();
  const state = getAuthRedirectState({ loading, user, path: location.pathname + location.search });
  const restoring = state.action === "loading";

  useEffect(() => {
    if (restoring && getToken()) prefetchRoute(location.pathname);
  }, [restoring, location.pathname]);

  const spinner = (
    // Session-restore spinner — progress, not an interactive control
    // (accent flip carve-out: forest stays for success/ready/progress).
    <div className="h-screen flex items-center justify-center text-forest" style={{ background: "var(--bg-base)" }}>
      <Spinner size={22} />
    </div>
  );
  if (restoring) {
    if (FRAMED.test(location.pathname)) {
      return (
        <Suspense fallback={spinner}>
        <AppFrame className="study-shell">
          {() => (
            <div className="app-page min-h-screen" style={{ background: "var(--bg-base)" }}>
              <main id="main-content" tabIndex={-1} aria-busy="true" className="app-main max-w-[1180px] mx-auto px-5 lg:px-9 py-7 lg:py-10">
                <div role="status"><span className="sr-only">Đang tải…</span></div>
              </main>
            </div>
          )}
        </AppFrame>
        </Suspense>
      );
    }
    return spinner;
  }
  if (state.action === "redirect") {
    return <Navigate to={state.to} replace />;
  }
  // Keyed by the signed-in person: another account (signed in from another tab) remounts every
  // private view, so none keeps the previous account's state or applies its late answers. While
  // the session is checked again (`kiemLai`), a neutral cover hides the page without unmounting it:
  // the same person signing in again elsewhere loses nothing being typed here.
  return (
    <>
      <Fragment key={user?.id ?? "none"}>{children}</Fragment>
      {kiemLai && (
        <div role="status" className="fixed inset-0 z-[9999] flex items-center justify-center text-forest"
          style={{ background: "var(--bg-base)" }}>
          <Spinner size={22} />
          <span className="sr-only">Đang kiểm tra phiên đăng nhập…</span>
        </div>
      )}
    </>
  );
}
