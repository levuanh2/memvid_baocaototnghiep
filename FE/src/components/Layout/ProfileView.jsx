import { useEffect, useRef } from "react";
import Modal from "../ui/Modal";
import Avatar from "../ui/Avatar";
import { Icon } from "../ui/Icon";
import AppFrame from "../study/AppFrame";
import AppTopbar from "../study/AppTopbar";

/**
 * Phần HIỂN THỊ của ngăn hồ sơ — không hook mạng, không state nghiệp vụ.
 *
 * Tách khỏi `ProfileDrawer` khi ngăn này có thêm chế độ sửa: chế độ sửa cần state
 * thật, mà kho này test ở env node không có DOM (xem `phienNguoiDung.test.js`). Giữ
 * phần vẽ ở một hàm thuần thì nó vẫn gọi thẳng được như một hàm bình thường và trả
 * về cây element — dữ liệu đọc được — thay vì phải render.
 *
 * KHÔNG có ô "Tên hiển thị" ở chế độ sửa: đo thật cho thấy `name` của NKS độc lập
 * với firstname/lastname và endpoint ghi không có tham số nào đặt nó.
 *
 * Round 7: `variant="page"` vẽ CÙNG nội dung này như một trang riêng thay vì hộp
 * thoại — không Modal bọc ngoài, có nút quay lại và tự nhận focus vào tiêu đề khi
 * mở. `variant="modal"` (mặc định) giữ nguyên hành vi cũ, không đổi gì — không còn
 * nơi nào trong sản phẩm mount nó nữa (AccountMenu giờ điều hướng sang trang), chỉ
 * giữ lại để không phải viết lại `ProfileDrawer` thành hai bản logic song song.
 */
export default function ProfileView({
  hoSo, onClose, laNks, dangSua, dangTai, onSua, rongHon, khoiAnh, children,
  variant = "modal",
  // V6: sections under the personal details on the PAGE (usage, appearance, security).
  // An element built by the caller, so this function stays hook-free.
  phanThem = null,
  // V7 gap F1: 5 settings tabs when rendered as page.
  settingsTabs = null,
  activeTab = "ho-so",
  onTabChange = null,
}) {
  if (!hoSo) return null;

  const hienChiTietHoSo = variant !== "page" || !settingsTabs || activeTab === "ho-so";

  const body = hienChiTietHoSo ? (
    <>
      {variant === "page" && settingsTabs && (
        <div className="mb-6">
          <h2 id="settings-personal-heading" className="text-h3 font-semibold text-text-primary">
            Hồ sơ cá nhân
          </h2>
          <p className="mt-1 text-small text-text-secondary">
            Giới thiệu một chút để không gian học gần với bạn hơn.
          </p>
        </div>
      )}

      {/* Danh tính: ảnh lớn, tên, nơi đăng nhập.
          `khoiAnh` thay chỗ tấm ảnh khi tài khoản đổi được ảnh — nó tự mang ảnh,
          nút bấm và trạng thái xem trước của riêng nó. */}
      {khoiAnh}
      <div className={`flex items-center gap-4${khoiAnh ? " mt-4" : ""}`}>
        {!khoiAnh && <Avatar src={hoSo.avatar} chuCai={hoSo.chuCai} size={72} />}
        <div className="min-w-0 flex-1">
          <div className="font-display text-h3 font-semibold text-text-primary truncate" title={hoSo.ten}>
            {hoSo.ten}
          </div>
          {hoSo.nhaCungCap && (
            <div className="mt-1 font-mono text-metadata uppercase text-text-muted">
              {hoSo.nhaCungCap}
            </div>
          )}
        </div>
        {laNks && !dangSua && (
          <button
            onClick={onSua}
            disabled={dangTai}
            type="button"
            aria-label="Chỉnh sửa hồ sơ tại NKS"
            className="pill-action profile-edit-action flex-shrink-0"
            title="Chỉnh sửa hồ sơ tại NKS"
          >
            <Icon name={dangTai ? "Clock" : "Pencil"} size={14} />
            <span>{dangTai ? "Đang mở…" : "Chỉnh sửa"}</span>
          </button>
        )}
      </div>

      {/* Trường chỉ đọc — trường vắng thì KHÔNG có dòng, không hiện ô trống có nhãn. */}
      <dl className={`mt-6 grid grid-cols-1 gap-x-8 gap-y-4${variant === "page" ? " sm:grid-cols-2" : ""}`}>
        {hoSo.dong.map((d) => (
          <div key={d.khoa} className="min-w-0">
            <dt className="font-mono text-metadata uppercase text-text-muted">{d.nhan}</dt>
            <dd className="mt-1 text-body text-text-primary break-words">{d.giaTri}</dd>
          </div>
        ))}
      </dl>

      {children}

      {hoSo.nhaCungCap === "NKS" && !dangSua && (
        <p className="mt-6 pt-4 border-t text-small text-text-muted"
          style={{ borderColor: "var(--border-color)" }}>
          Hồ sơ này do NKS quản lý. Thông tin và ảnh đại diện sửa ở đây được ghi thẳng sang
          NKS; riêng tên hiển thị phải sửa tại tài khoản NKS.
        </p>
      )}
      {hoSo.nhaCungCap !== "NKS" && variant === "page" && (
        <p className="mt-6 pt-4 border-t text-small text-text-muted"
          style={{ borderColor: "var(--border-color)" }}>
          Thông tin của tài khoản đăng nhập bằng email chưa sửa được trong StudyMap.
        </p>
      )}
      {variant === "page" && phanThem}
    </>
  ) : (
    phanThem
  );

  if (variant === "page") {
    return (
      <ProfilePageShell
        onBack={onClose}
        settingsTabs={settingsTabs}
        activeTab={activeTab}
        onTabChange={onTabChange}
      >
        {body}
      </ProfilePageShell>
    );
  }

  return (
    <Modal open title="Hồ sơ tài khoản" onClose={onClose} maxWidth={rongHon ? 620 : 460}>
      <div className="px-5 py-6">{body}</div>
    </Modal>
  );
}

