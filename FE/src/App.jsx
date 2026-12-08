import { lazy, Suspense } from "react";
import { Routes, Route, Navigate } from "react-router-dom";
import { useTheme } from "./hooks/useTheme";
import { useMotionPreference } from "./hooks/useMotionPreference";
import { useAuth } from "./auth/useAuth";
import ProtectedRoute from "./auth/ProtectedRoute";
import Spinner from "./components/ui/Spinner";
// Landing tải NGAY: nó là trang KHÔNG cần đăng nhập gặp nhiều nhất (mọi khách
// vào "/" đều thấy nó trước tiên) — bọc lazy chỉ thêm một vòng chờ cho đúng
// trang muốn hiện NGAY LẬP TỨC. Mọi trang còn lại đều nằm sau một cú bấm (đăng
// nhập, hoặc đã ở trong /app) nên tải khi cần không mất gì, và tách chúng khỏi
// bundle chính là phần lớn 565KB của `index-*.js` (Phase 6, Step 1 — xem báo
// cáo cuối phase để có số đo trước/sau thật).
import Landing from "./pages/Landing";
import NotFoundPage from "./pages/NotFoundPage";
import StorageNotice from "./components/ui/StorageNotice";
// Command Palette (Phase 7) — Ctrl+K từ bất kỳ trang nào trong /app/*. Mount
// MỘT lần, cạnh <Routes> chứ không bên trong: đổi route không được unmount
// (mất trạng thái mở giữa chừng) nó. Lazy: nó trả null cho khách CHƯA đăng
// nhập, nên Landing/Login/Register không có lý do gì phải trả phí bundle cho
// một tính năng họ không dùng được — +29kB đo được ở bundle chính khi từng
// import thẳng, đúng loại chi phí Phase 6's route-splitting đã tồn tại để tránh.
const CommandPalette = lazy(() => import("./components/palette/CommandPalette"));
const Login = lazy(() => import("./pages/Login"));
const Register = lazy(() => import("./pages/Register"));
const ResetPassword = lazy(() => import("./pages/ResetPassword"));
const ForgotPassword = lazy(() => import("./pages/ForgotPassword"));
// V9.3 P2c: labelled preview, public, never part of sign-in (owner D3).
const Onboarding = lazy(() => import("./pages/Onboarding"));
const Workspace = lazy(() => import("./pages/Workspace"));
const DocumentList = lazy(() => import("./pages/study/DocumentList"));
const Dashboard = lazy(() => import("./pages/study/Dashboard"));
const StudyMapView = lazy(() => import("./pages/study/StudyMapView"));
const QuizSetup = lazy(() => import("./pages/study/QuizSetup"));
const QuizTaking = lazy(() => import("./pages/study/QuizTaking"));
const QuizResult = lazy(() => import("./pages/study/QuizResult"));
const ReviewGuide = lazy(() => import("./pages/study/ReviewGuide"));
const Practice = lazy(() => import("./pages/study/Practice"));
const LearningProgress = lazy(() => import("./pages/study/LearningProgress"));
const ProfilePage = lazy(() => import("./pages/ProfilePage"));
// V7 (owner, 2026-12-07): review schedule and notifications.
const ReviewSchedule = lazy(() => import("./pages/study/ReviewSchedule"));
const Notifications = lazy(() => import("./pages/study/Notifications"));
const Guide = lazy(() => import("./pages/study/Guide"));

/** Cùng một khung tải cho mọi lần đổi route lazy — một dòng, không layout
 * shift lớn vì các trang này đều tự vẽ khung xương/tiêu đề riêng ngay khi mount;
 * đây chỉ che khoảng chờ TẢI CHUNK (thường dưới một khung hình trên mạng nội bộ). */
function DangTaiTrang() {
  return (
    <div className="h-screen flex items-center justify-center" style={{ background: "var(--bg-base)" }}>
      <Spinner size={20} />
    </div>
  );
}

export default function App() {
  // Apply the persisted light/dark preference app-wide (every route inherits it).
  // MainLayout and Landing also call useTheme() for their own toggles; the shared
  // truth is the `.dark` class on <html>, so the instances stay in sync.
  useTheme();
  // V93-F4: mark <html data-motion> on every route from the saved motion choice (or the OS).
  useMotionPreference();
  const { user } = useAuth();

  return (
    <>
    {/* Chỉ mount (và vì vậy chỉ TẢI chunk của) khi đã đăng nhập — khách ở
        Landing/Login/Register không trả phí mạng cho một tính năng họ không
        dùng được. `fallback=null`: palette không có gì để hiện trong lúc tải
        chunk, và nó không phải nội dung trang. */}
    {user && <Suspense fallback={null}><CommandPalette /></Suspense>}
    <StorageNotice />
    <Suspense fallback={<DangTaiTrang />}>
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/login" element={<Login />} />
        <Route path="/register" element={<Register />} />
        <Route path="/reset-password" element={<ResetPassword />} />
        <Route path="/forgot-password" element={<ForgotPassword />} />
        <Route path="/onboarding" element={<Onboarding />} />
        <Route
          path="/app"
          element={
            <ProtectedRoute>
              <Workspace />
            </ProtectedRoute>
          }
        />
        <Route path="/app/chat" element={<Navigate to="/app" replace />} />
        {/* StudyMap — dữ liệu học tập là dữ liệu cá nhân, mọi trang đều sau ProtectedRoute. */}
        <Route path="/app/study" element={<ProtectedRoute><DocumentList /></ProtectedRoute>} />
        <Route path="/app/study/dashboard" element={<ProtectedRoute><Dashboard /></ProtectedRoute>} />
        <Route path="/app/study/map/:documentId" element={<ProtectedRoute><StudyMapView /></ProtectedRoute>} />
        <Route path="/app/study/quiz/new" element={<ProtectedRoute><QuizSetup /></ProtectedRoute>} />
        <Route path="/app/study/quiz/:quizId" element={<ProtectedRoute><QuizTaking /></ProtectedRoute>} />
        <Route path="/app/study/result/:attemptId" element={<ProtectedRoute><QuizResult /></ProtectedRoute>} />
        <Route path="/app/study/review" element={<ProtectedRoute><ReviewSchedule /></ProtectedRoute>} />
        <Route path="/app/notifications" element={<ProtectedRoute><Notifications /></ProtectedRoute>} />
        <Route path="/app/guide" element={<ProtectedRoute><Guide /></ProtectedRoute>} />
        <Route path="/app/study/review/:attemptId" element={<ProtectedRoute><ReviewGuide /></ProtectedRoute>} />
        <Route path="/app/study/practice/:quizId" element={<ProtectedRoute><Practice /></ProtectedRoute>} />
        <Route path="/app/study/progress" element={<ProtectedRoute><LearningProgress /></ProtectedRoute>} />
        <Route path="/app/profile" element={<ProtectedRoute><ProfilePage /></ProtectedRoute>} />
        {/* V93-F5 (P2): a real 404 page, not a silent redirect to the landing page. */}
        <Route path="*" element={<NotFoundPage signedIn={Boolean(user)} />} />
      </Routes>
    </Suspense>
    </>
  );
}
