import { useCallback, useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import ProfileDrawer from "../components/Layout/ProfileDrawer";
import ProfileSections from "../components/Layout/ProfileSections";
import { SETTINGS_TABS, resolveSettingsTab } from "../components/Layout/settingsTabs";
import { useAuth } from "../auth/useAuth";
import { dungHoSo } from "../auth/hoSoNguoiDung";
import { DEFAULT_PREFERENCES, getPreferences, updatePreferences } from "../utils/preferencesApi";
import { moTaLoi } from "../utils/studyApi";

/**
 * Round 7 + V7 gap F1 — Cài đặt tài khoản dạng 5 tab (`/app/profile?tab=...`).
 *
 * `location.key === "default"` ⇒ trang được mở thẳng bằng URL — nút quay lại trỏ thẳng `/app`
 * thay vì gọi `navigate(-1)`.
 */
export default function ProfilePage() {
  const { user, updateUserFields, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const activeTab = resolveSettingsTab(new URLSearchParams(location?.search || "").get("tab"));

  const [prefs, setPrefs] = useState(DEFAULT_PREFERENCES);
  const [prefsVersion, setPrefsVersion] = useState(0);
  const [prefsLoading, setPrefsLoading] = useState(true);
  const [prefsError, setPrefsError] = useState(null);
  const reqIdRef = useRef(0);
  const mountedRef = useRef(true);

  const loadPreferences = useCallback(() => {
    const reqId = ++reqIdRef.current;
    setPrefsLoading(true);
    setPrefsError(null);
    getPreferences()
      .then((data) => {
        if (!mountedRef.current || reqId !== reqIdRef.current) return;
        setPrefs(data);
        setPrefsVersion((v) => v + 1);
      })
      .catch((err) => {
        if (!mountedRef.current || reqId !== reqIdRef.current) return;
        setPrefsError(moTaLoi(err, "Chưa tải được tùy chọn cá nhân."));
      })
      .finally(() => {
        if (mountedRef.current && reqId === reqIdRef.current) setPrefsLoading(false);
      });
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    loadPreferences();
    return () => {
      mountedRef.current = false;
    };
  }, [loadPreferences, user?.id]);

  // A saved PUT response is newer than any GET still in flight: bump the request id so that
  // GET cannot overwrite it when it lands (Codex review P2).
  const apply = useCallback((updated) => {
    reqIdRef.current += 1;
    setPrefs(updated);
    setPrefsVersion((v) => v + 1);
    setPrefsLoading(false);
    setPrefsError(null);
  }, []);

  // Unsaved major/goal survive a tab switch: the Hồ sơ form unmounts, this ref does not.
  const profileDraftRef = useRef(null);

  const saveProfilePreferences = useCallback(async ({ major, goal }) => {
    try {
      const updated = await updatePreferences({ major, goal });
      if (!mountedRef.current) return { ok: false, error: "" };
      apply(updated);
      return { ok: true, data: updated };
    } catch (err) {
      const reason = err?.status === 400 && err?.body?.error
        ? err.body.error
        : moTaLoi(err, "Chưa lưu được thay đổi.");
      return { ok: false, error: reason };
    }
  }, [apply]);

  const toggleNotifyPreference = useCallback(async (key, nextValue) => {
    try {
      const updated = await updatePreferences({ notify: { [key]: nextValue } });
      if (!mountedRef.current) return { ok: false, error: "" };
      apply(updated);
      return { ok: true, data: updated };
    } catch (err) {
      const reason = err?.status === 400 && err?.body?.error
        ? err.body.error
        : moTaLoi(err, "Chưa lưu được tùy chọn thông báo.");
      return { ok: false, error: reason };
    }
  }, [apply]);

  const onTabChange = useCallback((nextKey) => {
    const key = resolveSettingsTab(nextKey);
    const params = new URLSearchParams(location?.search || "");
    params.set("tab", key);
    navigate({ pathname: location.pathname || "/app/profile", search: `?${params.toString()}` }, { replace: true });
  }, [location.pathname, location.search, navigate]);

  const quayLai = useCallback(() => {
    if (location.key && location.key !== "default") navigate(-1);
    else navigate("/app");
  }, [navigate, location.key]);

  const onHoSoMoi = useCallback((moi) => {
    updateUserFields({
      display_name: moi.display_name ?? user?.display_name,
      email: moi.email ?? user?.email,
      phone: moi.phone ?? user?.phone,
      avatar: moi.avatar ?? user?.avatar,
    }, user?.id);
  }, [updateUserFields, user]);

  const dangXuat = useCallback(async (tuyChon) => {
    await logout();
    const ma = tuyChon?.lyDo;
    if (ma) navigate(`/login?tb=${encodeURIComponent(ma)}`, { replace: true });
    else navigate("/");
  }, [logout, navigate]);

  const hoSo = dungHoSo(user);
  if (!hoSo) return null;

  return (
    <ProfileDrawer
      open
      variant="page"
      hoSo={hoSo}
      onClose={quayLai}
      onHoSoMoi={onHoSoMoi}
      settingsTabs={SETTINGS_TABS}
      activeTab={activeTab}
      onTabChange={onTabChange}
      phanThem={(
        <ProfileSections
          laNks={hoSo.nhaCungCap === "NKS"}
          email={hoSo.email}
          onLogout={dangXuat}
          activeTab={activeTab}
          preferencesProps={{
            prefs,
            prefsVersion,
            loading: prefsLoading,
            loadError: prefsError,
            onRetryLoad: loadPreferences,
            onSaveProfile: saveProfilePreferences,
            onToggleNotify: toggleNotifyPreference,
            draftRef: profileDraftRef,
          }}
        />
      )}
    />
  );
}
