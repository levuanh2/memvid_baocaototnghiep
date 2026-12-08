import { useEffect, useRef, useState } from "react";
import { Icon } from "../ui/Icon";
import Spinner from "../ui/Spinner";
import ChangePasswordDialog from "./ChangePasswordDialog";
import { formatTokens, usageByActivity, useAiUsage } from "../../hooks/useAiUsage";
import { useTheme } from "../../hooks/useTheme";
import { useMotionPreference } from "../../hooks/useMotionPreference";

const NOTIFY_ITEMS = [
  {
    key: "review_due",
    label: "Nhắc lịch ôn",
    hint: "Thông báo khi có mục ôn tập đến hạn.",
  },
  {
    key: "ingest",
    label: "Tài liệu xử lý xong hoặc lỗi",
    hint: "Thông báo khi tài liệu tải lên hoàn tất lập chỉ mục hoặc gặp lỗi.",
  },
  {
    key: "jobs",
    label: "Sơ đồ và tóm tắt xong hoặc lỗi",
    hint: "Thông báo khi tạo sơ đồ tư duy hoặc tóm tắt hoàn tất hoặc thất bại.",
  },
];

/**
 * V6/V7 account settings sections.
 *
 * When `activeTab` is null (default, preserved for existing unit tests), renders Usage,
 * Appearance and NKS Security stacked on one sheet. When `activeTab` is set by ProfilePage,
 * renders only the selected tab's content.
 */
export default function ProfileSections({
  laNks,
  email,
  onLogout,
  activeTab = null,
  preferencesProps = null,
}) {
  if (activeTab === "ho-so") {
    return preferencesProps ? <PreferencesProfileBlock {...preferencesProps} /> : null;
  }
  if (activeTab === "giao-dien") {
    return <AppearanceSection />;
  }
  if (activeTab === "thong-bao") {
    return <NotificationsPreferencesSection {...(preferencesProps || {})} />;
  }
  if (activeTab === "muc-dung-ai") {
    return <UsageSection />;
  }
  if (activeTab === "du-lieu-bao-mat") {
    return (
      <div className="space-y-6">
        {laNks && <SecuritySection email={email} onLogout={onLogout} standalone />}
        <PrivacyDataSection laNks={laNks} hasPasswordBlock={laNks} />
      </div>
    );
  }

  return (
    <div className="profile-sections">
      <UsageSection />
      <AppearanceSection />
      {/* Only NKS accounts have an NKS password; for a local account the section does not exist. */}
      {laNks && <SecuritySection email={email} onLogout={onLogout} />}
    </div>
  );
}

function Section({ id, title, children, standalone = false }) {
  return (
    <section
      aria-labelledby={id}
      className={standalone ? "profile-section profile-section--standalone" : "profile-section"}
    >
      <h2 id={id} className="profile-section__title">{title}</h2>
      <div className="min-w-0">{children}</div>
    </section>
  );
}

