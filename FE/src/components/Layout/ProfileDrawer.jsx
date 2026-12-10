import ProfileView from "./ProfileView";

/** Khung hồ sơ tài khoản — bọc `ProfileView` cho cả trang `/app/profile` và modal. */
export default function ProfileDrawer({
  open,
  hoSo,
  onClose,
  variant = "modal",
  phanThem = null,
  settingsTabs = null,
  activeTab = "ho-so",
  onTabChange = null,
}) {
  if (!open || !hoSo) return null;

  return (
    <ProfileView
      hoSo={hoSo}
      onClose={onClose}
      variant={variant}
      phanThem={phanThem}
      settingsTabs={settingsTabs}
      activeTab={activeTab}
      onTabChange={onTabChange}
    />
  );
}