/**
 * Khung trang — không phải hộp thoại: nút quay lại, tiêu đề tự nhận focus khi mở.
 *
 * `onBack` undefined (đang lưu dở) ⇒ nút bị VÔ HIỆU HOÁ, không phải rơi về một
 * điều hướng mặc định.
 */
function ProfilePageShell({ onBack, settingsTabs, activeTab, onTabChange, children }) {
  const tieuDeRef = useRef(null);
  const tabRefs = useRef([]);

  useEffect(() => { tieuDeRef.current?.focus(); }, []);

  const handleTabKeyDown = (e, index) => {
    if (!settingsTabs?.length || !onTabChange) return;
    let next = null;
    if (e.key === "ArrowRight" || e.key === "ArrowDown") {
      next = (index + 1) % settingsTabs.length;
    } else if (e.key === "ArrowLeft" || e.key === "ArrowUp") {
      next = (index - 1 + settingsTabs.length) % settingsTabs.length;
    } else if (e.key === "Home") {
      next = 0;
    } else if (e.key === "End") {
      next = settingsTabs.length - 1;
    }
    if (next === null) return;
    e.preventDefault();
    onTabChange(settingsTabs[next].key);
    tabRefs.current[next]?.focus();
  };

  // V7 (owner, 2026-12-07): the "Cài đặt" page sits in the app frame like every signed-in page.
  return (
    <AppFrame navLocked={!onBack}>
      {({ openMenu, menuOpen, menuControls, unread }) => (
        <div className="app-page">
          <a href="#main-content" className="skip-link">Bỏ qua đến nội dung chính</a>
          <header className="app-page__topbar" inert={!onBack ? "" : undefined}>
            <AppTopbar crumb="Cài đặt" onMenu={openMenu} menuOpen={menuOpen} menuControls={menuControls} unread={unread} />
          </header>
          <main id="main-content" tabIndex={-1} className="app-main max-w-[1040px] px-5 lg:px-9 py-7 lg:py-10">
            <p className="app-page__eyebrow">Cá nhân</p>
            {/* Back sits on the title's row (round7-1 QA: it must not push the title down). */}
            <div className="flex items-center gap-2">
              <button type="button" onClick={onBack} disabled={!onBack} aria-label="Quay lại"
                className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center gap-1.5 rounded-lg text-small text-text-muted hover:text-accent transition-theme disabled:opacity-50 disabled:pointer-events-none">
                <Icon name="ArrowLeft" size={18} aria-hidden="true" />
              </button>
              <h1 ref={tieuDeRef} tabIndex={-1} className="app-page__title outline-none">
                Hồ sơ tài khoản
              </h1>
            </div>
            <p className="app-page__subtitle">Mọi tùy chọn được giải thích bằng tác động thực tế.</p>

            {settingsTabs?.length ? (
              <div className="mt-6 settings-layout">
                <div
                  role="tablist"
                  aria-label="Mục cài đặt"
                  className="settings-nav"
                >
                  {settingsTabs.map((tab, i) => {
                    const selected = tab.key === activeTab;
                    return (
                      <button
                        key={tab.key}
                        ref={(el) => { tabRefs.current[i] = el; }}
                        id={`settings-tab-${tab.key}`}
                        type="button"
                        role="tab"
                        aria-selected={selected}
                        aria-controls="settings-tabpanel"
                        tabIndex={selected ? 0 : -1}
                        onClick={() => onTabChange?.(tab.key)}
                        onKeyDown={(e) => handleTabKeyDown(e, i)}
                        className="settings-tab"
                      >
                        <Icon name={tab.icon} size={17} aria-hidden="true" />
                        <span>{tab.label}</span>
                      </button>
                    );
                  })}
                </div>
                <div
                  id="settings-tabpanel"
                  role="tabpanel"
                  aria-labelledby={`settings-tab-${activeTab}`}
                  className="surface-card settings-panel px-5 py-6 sm:px-7 sm:py-8 min-w-0"
                >
                  {children}
                </div>
              </div>
            ) : (
              <div className="surface-card mt-6 px-5 py-6 sm:px-7 sm:py-8">{children}</div>
            )}
          </main>
        </div>
      )}
    </AppFrame>
  );
}
