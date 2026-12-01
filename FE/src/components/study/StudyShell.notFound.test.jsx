// @vitest-environment jsdom
// V93-F5 (P2): a document, quiz or attempt that is not the user's (403) or does not exist (404)
// gets one safe "not found / no access" state: no retry, a way back, nothing about the item.
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import StudyShell from "./StudyShell";
import { laKhongTimThay } from "../../utils/khongTimThay";

// A document selected before client-side navigation to a foreign ID (Codex delta review of #233).
const studyState = vi.hoisted(() => ({ selectedDocument: null }));
vi.mock("../../study/useStudyContext", () => ({
  useStudyContext: () => ({ selectedDocument: studyState.selectedDocument, selectedTopic: null, selectedEntity: null, selectedQuestion: null, selectionSource: null }),
}));

let container, root;
afterEach(() => { if (root) act(() => root.unmount()); container?.remove(); container = root = null; });

async function render(props) {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => {
    root.render(<MemoryRouter initialEntries={["/app/study/map/x"]}><StudyShell title="Bản đồ kiến thức" backTo="/app/study" backLabel="Về Thư viện" {...props}><p>CHILD-CONTENT</p></StudyShell></MemoryRouter>);
  });
}

describe("StudyShell notFound", () => {
  it("shows the not-found / no-access state with a way back and no retry", async () => {
    await render({ notFound: true, error: "Tài nguyên không tồn tại hoặc bạn không có quyền truy cập.", onRetry: () => {} });
    const main = container.querySelector("main");
    expect(main.querySelector("h2").textContent).toBe("Không mở được nội dung này");
    expect(main.textContent).toContain("không tồn tại, đã bị xoá, hoặc thuộc tài khoản khác");
    expect([...main.querySelectorAll("button")].some((b) => b.textContent.includes("Thử lại"))).toBe(false);
    expect(main.querySelector("a[href='/app/study']").textContent).toBe("Về Thư viện");
    expect(main.textContent).not.toContain("CHILD-CONTENT");
  });

  it("shows nothing of a previous item: no title, actions or breadcrumb label (#233 review, Codex P2)", async () => {
    await render({ notFound: true, error: "x", title: "Tài liệu bí mật của người khác", breadcrumbDocumentLabel: "Tài liệu bí mật của người khác", actions: <button type="button">Dựng lại</button> });
    expect(container.textContent).not.toContain("Tài liệu bí mật của người khác");
    expect([...container.querySelectorAll("button")].some((x) => x.textContent === "Dựng lại")).toBe(false);
  });

  it("shows no breadcrumb from the study context on the not-found state", async () => {
    studyState.selectedDocument = "tai-lieu-truoc";
    await render({ notFound: true, error: "x" });
    expect(container.querySelector('nav[aria-label="Đường dẫn học tập"]')).toBeNull();
    expect(container.textContent).not.toContain("tai-lieu-truoc");
    studyState.selectedDocument = null;
  });

  it("keeps the ordinary error with retry for other failures", async () => {
    await render({ error: "Không kết nối được máy chủ.", onRetry: () => {} });
    expect([...container.querySelectorAll("button")].some((b) => b.textContent.includes("Thử lại"))).toBe(true);
  });
});

describe("laKhongTimThay", () => {
  it("is true only for 403 and 404", () => {
    expect([403, 404, 401, 500, 0, undefined].map((status) => laKhongTimThay({ status }))).toEqual([true, true, false, false, false, false]);
    expect(laKhongTimThay(null)).toBe(false);
  });
});
