// Logic THUẦN của form đăng nhập, tách khỏi Login.jsx.
import { isValidEmail, isValidPassword } from "./validate";

export const PROVIDER_MAC_DINH = "local";
export const PROVIDERS = ["local"];

/** Kiểm dữ liệu đăng nhập local. Trả `null` khi hợp lệ, hoặc câu báo lỗi. */
export function kiemTra({ email = "", password = "" } = {}) {
  if (!isValidEmail(email)) return "Email chưa hợp lệ.";
  if (!isValidPassword(password)) return "Mật khẩu cần ít nhất 8 ký tự.";
  return null;
}

/**
 * Thông báo hiện ở màn hình đăng nhập sau khi bị đăng xuất có chủ đích.
 *
 * Truyền bằng MÃ trong query (`/login?tb=doi-mat-khau`), không truyền câu chữ.
 * Mã lạ ⇒ chuỗi rỗng ⇒ không hiện gì.
 */
export const MA_THONG_BAO = { DOI_MAT_KHAU: "doi-mat-khau" };

const _THONG_BAO = {
  [MA_THONG_BAO.DOI_MAT_KHAU]:
    "Đã đổi mật khẩu. Vui lòng đăng nhập lại bằng mật khẩu mới.",
};

export function thongBaoSauDangXuat(ma) {
  return _THONG_BAO[String(ma || "")] || "";
}
