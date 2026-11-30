import { useEffect, useState } from "react";
import { useLocation, useNavigationType, useSearchParams } from "react-router-dom";
import MainLayout from "../components/Layout/MainLayout";
import { resolveInitialTab, resolveInitialRightView } from "../utils/workspaceInit";
import { setWorkspaceSources } from "../utils/workspaceSourcesBus";

// Workspace — the authenticated app screen (mounted at /app).
// Holds `selectedSources` (lifted out of the old App.jsx) so the chosen files
// persist across the workspace session. Everything below MainLayout — chat,
// upload, summary, mindmap, conversation context, RQ — is unchanged.
//
// `?source=<stem>` chọn sẵn một nguồn khi vào (Thư viện học tập dùng nó cho nút
// "Hỏi AI" và cho Tiếp tục học). CHỈ là giá trị KHỞI TẠO: sau đó cột trái làm chủ
// lựa chọn y như cũ, nên không có đường nào URL ghi đè thao tác của người dùng.
// Không có tham số → [] , đúng hành vi cũ.
export default function Workspace() {
  const [searchParams] = useSearchParams();
  const location = useLocation();
  const navigationType = useNavigationType();
  const sourceParam = (searchParams.get("source") || "").trim();
  const [selectedSources, setSelectedSources] = useState(() => {
    const stem = (searchParams.get("source") || "").trim();
    return stem ? [stem] : [];
  });
  // `?prompt=` (Phase 4A.3) — một Câu hỏi gợi ý (KnowledgePanel/cauHoiGoiY.js) bấm
  // vào đã đi qua `duongDi(doc, "chat", {prompt})` tới đây. CHỈ đọc lúc khởi tạo
  // (như `source` ở trên) — sau đó ô chat làm chủ nội dung của nó y như cũ.
  const [initialAskAbout] = useState(() => {
    const text = (searchParams.get("prompt") || "").trim();
    return text ? { text, nonce: Date.now() } : null;
  });
  // Feature Pack B (Cross Navigation) — same "?param= chỉ là giá trị KHỞI TẠO"
  // convention as `source`/`prompt` above, two more fields: `tab` lands on a
  // specific Workspace pane (StudyMap's "quay lại sơ đồ" link uses this),
  // `right` lands the right column on a specific view (Timeline, so "quay lại
  // dòng thời gian" actually shows it, not just preserves the data). Both
  // read once at mount only — same reasoning as the two above, so no URL
  // ever fights a later click.
  const [initialWorkspaceMode] = useState(() => resolveInitialTab(searchParams.get("tab")));
  const [initialRightView] = useState(() => resolveInitialRightView(searchParams.get("right")));
  // Feature epic M1 (mục 9) — mirror the current selection for CommandPalette's
  // "workspace" search scope (see utils/workspaceSourcesBus.js for why a plain
  // module mirror, not a StudyContext lift). Cleared on unmount so a stale
  // selection never leaks into a later session (e.g. after logout/back to `/`).
  // V4.1 W3-1: a palette/Library action that stays on /app keeps this mounted,
  // so a NEW `?source=` must still select its document. Runs only when the
  // param value changes (user clicks never touch the URL, so no fight).
  // ponytail: same stem twice in a row is a no-op; add a nonce if that matters.
  useEffect(() => {
    if (sourceParam) setSelectedSources([sourceParam]);
  }, [sourceParam]);
  useEffect(() => {
    setWorkspaceSources(selectedSources);
    return () => setWorkspaceSources([]);
  }, [selectedSources]);
  return (
    <MainLayout
      selectedSources={selectedSources}
      setSelectedSources={setSelectedSources}
      initialAskAbout={initialAskAbout}
      initialWorkspaceMode={initialWorkspaceMode}
      requestedWorkspaceMode={resolveInitialTab(searchParams.get("tab"))}
      requestedLocationKey={location.key}
      requestedNavigationType={navigationType}
      initialRightView={initialRightView}
      tutorRequest={location.state?.openTutor}
    />
  );
}
