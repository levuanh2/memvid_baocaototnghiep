import { useCallback, useEffect, useRef, useState } from "react";
import { registerUser, loginUser, logoutUser, getCurrentUser } from "../utils/api";
import { getToken, setToken, clearToken, TOKEN_KEY } from "./tokenStore";
import { installUnauthorizedHandler } from "./authEvents";
import { caiDatKiemTraKhoiPhuc } from "./khoiPhucBfcache";
import { nhanChuDuLieu, xoaDuLieuPhienNguoiDung } from "./phienNguoiDung";
import { quenGrant } from "./grantNks";
import { AuthContext } from "./context";
import { taiLaiTrang } from "./taiLaiTrang";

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

// How long a session check after another tab's change may take before the cover offers a retry.
const KIEM_TOI_DA_MS = 10000;

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  // Set while another tab's token change is resolved (false | "dang" | "dang-xuat" | "loi").
  const [kiemLai, setKiemLai] = useState(false);
  // Listener `pageshow` đăng ký MỘT lần nhưng phải đọc được người dùng ở thời điểm
  // sự kiện xảy ra. Đọc qua ref, không đóng gói giá trị lúc đăng ký — nếu không nó
  // mãi mãi so với `null` của lần render đầu.
  const userRef = useRef(null);
  userRef.current = user;

  // Last person signed in on this page (kept after logout): the in-memory stores (query cache,
  // page state, study selection) may still hold their data.
  const chuCuRef = useRef(null);
  if (user) chuCuRef.current = user.id;

  // Another tab signed in, out, or as someone else (Codex review of PR 281, rounds 3-6,
  // 2026-12-10). `kiemLai` makes ProtectedRoute cover the page: nothing private is visible and
  // nothing unmounts, so what was being typed survives while the identity is unknown.
  //   "dang"     /auth/me is being asked for the new token;
  //   "dang-xuat" no valid token (signed out elsewhere): wait, the usual next step is signing in
  //              again in that tab, which fires this again;
  //   "loi"      /auth/me could not be asked (network): the cover offers a retry.
  // Same person: the cover goes, the page stays. Anyone else: full page load, so no in-memory
  // store of the previous account survives (patching stores one by one kept missing some).
  // Same-tab login/logout never fire this ("storage" only reaches the other tabs); same-tab login
  // is handled in `vao` below.
  const kiemLaiRef = useRef(false);
  kiemLaiRef.current = kiemLai;
  const kiemRef = useRef(() => {});
  useEffect(() => {
    if (typeof window === "undefined") return undefined;
    let lan = 0;
    const kiem = async () => {
      const id = ++lan;
      if (chuCuRef.current === null) { // nobody was shown on this page: nothing to protect
        if (getToken()) taiLaiTrang();
        return;
      }
      const t = getToken();
      if (!t) { setKiemLai("dang-xuat"); return; }
      setKiemLai("dang");
      let u;
      // A stalled request must not leave the page covered with no way out: give up after
      // KIEM_TOI_DA_MS and offer the retry (round 7).
      let hen;
      const quaGio = new Promise((_, tuChoi) => { hen = setTimeout(() => tuChoi(new Error("timeout")), KIEM_TOI_DA_MS); });
      try { u = await Promise.race([getCurrentUser(), quaGio]); } catch { if (id === lan) setKiemLai("loi"); return; } finally { clearTimeout(hen); }
      if (id !== lan) return;
      // The answer is about `t` only. If the token changed meanwhile (a 401 cleared it, or a
      // change this tab got no event for), check again for the token there is now.
      if (getToken() !== t) { kiem(); return; }
      if (!u) setKiemLai("dang-xuat");
      else if (u.id === chuCuRef.current) setKiemLai(false);
      else taiLaiTrang();
    };
    kiemRef.current = kiem;
    const doi = (e) => { if (e.key === TOKEN_KEY || e.key === null) kiem(); };
    window.addEventListener("storage", doi);
    return () => { lan += 1; window.removeEventListener("storage", doi); };
  }, []);
  const kiemTraLai = useCallback(() => kiemRef.current(), []);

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
      // The answer is about this token only. If it changed while /auth/me was pending (a login
      // here, or another tab), `vao` or the storage handler owns the session now: a late answer
      // for the old token must not put its user back or clear anything (Codex review of PR 281,
      // round 5).
      const t = getToken();
      try {
        const u = await getCurrentUser(); // null on 401 (clears token if still current)
        if (getToken() !== t) return;
        // `/auth/me` khớp `AUTH_PATH_RE` nên 401 ở ĐÂY **không** phát
        // `auth:unauthorized` — cố ý, vì lượt thăm dò phiên không được kéo theo một
        // vòng đăng xuất toàn cục. Hệ quả là nhánh dọn kia không bao giờ chạy cho
        // token hết hạn, nên phải dọn tại chỗ.
        if (!u) xoaDuLieuPhienNguoiDung();
        else nhanChuDuLieu(u.id);
        if (alive) setUser(u || null);
      } catch {
        if (getToken() !== t) return;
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
  // Covered while another tab's change is resolved: leave the session (token included) alone,
  // the cover already hides the page and the check decides (Codex review of PR 281, round 7).
  }, () => Boolean(kiemLaiRef.current)), []);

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
  // Sign-in on this tab. A different person than the last one on this page: full page load
  // (the token is stored first, so the reload restores the new session), because the in-memory
  // stores may still hold the previous person's data. The returned promise never settles then,
  // so the caller does not navigate inside the old page. Same person or first sign-in: as usual.
  const vao = useCallback((token, u) => {
    nhanChuDuLieu(u?.id); // drop a previous account's browser-stored data before anything reads it
    setToken(token);
    if (chuCuRef.current !== null && chuCuRef.current !== u?.id) {
      taiLaiTrang();
      return new Promise(() => {});
    }
    setUser(u);
    return u;
  }, []);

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
      return vao(token, u);
    } catch (err) {
      setError(friendlyError(err));
      throw err;
    }
  }, [vao]);

  const register = useCallback(async ({ email, password, display_name }) => {
    setError("");
    try {
      const { token, user: u } = await registerUser({ email, password, display_name });
      return vao(token, u);
    } catch (err) {
      setError(friendlyError(err));
      throw err;
    }
  }, [vao]);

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
    const t = getToken();
    try {
      const u = await getCurrentUser();
      if (getToken() !== t) return userRef.current; // answer for a token no longer in use
      if (u) nhanChuDuLieu(u.id);
      setUser(u || null);
      return u;
    } catch {
      if (getToken() !== t) return userRef.current;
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

  const value = { user, loading, kiemLai, kiemTraLai, error, setError, login, register, logout, refreshUser, updateUserFields };
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
