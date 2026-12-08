// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

vi.mock("../../components/study/StudyShell", () => ({
  default: ({ title, children }) => <div><h1>{title}</h1>{children}</div>,
}));

import Guide from "./Guide";
import AppSidebarView from "../../components/study/AppSidebar";

let container;
let root;
afterEach(() => {
  if (root) act(() => root.unmount());
  container?.remove();
  container = null;
  root = null;
});

async function renderNode(node) {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => { root.render(<MemoryRouter>{node}</MemoryRouter>); });
  return container;
}

describe("F4 Sidebar card and /app/guide", () => {
  it("renders Làm quen với StudyMap card linking to /app/guide above account card", async () => {
    const c = await renderNode(
      <AppSidebarView
        pathname="/app/study/dashboard"
        user={{ id: "u1", display_name: "Nguyễn An", email: "an@vidu.com", provider: "local" }}
      />,
    );
    const tip = c.querySelector(".app-sidebar__tip");
    const account = c.querySelector(".app-sidebar__account");
    expect(tip?.textContent).toContain("Làm quen với StudyMap");
    expect(tip?.querySelector('a[href="/app/guide"]')?.textContent).toBe("Xem hướng dẫn");
    expect(account?.getAttribute("href")).toBe("/app/profile");
    expect(account?.textContent).toContain("Nguyễn An");
  });

  it("renders static 5-step Guide page with links to real routes", async () => {
    const c = await renderNode(<Guide />);
    const hrefs = [...c.querySelectorAll("ol a")].map((a) => a.getAttribute("href"));
    expect(hrefs).toEqual(["/app/study", "/app", "/app/study", "/app/study/quiz/new", "/app/study/review"]);
  });
});
