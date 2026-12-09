// @vitest-environment jsdom
// V9.3 P1b (docs/StudyMap-V9.3/01, 03, 14): the study shell carries a skip link to a
// focusable main, a bottom nav at <=700px with real routes only and aria-current, an
// error banner announced as an alert, and focus that lands on main after a route
// change when nothing else claimed it.
import fs from "node:fs";
import path from "node:path";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter, useNavigate } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import StudyShell from "./StudyShell";
import AppNav, { APP_NAV_ITEMS } from "./AppNav";

vi.mock("../../study/useStudyContext", () => ({
  useStudyContext: () => ({ selectedDocument: null, selectedTopic: null, selectedEntity: null,
    selectedQuestion: null, selectionSource: null }),
}));

let container, root, go;
afterEach(() => {
  if (root) act(() => root.unmount());
  container?.remove();
  container = root = go = null;
});

function Grab() { go = useNavigate(); return null; }

async function render(ui, path = "/app/study") {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => {
    root.render(<MemoryRouter initialEntries={[path]}><Grab />{ui}</MemoryRouter>);
  });
}

describe("AppNav", () => {
  // Owner (V9.3 P3b approval): five items, "Tổng quan" first; "Luyện tập" stays and no
  // "Ôn tập" is invented until a real review-queue route exists.
  it("lists only routes the app really has, Tổng quan first", () => {
    expect(APP_NAV_ITEMS.map((i) => [i.label, i.to])).toEqual([
      ["Tổng quan", "/app/study/dashboard"],
      ["Thư viện", "/app/study"],
      ["Học tập", "/app"],
      ["Luyện tập", "/app/study/quiz/new"],
      ["Tiến độ", "/app/study/progress"],
    ]);
  });

  it.each([
    ["/app/study/dashboard", "Tổng quan"],
    ["/app/study", "Thư viện"],
    ["/app/study/map/abc", "Thư viện"],
    ["/app", "Học tập"],
    ["/app/study/quiz/new", "Luyện tập"],
    ["/app/study/quiz/q1", "Luyện tập"],
    ["/app/study/result/a1", "Luyện tập"],
    ["/app/study/review/a1", "Luyện tập"],
    ["/app/study/practice/q1", "Luyện tập"],
    ["/app/study/progress", "Tiến độ"],
  ])("marks exactly one current link on %s", async (path, label) => {
    await render(<AppNav />, path);
    const nav = container.querySelector("nav.app-bottom-nav");
    expect(nav.getAttribute("aria-label")).toBe("Điều hướng chính");
    const current = [...nav.querySelectorAll("a[aria-current='page']")];
    expect(current.map((a) => a.textContent.trim())).toEqual([label]);
  });

  // Codex P2: React Router serves /app/, /app/study/ and /app/study/progress/ too.
  it.each([
    ["/app/", "Học tập"], ["/app/study/", "Thư viện"], ["/app/study/progress/", "Tiến độ"],
    ["/app/study/quiz/new/", "Luyện tập"], ["/app/study/dashboard/", "Tổng quan"],
  ])("tolerates the trailing slash on %s", async (path, label) => {
    await render(<AppNav />, path);
    const current = [...container.querySelectorAll("a[aria-current='page']")];
    expect(current.map((a) => a.textContent.trim())).toEqual([label]);
  });

  it("lays the bar out as five equal columns", () => {
    const css = fs.readFileSync(path.resolve("src/index.css"), "utf8");
    const rule = css.match(/\.app-bottom-nav \{[^}]*position: fixed[^}]*\}/)[0];
    expect(rule).toContain("repeat(5, minmax(0, 1fr))");
  });

  it("marks nothing current on the profile page", async () => {
    await render(<AppNav />, "/app/profile");
    expect(container.querySelectorAll("a[aria-current]").length).toBe(0);
  });
});

describe("StudyShell V9.3 shell", () => {
  it("has a skip link to a focusable main and the bottom nav", async () => {
    await render(<StudyShell title="T">x</StudyShell>);
    const skip = container.querySelector("a.skip-link");
    expect(skip.getAttribute("href")).toBe("#main-content");
    expect(skip.textContent).toBe("Bỏ qua đến nội dung chính");
    const main = container.querySelector("main#main-content");
    expect(main.getAttribute("tabindex")).toBe("-1");
    expect(container.querySelector("nav.app-bottom-nav")).not.toBeNull();
    expect(container.firstElementChild.className).toContain("study-shell");
  });

  it("announces the error banner and keeps the retry", async () => {
    const onRetry = vi.fn();
    await render(<StudyShell title="T" error="Chưa tải được tài liệu" onRetry={onRetry} />);
    const alert = container.querySelector("[role='alert']");
    expect(alert.textContent).toContain("Chưa tải được tài liệu");
    [...container.querySelectorAll("button")].find((b) => b.textContent === "Thử lại").click();
    expect(onRetry).toHaveBeenCalled();
  });

  it("marks main busy while loading", async () => {
    await render(<StudyShell title="T" loading />);
    const main = container.querySelector("main");
    expect(main.getAttribute("aria-busy")).toBe("true");
    expect(main.querySelector('[role="status"]')?.textContent).toContain("Đang tải");
  });

  it("wraps a page skeleton in an accessible status region with hidden Đang tải text", async () => {
    await render(
      <StudyShell title="T" loading skeleton={<div data-testid="page-sk" aria-hidden="true" className="bg-surface-elevated" />}>
        <p>Nội dung thật</p>
      </StudyShell>,
    );
    const main = container.querySelector("main");
    expect(main.getAttribute("aria-busy")).toBe("true");
    const status = main.querySelector('[role="status"]');
    expect(status).not.toBeNull();
    expect(status.querySelector(".sr-only")?.textContent).toContain("Đang tải");
    expect(status.querySelector('[data-testid="page-sk"]')).not.toBeNull();
    expect(status.querySelector("svg")).toBeNull();

    await act(async () => {
      root.render(
        <MemoryRouter initialEntries={["/app/study"]}>
          <StudyShell title="T" loading={false} skeleton={<div data-testid="page-sk" aria-hidden="true" />}>
            <p>Nội dung thật</p>
          </StudyShell>
        </MemoryRouter>,
      );
    });
    expect(container.querySelector("main").hasAttribute("aria-busy")).toBe(false);
    expect(container.querySelector("main")?.textContent).toContain("Nội dung thật");
    expect(container.querySelector('[data-testid="page-sk"]')).toBeNull();
  });

  it("disables animate-pulse under prefers-reduced-motion: reduce", () => {
    const css = fs.readFileSync(path.resolve("src/index.css"), "utf8");
    expect(css).toMatch(/@media\s*\(prefers-reduced-motion:\s*reduce\)\s*\{[^}]*\.animate-pulse[^}]*animation:\s*none\s*!important/s);
  });

  it("moves focus to main after a route change when focus fell to body", async () => {
    await render(<StudyShell title="T">x</StudyShell>);
    document.body.focus();
    await act(async () => { go("/app/study/progress"); });
    expect(document.activeElement).toBe(container.querySelector("main"));
  });

  it("does not steal focus a page already placed", async () => {
    function Page() {
      return <StudyShell title="T"><button type="button" autoFocus>Câu 1</button></StudyShell>;
    }
    await render(<Page />);
    const q = container.querySelector("button");
    q.focus();
    await act(async () => { go("/app/study/quiz/q2"); });
    expect(document.activeElement).toBe(q);
  });
});