function PreferencesProfileBlock({
  prefs,
  prefsVersion = 0,
  loading = false,
  loadError = null,
  onRetryLoad,
  onSaveProfile,
  draftRef = null,
}) {
  const nhap = draftRef?.current;
  const [major, setMajor] = useState(nhap ? nhap.major : (prefs?.major ?? ""));
  const [goal, setGoal] = useState(nhap ? nhap.goal : (prefs?.goal ?? ""));
  const [dirty, setDirty] = useState(Boolean(nhap));
  // Keep unsaved edits outside this component, which unmounts on a tab switch.
  useEffect(() => {
    if (draftRef) draftRef.current = dirty ? { major, goal } : null;
  }, [draftRef, dirty, major, goal]);
  const [saving, setSaving] = useState(false);
  const [savedNotice, setSavedNotice] = useState("");
  const [saveError, setSaveError] = useState("");
  const syncedVersion = useRef(-1);

  useEffect(() => {
    if (syncedVersion.current !== prefsVersion && !dirty) {
      syncedVersion.current = prefsVersion;
      setMajor(prefs?.major ?? "");
      setGoal(prefs?.goal ?? "");
    }
  }, [prefs, prefsVersion, dirty]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!onSaveProfile || saving) return;
    setSaving(true);
    setSavedNotice("");
    setSaveError("");
    const result = await onSaveProfile({ major, goal });
    setSaving(false);
    if (result?.ok) {
      syncedVersion.current = result.version ?? prefsVersion;
      setMajor(result.data?.major ?? "");
      setGoal(result.data?.goal ?? "");
      setDirty(false);
      setSavedNotice("Đã lưu");
    } else {
      setSaveError(result?.error || "Chưa lưu được thay đổi.");
    }
  };

  return (
    <form
      onSubmit={handleSubmit}
      className="mt-6 pt-6 border-t"
      style={{ borderColor: "var(--border-color)" }}
      noValidate
    >
      {loadError && (
        <div role="alert" className="mb-4 flex flex-wrap items-center gap-3 rounded-lg border px-3.5 py-2.5 text-small"
          style={{ borderColor: "var(--border-color)", background: "var(--bg-elevated)" }}>
          <span className="text-text-primary">{loadError}</span>
          {onRetryLoad && (
            <button type="button" onClick={onRetryLoad} className="pill-action min-h-[40px]">
              <Icon name="RotateCcw" size={13} /> Thử lại
            </button>
          )}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4">
        <div className="min-w-0">
          <label htmlFor="pref-major" className="block text-small font-semibold text-text-primary">
            Ngành / lĩnh vực học
          </label>
          <input
            id="pref-major"
            type="text"
            maxLength={120}
            value={major}
            disabled={loading && !prefsVersion && !dirty}
            placeholder="Ví dụ: Công nghệ thông tin"
            onChange={(e) => {
              setMajor(e.target.value);
              setDirty(true);
              setSavedNotice("");
              setSaveError("");
            }}
            className="input-surface mt-1.5 text-body"
          />
        </div>

        <div className="min-w-0">
          <label htmlFor="pref-goal" className="block text-small font-semibold text-text-primary">
            Mục tiêu hiện tại
          </label>
          <input
            id="pref-goal"
            type="text"
            maxLength={120}
            value={goal}
            disabled={loading && !prefsVersion && !dirty}
            placeholder="Ví dụ: Hiểu sâu kiến thức"
            onChange={(e) => {
              setGoal(e.target.value);
              setDirty(true);
              setSavedNotice("");
              setSaveError("");
            }}
            className="input-surface mt-1.5 text-body"
          />
        </div>
      </div>

      {saveError && (
        <p role="alert" className="mt-3 text-small" style={{ color: "var(--err)" }}>
          {saveError}
        </p>
      )}

      <div
        className="mt-6 pt-4 border-t flex flex-wrap items-center justify-between gap-3"
        style={{ borderColor: "var(--border-color)" }}
      >
        <div className="min-h-[24px] flex items-center text-small">
          {savedNotice ? (
            <span role="status" className="inline-flex items-center gap-1.5 font-medium" style={{ color: "var(--ok)" }}>
              <Icon name="CheckCircle2" size={15} /> {savedNotice}
            </span>
          ) : (
            <span className="text-caption text-text-muted">Tối đa 120 ký tự cho mỗi ô.</span>
          )}
        </div>
        <button
          type="submit"
          disabled={saving || Boolean(loadError)}
          className="btn-seal min-h-[44px] px-5 text-small"
        >
          {saving ? <><Spinner size={14} /> Đang lưu…</> : "Lưu thay đổi"}
        </button>
      </div>
    </form>
  );
}

function NotificationsPreferencesSection({
  prefs,
  prefsVersion = 0,
  loading = false,
  loadError = null,
  onRetryLoad,
  onToggleNotify,
}) {
  const [busyKey, setBusyKey] = useState(null);
  const [statusNotice, setStatusNotice] = useState("");
  const [toggleError, setToggleError] = useState("");
  const notify = prefs?.notify || { review_due: true, ingest: true, jobs: true };

  const handleToggle = async (key) => {
    if (!onToggleNotify || busyKey) return;
    const next = !notify[key];
    setBusyKey(key);
    setStatusNotice("");
    setToggleError("");
    const result = await onToggleNotify(key, next);
    setBusyKey(null);
    if (result?.ok) {
      setStatusNotice("Đã lưu");
    } else {
      setToggleError(result?.error || "Chưa lưu được tùy chọn thông báo.");
    }
  };

  return (
    <section aria-labelledby="profile-notifications" className="space-y-4">
      <div>
        <h2 id="profile-notifications" className="text-h3 font-semibold text-text-primary">
          Thông báo
        </h2>
        <p className="mt-1 text-small text-text-secondary">
          Chọn những cập nhật bạn muốn nhận trong StudyMap. Thay đổi được lưu ngay khi bấm.
        </p>
      </div>

      {loading && !prefsVersion ? (
        <p role="status" className="flex items-center gap-2 text-small text-text-muted">
          <Spinner size={14} /> Đang tải tùy chọn thông báo…
        </p>
      ) : loadError ? (
        <div role="alert" className="flex flex-wrap items-center gap-3 rounded-lg border px-4 py-3 text-small"
          style={{ borderColor: "var(--border-color)", background: "var(--bg-elevated)" }}>
          <span className="text-text-primary">{loadError}</span>
          {onRetryLoad && (
            <button type="button" onClick={onRetryLoad} className="pill-action min-h-[44px]">
              <Icon name="RotateCcw" size={13} /> Thử lại
            </button>
          )}
        </div>
      ) : (
        <ul className="divide-y rounded-lg border" style={{ borderColor: "var(--border-color)" }}>
          {NOTIFY_ITEMS.map((item) => {
            const checked = Boolean(notify[item.key]);
            const labelId = `notify-label-${item.key}`;
            const hintId = `notify-hint-${item.key}`;
            return (
              <li
                key={item.key}
                className="flex items-center justify-between gap-4 px-4 py-3.5"
                style={{ borderColor: "var(--border-color)" }}
              >
                <div className="min-w-0">
                  <div id={labelId} className="text-body font-medium text-text-primary">
                    {item.label}
                  </div>
                  <p id={hintId} className="mt-0.5 text-small text-text-secondary">
                    {item.hint}
                  </p>
                </div>
                <button
                  type="button"
                  role="switch"
                  aria-checked={checked}
                  aria-labelledby={labelId}
                  aria-describedby={hintId}
                  disabled={Boolean(busyKey) || loading}
                  onClick={() => handleToggle(item.key)}
                  className="settings-switch shrink-0"
                >
                  <span className="settings-switch__thumb" aria-hidden="true" />
                </button>
              </li>
            );
          })}
        </ul>
      )}

      {toggleError && (
        <p role="alert" className="text-small" style={{ color: "var(--err)" }}>
          {toggleError}
        </p>
      )}
      {statusNotice && !toggleError && (
        <p role="status" className="inline-flex items-center gap-1.5 text-small font-medium" style={{ color: "var(--ok)" }}>
          <Icon name="CheckCircle2" size={15} /> {statusNotice}
        </p>
      )}
    </section>
  );
}

function UsageSection() {
  const { usage, loading, error, load } = useAiUsage();

  let body;
  if (loading && !usage) {
    body = <p role="status" className="flex items-center gap-2 text-small text-text-muted"><Spinner size={13} /> Đang tải mức sử dụng…</p>;
  } else if (error && !usage) {
    body = (
      <div className="flex flex-wrap items-center gap-3">
        <p role="alert" className="text-small text-text-secondary">Chưa tải được mức sử dụng.</p>
        <button type="button" onClick={load} className="pill-action min-h-[44px]"><Icon name="RotateCcw" size={13} /> Tải lại</button>
      </div>
    );
  } else if (!usage) {
    // The server answered without a limit: there is nothing true to draw.
    body = <p className="text-small text-text-muted">Tài khoản này chưa có thông tin mức sử dụng.</p>;
  } else {
    const het = usage.remaining <= 0;
    const sapHet = usage.percentage >= 80 && !het;
    const mau = het ? "var(--err)" : sapHet ? "var(--warn)" : "var(--accent)";
    const theoViec = usageByActivity(usage.breakdown);
    const lonNhat = theoViec.length ? theoViec[0][1] : 0;
    return (
      <Section id="profile-usage" title="Mức sử dụng AI">
        <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          <p role="status" className="text-body text-text-primary">
            <span className="font-display text-h3 font-semibold text-text-primary">{Math.round(usage.percentage)}%</span>
            {" "}hạn mức tháng này
          </p>
          <p className="text-small text-text-muted">Gói {usage.plan}</p>
        </div>
        <div className="mt-2 h-2 overflow-hidden rounded-full" style={{ background: "var(--bg-elevated)" }}
             role="progressbar" aria-label="Mức sử dụng AI tháng này"
             aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.min(100, Math.round(usage.percentage))}>
          <div className="h-full" style={{ width: `${Math.min(100, usage.percentage)}%`, background: mau }} />
        </div>
        <dl className="mt-3 grid grid-cols-2 gap-x-5 gap-y-2 sm:grid-cols-3">
          <div><dt className="text-caption text-text-muted">Đã dùng</dt><dd className="text-small text-text-primary">{formatTokens(usage.used)} token</dd></div>
          <div><dt className="text-caption text-text-muted">Còn lại</dt><dd className="text-small text-text-primary">{formatTokens(usage.remaining)} token</dd></div>
          <div><dt className="text-caption text-text-muted">Đặt lại</dt><dd className="text-small text-text-primary">{new Date(usage.reset_at).toLocaleDateString("vi-VN")}</dd></div>
        </dl>
        {het && (
          <p className="mt-3 flex items-start gap-2 text-small text-text-primary">
            <Icon name="TriangleAlert" size={15} className="mt-0.5 shrink-0" style={{ color: "var(--err)" }} />
            Đã hết hạn mức tháng này. Các việc dùng AI sẽ chạy lại sau ngày đặt lại.
          </p>
        )}
        {sapHet && (
          <p className="mt-3 flex items-start gap-2 text-small text-text-primary">
            <Icon name="TriangleAlert" size={15} className="mt-0.5 shrink-0" style={{ color: "var(--warn)" }} />
            Sắp hết hạn mức tháng này.
          </p>
        )}
        {theoViec.length > 0 && (
          <div className="mt-5">
            <h3 className="text-small font-medium text-text-secondary">Dùng vào việc gì</h3>
            <ul className="mt-2 space-y-2">
              {theoViec.map(([nhan, tong]) => (
                <li key={nhan} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1">
                  <span className="text-small text-text-primary truncate">{nhan}</span>
                  <span className="text-small text-text-muted tabular-nums">{formatTokens(tong)}</span>
                  <span aria-hidden className="col-span-2 h-1 rounded-full" style={{ background: "var(--bg-elevated)" }}>
                    <span className="block h-full rounded-full" style={{ width: `${lonNhat ? Math.max(2, (tong / lonNhat) * 100) : 0}%`, background: "var(--slate)" }} />
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </Section>
    );
  }
  return <Section id="profile-usage" title="Mức sử dụng AI">{body}</Section>;
}

function SecuritySection({ email, onLogout, standalone = false }) {
  const [moDoiMatKhau, setMoDoiMatKhau] = useState(false);
  return (
    <Section id="profile-security" title="Mật khẩu" standalone={standalone}>
      <button type="button" className="pill-action min-h-[44px]" onClick={() => setMoDoiMatKhau(true)}>
        <Icon name="KeyRound" size={14} /> Đổi mật khẩu
      </button>
      <p className="mt-2 text-caption text-text-muted">Đổi mật khẩu xong, StudyMap đăng xuất mọi thiết bị và mời bạn đăng nhập lại.</p>
      <ChangePasswordDialog
        open={moDoiMatKhau}
        email={email}
        onClose={() => setMoDoiMatKhau(false)}
        onDoiXong={() => { setMoDoiMatKhau(false); onLogout?.({ lyDo: "doi-mat-khau" }); }}
      />
    </Section>
  );
}

function PrivacyDataSection({ laNks, hasPasswordBlock }) {
  return (
    <section
      aria-labelledby="profile-privacy"
      className={hasPasswordBlock ? "pt-6 border-t space-y-3" : "space-y-3"}
      style={hasPasswordBlock ? { borderColor: "var(--border-color)" } : undefined}
    >
      <h2 id="profile-privacy" className="text-h3 font-semibold text-text-primary">
        Dữ liệu và bảo mật
      </h2>
      <p className="text-small text-text-secondary">
        Tài liệu, sơ đồ, tóm tắt, bài luyện tập và tùy chọn cá nhân chỉ thuộc về tài khoản của bạn.
      </p>
      <ul className="space-y-2 text-small text-text-secondary list-disc pl-5">
        <li>Màu nền và tùy chọn giảm chuyển động được lưu riêng trên trình duyệt hiện tại.</li>
        <li>Ngành học, mục tiêu và tùy chọn thông báo được đồng bộ theo tài khoản của bạn.</li>
        {!laNks && (
          <li>
            Tài khoản đăng nhập bằng email đặt lại mật khẩu qua liên kết dùng một lần do quản trị viên cấp.
          </li>
        )}
      </ul>
    </section>
  );
}

// V93-F4 (P1/P13): appearance for this browser — theme previews and a motion choice. Nothing here
// is stored on the account; the wording says so.
function RadioCards({ label, options, value, onChange }) {
  const refs = useRef([]);
  const index = Math.max(0, options.findIndex((o) => o.value === value));
  const move = (to) => {
    const next = (to + options.length) % options.length;
    onChange(options[next].value);
    refs.current[next]?.focus();
  };
  return (
    <div role="radiogroup" aria-label={label} className="appearance-options">
      {options.map((o, i) => (
        <button key={o.value} type="button" role="radio" aria-checked={o.value === value}
          ref={(el) => { refs.current[i] = el; }} tabIndex={i === index ? 0 : -1}
          className="appearance-option" onClick={() => onChange(o.value)}
          onKeyDown={(e) => {
            if (e.key === "ArrowRight" || e.key === "ArrowDown") { e.preventDefault(); move(i + 1); }
            else if (e.key === "ArrowLeft" || e.key === "ArrowUp") { e.preventDefault(); move(i - 1); }
          }}>
          {o.preview}
          <span className="appearance-option__label">{o.label}</span>
          {o.hint && <span className="appearance-option__hint">{o.hint}</span>}
        </button>
      ))}
    </div>
  );
}

const ThemePreview = ({ dark }) => (
  <span className={`appearance-preview${dark ? " appearance-preview--dark" : ""}`} aria-hidden="true">
    <span className="appearance-preview__bar" />
    <span className="appearance-preview__card"><span /><span /></span>
  </span>
);

function AppearanceSection() {
  const { isDark, setLight, setDark } = useTheme();
  const { pref, choose, saved } = useMotionPreference();
  const systemReduces = typeof window !== "undefined" && Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches);
  return (
    <Section id="profile-appearance" title="Giao diện">
      <p className="text-small text-text-secondary mb-3">Chỉ lưu trên trình duyệt này, không đồng bộ sang thiết bị khác.</p>
      <h3 className="text-small font-medium text-text-secondary mb-2">Màu nền</h3>
      <RadioCards label="Màu nền" value={isDark ? "dark" : "light"}
        onChange={(v) => (v === "dark" ? setDark() : setLight())}
        options={[
          { value: "light", label: "Nền sáng", preview: <ThemePreview dark={false} /> },
          { value: "dark", label: "Nền tối", preview: <ThemePreview dark /> },
        ]} />
      <h3 className="text-small font-medium text-text-secondary mt-4 mb-2">Chuyển động</h3>
      <RadioCards label="Chuyển động" value={pref} onChange={choose}
        options={[
          { value: "system", label: "Theo hệ thống", hint: systemReduces ? "Thiết bị đang yêu cầu giảm chuyển động" : "Thiết bị không yêu cầu giảm chuyển động" },
          { value: "reduce", label: "Giảm chuyển động", hint: "Tắt hiệu ứng chuyển cảnh và hoạt ảnh trên trình duyệt này" },
        ]} />
      {!saved && (
        <p role="alert" className="mt-2 text-small text-text-primary">Trình duyệt đang chặn lưu cục bộ: lựa chọn chỉ áp dụng cho lần mở trang này.</p>
      )}
    </Section>
  );
}
