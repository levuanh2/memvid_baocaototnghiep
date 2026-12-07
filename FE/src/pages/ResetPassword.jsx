import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import AuthFrame, { AuthError } from "./AuthFrame";
import Spinner from "../components/ui/Spinner";
import { isValidPassword, passwordsMatch } from "../auth/validate";
import { resetPassword } from "../utils/api";

const LOI = {
  invalid_reset_link: "Liên kết này đã dùng, đã hết hạn hoặc không đúng. Hãy xin một liên kết mới.",
  weak_password: "Mật khẩu cần ít nhất 8 ký tự.",
};

// The token is read once from the fragment, which browsers never send to a server.
const tokenTuUrl = () => (typeof window === "undefined" ? "" : window.location.hash.slice(1));

export default function ResetPassword() {
  const [token] = useState(tokenTuUrl);
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState(token ? null : LOI.invalid_reset_link);
  const [done, setDone] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  // Take the token out of the address bar and history at once, whatever happens next (Codex
  // #259 P2). It lives only in this component's state from here on.
  useEffect(() => {
    if (window.location.hash) window.history.replaceState(null, "", window.location.pathname);
  }, []);

  const onSubmit = async (e) => {
    e.preventDefault();
    if (!isValidPassword(password)) return setError(LOI.weak_password);
    if (!passwordsMatch(password, confirm)) return setError("Mật khẩu nhập lại không khớp.");
    setSubmitting(true);
    try {
      await resetPassword({ token, password });
      setDone(true);
    } catch (err) {
      setError(LOI[err?.code] || "Chưa đặt được mật khẩu. Thử lại sau ít phút.");
    } finally {
      setSubmitting(false);
    }
  };

  if (done) {
    return (
      <AuthFrame
        kicker="Hoàn tất khôi phục"
        title="Đã đặt mật khẩu mới"
        lede="Mọi phiên đăng nhập cũ đã bị đăng xuất. Đăng nhập lại bằng mật khẩu mới."
        footer={<Link to="/" className="auth-back">← Về trang giới thiệu</Link>}
      >
        <Link to="/login" className="btn-seal auth-submit inline-flex items-center justify-center">Đăng nhập</Link>
      </AuthFrame>
    );
  }

  const invalid = error ? { "aria-invalid": "true", "aria-describedby": "auth-error" } : {};
  return (
    <AuthFrame
      kicker="Khôi phục truy cập"
      title="Đặt mật khẩu mới"
      lede="Liên kết này dùng được một lần và hết hạn sau 30 phút."
      footer={(
        <>
          <p className="auth-switch"><Link to="/login">Quay lại đăng nhập</Link></p>
          <Link to="/" className="auth-back">← Về trang giới thiệu</Link>
        </>
      )}
    >
      <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
        <div className="auth-field">
          <label htmlFor="reset-password" className="auth-label">Mật khẩu mới</label>
          <input id="reset-password" type="password" autoComplete="new-password" value={password}
            {...invalid} onChange={(e) => setPassword(e.target.value)} className="input-surface" />
        </div>
        <div className="auth-field">
          <label htmlFor="reset-confirm" className="auth-label">Nhập lại mật khẩu mới</label>
          <input id="reset-confirm" type="password" autoComplete="new-password" value={confirm}
            {...invalid} onChange={(e) => setConfirm(e.target.value)} className="input-surface" />
        </div>
        <AuthError error={error} />
        <button type="submit" disabled={submitting || !token}
          className="btn-seal auth-submit inline-flex items-center justify-center gap-2 disabled:opacity-60">
          {submitting ? <><Spinner size={14} /> Đang lưu…</> : "Đặt mật khẩu mới"}
        </button>
      </form>
    </AuthFrame>
  );
}
