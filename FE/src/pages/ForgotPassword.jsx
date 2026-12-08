import { Link } from "react-router-dom";
import AuthFrame from "./AuthFrame";
import { Icon } from "../components/ui/Icon";

// V7 gap F3: StudyMap khong gui email dat lai mat khau; quan tri vien tao link dung mot lan (/reset-password).
export default function ForgotPassword() {
  return (
    <AuthFrame
      kicker="Khôi phục truy cập"
      title="Quên mật khẩu"
      lede="StudyMap không gửi email đặt lại mật khẩu tự động."
      footer={<Link to="/" className="auth-back">← Về trang giới thiệu</Link>}
    >
      <div className="space-y-4">
        <div
          className="rounded-[14px] border p-4 space-y-3 text-small text-text-secondary"
          style={{ background: "var(--bg-card)", borderColor: "var(--border-color)" }}
        >
          <p className="flex items-start gap-2.5 text-text-primary font-semibold">
            <Icon name="KeyRound" size={16} className="mt-0.5 shrink-0" style={{ color: "var(--accent)" }} />
            Liên hệ quản trị viên để nhận liên kết đặt lại mật khẩu dùng một lần.
          </p>
          <ol className="list-decimal pl-5 space-y-2 leading-relaxed">
            <li>
              Liên hệ quản trị viên StudyMap kèm email đăng ký tài khoản để được cấp liên kết khôi phục dùng một lần (hiệu lực 30 phút).
            </li>
            <li>
              Mở liên kết đó để truy cập trang{" "}
              <code className="font-mono text-caption px-1.5 py-0.5 rounded" style={{ background: "var(--bg-elevated)" }}>
                /reset-password
              </code>{" "}
              và đặt mật khẩu mới.
            </li>
            <li>
              Nếu bạn đăng nhập bằng tài khoản NKS, khôi phục mật khẩu tại cổng NKS.
            </li>
          </ol>
        </div>

        <Link to="/login" className="btn-seal auth-submit inline-flex items-center justify-center">
          Quay lại đăng nhập
        </Link>
      </div>
    </AuthFrame>
  );
}
