import { useCallback, useEffect, useRef, useState } from "react";
import { registerUser, loginUser, logoutUser, getCurrentUser } from "../utils/api";
import { getToken, setToken, clearToken, TOKEN_KEY } from "./tokenStore";
import { installUnauthorizedHandler } from "./authEvents";
import { caiDatKiemTraKhoiPhuc } from "./khoiPhucBfcache";
import { xoaDuLieuPhienNguoiDung } from "./phienNguoiDung";
import { quenGrant } from "./grantNks";
import { AuthContext } from "./context";

// Map backend error codes → friendly Vietnamese messages for the forms.
function friendlyError(err) {
  const code = err?.code || "";
  if (code === "invalid_credentials") return "Email hoặc mật khẩu không đúng.";
  if (code === "email_exists") return "Email này đã được đăng ký.";
  if (code === "invalid_email") return "Email chưa hợp lệ.";
  if (code === "weak_password") return "Mật khẩu cần ít nhất 8 ký tự.";
  if (code === "rate_limited") return "Bạn thử quá nhiều lần. Vui lòng đợi một chút.";
  if (err?.status === 0 || err?.name === "TypeError") return "Không kết nối được máy chủ.";
  return "Đã có lỗi xảy ra. Vui lòng thử lại.";
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  // True while the session is checked again after another tab changed the token (see below).
  const [kiemLai, setKiemLai] = useState(false);
  // Listener `pageshow` đăng ký MỘT lần nhưng phải đọc được người dùng ở thời điểm
  // sự kiện xảy ra. Đọc qua ref, không đóng gói giá trị lúc đăng ký — nếu không nó
  // mãi mãi so với `null` của lần render đầu.
  const userRef = useRef(null);
  userRef.current = user;

  // Another tab signed in, out, or as someone else (Codex review of PR 281, 2026-12-10). While
  // /auth/me is asked again, `kiemLai` makes ProtectedRoute cover the page (nothing private is
  // visible, but nothing unmounts). Same person (a new login of the same account): the cover goes
  // and the page, with whatever was being typed, stays. Someone else: `user` changes and
  // ProtectedRoute remounts the private views (keyed by user id), so no state or late answer of
  // the previous account survives. Nobody: the user is dropped and the gate goes to /login.
  // Same-tab login/logout never fire this ("storage" only reaches the other tabs).
  useEffect(() => {
    if (typeof window === "undefined") return undefined;
    let lan = 0;
    const doi = async (e) => {
      if (e.key !== TOKEN_KEY && e.key !== null) return;
      const id = ++lan;
      const bo = () => { xoaDuLieuPhienNguoiDung(); setUser(null); };
      if (!getToken()) { bo(); return; }
      setKiemLai(true);
      try {
        const u = await getCurrentUser(); // null on 401 (clears token)
        if (id !== lan) return;
        if (!u) bo();
        else setUser((truoc) => (truoc && truoc.id === u.id ? truoc : u));
      } catch {
        if (id === lan) { clearToken(); bo(); }
      } finally {
        if (id === lan) setKiemLai(false);
      }
    };
    window.addEventListener("storage", doi);
    return () => { lan += 1; window.removeEventListener("storage", doi); };
  }, []);

  // Restore session on mount: if a token exists, validate it via /auth/me.
  useEffect(() => {
    let alive = true;
    (async () => {
      if (!getToken()) {
        // Không có phiên ⇒ không được còn state của phiên nào. Ca thật: token của A
        // hết hạn và bị `getCurrentUser` xoá ở một lần tải trước, nhưng tên tài liệu
        // của A vẫn nằm trong localStorage; B đăng nhập sau đó là thấy chúng.
        xoaDuLieuPhienNguoiDung();
        if (alive) setLoading(false);
        return;
      }
      try {
        const u = await getCurrentUser(); // null on 401 (clears token)
        // `/auth/me` khớp `AUTH_PATH_RE` nên 401 ở ĐÂY **không** phát
        // `auth:unauthorized` — cố ý, vì lượt thăm dò phiên không được kéo theo một
        // vòng đăng xuất toàn cục. Hệ quả là nhánh dọn kia không bao giờ chạy cho
        // token hết hạn, nên phải dọn tại chỗ.
        if (!u) xoaDuLieuPhienNguoiDung();
        if (alive) setUser(u || null);
      } catch {
        clearToken();
        xoaDuLieuPhienNguoiDung();
        if (alive) setUser(null);
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => { alive = false; };
  }, []);

  // Global sign-out signal: apiFetch fires `auth:unauthorized` when a protected app
  // API returns 401 (expired/invalid token) → clear the token and drop the user so
  // ProtectedRoute redirects to /login?next=<current>.
  // Hết phiên vì token hỏng/hết hạn cũng là ĐỔI NGƯỜI DÙNG dưới góc nhìn của trình
  // duyệt này — dọn y như đăng xuất chủ động, nếu không thì đường "token hết hạn"
  // vẫn để lại đúng những gì đường đăng xuất vừa được sửa để xoá.
  useEffect(() => installUnauthorizedHandler(() => {
    xoaDuLieuPhienNguoiDung();
    setUser(null);
  }), []);

  // Trang được khôi phục từ bfcache: React không mount lại nên KHÔNG hàng rào nào
  // ở trên chạy, và giao diện cũ của người dùng trước vẫn nằm nguyên trên màn hình.
  // Hỏi lại server một lần, và chỉ giữ màn hình đó nếu vẫn đúng người.
  //
  // Khác người ⇒ huỷ HẲN phiên (token + state + user) rồi để `ProtectedRoute` đá về
  // `/login`. Chỉ `setUser(người mới)` là KHÔNG đủ: `Workspace` vẫn đang mount với
  // dữ liệu của người cũ trong `useState`, đổi context không dọn được chỗ đó. Cái
  // giá là người mới phải đăng nhập lại trong tab đó — đắt hơn một chút so với việc
  // để lộ tài liệu của người khác.
  useEffect(() => caiDatKiemTraKhoiPhuc({
    layIdDangHienThi: () => userRef.current?.id,
    layUser: getCurrentUser,
    onHuy: () => {
      clearToken();
      xoaDuLieuPhienNguoiDung();
      setUser(null);
    },
  }), []);

  // `provider` là tham số THỨ BA, tuỳ chọn: `login(email, password)` giữ nguyên chữ
  // ký cũ nên trang Login hiện tại không phải sửa. Chọn provider là việc của giao
  // diện sau này; ở đây chỉ mở đường cho nó.
  // Tham số đầu là ĐỊNH DANH, không nhất thiết là email: local dùng email, NKS dùng
  // username. `login(email, password)` giữ nguyên chữ ký cũ nên mọi caller cũ không
  // phải sửa. Phiên sau khi đăng nhập giống hệt nhau bất kể provider nào — chỉ có
  // token StudyMap được lưu, không bao giờ có gì của provider ngoài.
  const login = useCallback(async (dinhDanh, password, provider) => {
    setError("");
    try {
      const laProviderNgoai = Boolean(provider) && provider !== "local";
      const { token, user: u } = await loginUser(
        laProviderNgoai
          ? { username: dinhDanh, password, provider }
          : { email: dinhDanh, password },
      );
      // Đăng nhập là ĐỔI NGƯỜI DÙNG. Chứng từ ghi của người trước — nếu tab này chưa
      // tải lại — thuộc về một user_id khác và máy chủ sẽ từ chối nó; quên ngay ở đây
      // để người mới được hỏi mật khẩu như bình thường, thay vì gặp một lỗi lạ.
      quenGrant();
      setToken(token);
      setUser(u);
      return u;
    } catch (err) {
      setError(friendlyError(err));
      throw err;
    }
  }, []);

  const register = useCallback(async ({ email, password, display_name }) => {
    setError("");
    try {
      const { token, user: u } = await registerUser({ email, password, display_name });
      setToken(token);
      setUser(u);
      return u;
    } catch (err) {
      setError(friendlyError(err));
      throw err;
    }
  }, []);

  const logout = useCallback(async () => {
    await logoutUser();       // best-effort server call
    clearToken();
    // State trong React mất theo component lúc `Workspace` unmount, nhưng
    // localStorage thì không: tên tài liệu và job đang chạy của người vừa đăng xuất
    // sẽ được người kế tiếp đọc lại trên cùng trình duyệt. Xoá TRƯỚC khi
    // `setUser(null)` đẩy đi redirect, để không có cửa sổ nào mount lại và đọc trúng.
    xoaDuLieuPhienNguoiDung();
    setUser(null);
    setError("");
  }, []);

  const refreshUser = useCallback(async () => {
    try {
      const u = await getCurrentUser();
      setUser(u || null);
      return u;
    } catch {
      setUser(null);
      return null;
    }
  }, []);

  // `/auth/me` (refreshUser) không mang phone/avatar — xem ProfileDrawer. Khi NKS trả
  // về hồ sơ mới sau khi lưu, nơi gọi (trang Hồ sơ) đẩy thẳng các trường đó vào đây để
  // AccountMenu và mọi nơi khác đọc `user` đều thấy ngay, không cần một bản sao state
  // song song như trước (Round 7 — trước đó bản sao này chỉ sống trong AccountMenu).
  //
  // `expectUserId`: id của người đang đăng nhập TẠI THỜI ĐIỂM lưu hồ sơ bắt đầu. Một
  // lần lưu chậm có thể về sau khi người dùng đã đăng xuất rồi người KHÁC đăng nhập
  // trên cùng tab — không kiểm danh tính thì dữ liệu của người cũ ghi đè lên `user`
  // của người mới. Khớp đúng danh tính mới merge; lệch thì bỏ qua lặng lẽ, coi như
  // một lần lưu đã quá hạn sử dụng (độc giả tiếp theo không có gì để mất ở đây — hồ
  // sơ của HỌ không hề bị đụng tới trên máy chủ, chỉ là giao diện không cập nhật).
  const updateUserFields = useCallback((partial, expectUserId) => {
    setUser((u) => {
      if (!u) return u;
      if (expectUserId != null && u.id !== expectUserId) return u;
      return { ...u, ...partial };
    });
  }, []);

  const value = { user, loading, kiemLai, error, setError, login, register, logout, refreshUser, updateUserFields };
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
