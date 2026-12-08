// V7 gap F1: cau hinh 5 tab trang Cai dat (/app/profile).
export const SETTINGS_TABS = [
  { key: "ho-so", label: "Hồ sơ cá nhân", icon: "UserRound" },
  { key: "giao-dien", label: "Giao diện", icon: "Sun" },
  { key: "thong-bao", label: "Thông báo", icon: "Bell" },
  { key: "muc-dung-ai", label: "Mức dùng AI", icon: "Sparkles" },
  { key: "du-lieu-bao-mat", label: "Dữ liệu và bảo mật", icon: "ShieldCheck" },
];

const VALID_KEYS = new Set(SETTINGS_TABS.map((t) => t.key));

export function resolveSettingsTab(raw) {
  const value = String(raw || "").trim();
  return VALID_KEYS.has(value) ? value : "ho-so";
}
