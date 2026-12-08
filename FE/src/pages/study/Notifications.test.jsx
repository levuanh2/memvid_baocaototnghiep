// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const mockApi = vi.hoisted(() => ({
  getNotifications: vi.fn(),
  markAllNotificationsRead: vi.fn(),
  markNotificationRead: vi.fn(),
}));
vi.mock("../../utils/v7Api", () => mockApi);
vi.mock("../../components/study/StudyShell", () => ({
  default: ({ title, actions, children }) => (
    <div>
      <h1>{title}</h1>
      <div>{actions}</div>
      <div>{children}</div>
    </div>
  ),
  EmptyState: ({ title, action }) => <div><p>{title}</p>{action}</div>,
}));

import Notifications from "./Notifications";

let container;
let root;
afterEach(() => {
  if (root) act(() => root.unmount());
  container?.remove();
  container = null;
  root = null;
  vi.clearAllMocks();
});

const ITEMS = [
  { id: "n1", kind: "review_due", category: "study", title: "Đến hạn ôn", body: "Chương 1", link: "/app/study/review", created_at: "2026-12-08T08:00:00Z", read_at: null },
  { id: "n2", kind: "ingest_completed", category: "system", title: "Đã xử lý xong tài liệu", body: "OS.pdf", link: "/app/study", created_at: "2026-12-08T07:00:00Z", read_at: "2026-12-08T07:10:00Z" },
];

async function renderNotifications(items = ITEMS) {
  mockApi.getNotifications.mockResolvedValue(items);
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => { root.render(<MemoryRouter><Notifications /></MemoryRouter>); });
  await act(async () => { await Promise.resolve(); await Promise.resolve(); });
  return container;
}

describe("F2 Notifications filters & preferences link", () => {
  it("shows Tùy chọn thông báo link to /app/profile?tab=thong-bao and filters by category & unread", async () => {
    const c = await renderNotifications();
    const prefLink = [...c.querySelectorAll("a")].find((a) => a.textContent.includes("Tùy chọn thông báo"));
    expect(prefLink?.getAttribute("href")).toBe("/app/profile?tab=thong-bao");

    expect(c.textContent).toContain("Đến hạn ôn");
    expect(c.textContent).toContain("Đã xử lý xong tài liệu");

    const btn = (label) => [...c.querySelectorAll("button")].find((b) => b.textContent.trim() === label);
    await act(async () => { btn("Học tập").click(); });
    expect(c.textContent).toContain("Đến hạn ôn");
    expect(c.textContent).not.toContain("Đã xử lý xong tài liệu");

    await act(async () => { btn("Hệ thống").click(); });
    expect(c.textContent).not.toContain("Đến hạn ôn");
    expect(c.textContent).toContain("Đã xử lý xong tài liệu");

    await act(async () => { btn("Tất cả").click(); });
    expect(c.textContent).toContain("Đến hạn ôn");
    expect(c.textContent).toContain("Đã xử lý xong tài liệu");

    mockApi.getNotifications.mockResolvedValueOnce([ITEMS[0]]);
    await act(async () => { btn("Chưa đọc").click(); });
    await act(async () => { await Promise.resolve(); });
    expect(mockApi.getNotifications).toHaveBeenLastCalledWith({ unreadOnly: true });
    expect(c.textContent).toContain("Đến hạn ôn");
  });
});
