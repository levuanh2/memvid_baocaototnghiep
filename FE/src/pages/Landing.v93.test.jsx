// @vitest-environment jsdom
// V7 Redesign Landing Tests: preserves grounded copy invariants, real signed-out/signed-in routes,
// interactive hero preview, evidence cite toggle, tabbed study modes, and independent FAQ.
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import Landing from "./Landing";

const auth = vi.hoisted(() => ({ user: null }));
vi.mock("../auth/useAuth", () => ({ useAuth: () => ({ user: auth.user, loading: false, logout: vi.fn() }) }));
vi.mock("../hooks/useTheme", () => ({ useTheme: () => ({ isDark: false, toggleTheme: vi.fn() }) }));

let container, root;
afterEach(() => {
  if (root) act(() => root.unmount());
  container?.remove();
  container = root = null;
  auth.user = null;
});

async function render() {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => { root.render(<MemoryRouter><Landing /></MemoryRouter>); });
  return container;
}

describe("Landing V7", () => {
  it("opens on the dark-ink hero with the headline", async () => {
    const c = await render();
    const hero = c.querySelector("section.lp-hero");
    expect(hero.className).toContain("lp-ink");
    expect(hero.querySelector("h1").textContent.replace(/\s+/g, " ").trim()).toBe("Đọc có nguồn. Hiểu đến gốc.");
  });

  it("has exactly one primary action in the hero when signed out, linking to /register", async () => {
    const c = await render();
    const ctas = [...c.querySelectorAll("section.lp-hero .btn-seal.lp-cta")];
    expect(ctas.map((a) => [a.textContent.trim(), a.getAttribute("href")])).toEqual([["Bắt đầu học", "/register"]]);
  });

  it("sends a signed-in learner straight to the dashboard workspace", async () => {
    auth.user = { id: "u1" };
    const c = await render();
    const cta = c.querySelector("section.lp-hero .btn-seal.lp-cta");
    expect([cta.textContent.trim(), cta.getAttribute("href")]).toEqual(["Vào không gian học", "/app/study/dashboard"]);
  });

  it("labels every visible product illustration as an example", async () => {
    const c = await render();
    const figures = [...c.querySelectorAll("main figure")];
    expect(figures.length).toBeGreaterThanOrEqual(3);
    for (const f of figures) expect(f.querySelector("figcaption").textContent).toContain("Ví dụ minh họa");
  });

  it("switches hero preview modes cleanly", async () => {
    const c = await render();
    const btns = [...c.querySelectorAll(".lp-mode-btn")];
    expect(btns.map((b) => b.getAttribute("aria-pressed"))).toEqual(["true", "false", "false"]);
    await act(async () => { btns[1].click(); });
    expect(btns[1].getAttribute("aria-pressed")).toBe("true");
    expect(c.querySelector(".lp-mini-chat")).not.toBeNull();
    await act(async () => { btns[2].click(); });
    expect(c.querySelector(".lp-mini-quiz")).not.toBeNull();
  });

  it("toggles evidence passage emphasis when clicking the citation button", async () => {
    const c = await render();
    const citeBtn = c.querySelector(".lp-cite-btn");
    expect(citeBtn.getAttribute("aria-expanded")).toBe("false");
    await act(async () => { citeBtn.click(); });
    expect(citeBtn.getAttribute("aria-expanded")).toBe("true");
    expect(c.querySelector(".lp-specimen__passage--active")).not.toBeNull();
  });

  it("switches study workbench tabs and interactive quiz choices", async () => {
    const c = await render();
    const tabs = [...c.querySelectorAll(".lp-tab[role='tab']")];
    expect(tabs).toHaveLength(3);
    await act(async () => { tabs[1].click(); });
    expect(tabs[1].getAttribute("aria-selected")).toBe("true");
    expect(c.querySelector(".lp-summary-sample")).not.toBeNull();
    await act(async () => { tabs[0].click(); });
    const opts = [...c.querySelectorAll(".lp-quiz__opt")];
    await act(async () => { opts[0].click(); });
    expect(opts[0].getAttribute("aria-pressed")).toBe("true");
  });

  it("walks the real 4-step journey in order", async () => {
    const c = await render();
    const steps = [...c.querySelectorAll("#quytrinh ol.lp-steps > li h3")].map((h) => h.textContent);
    expect(steps).toEqual(["Mang tài liệu vào", "Hỏi để hiểu sâu", "Kết nối điều đã học", "Nhớ bằng thực hành"]);
  });

  it("covers chat with sources, summary, map and quiz", async () => {
    const c = await render();
    const text = c.querySelector("main").textContent;
    for (const s of ["trích dẫn", "Tóm tắt", "Sơ đồ tư duy", "Quiz"]) expect(text).toContain(s);
  });

  it("has an FAQ of independent details/summary items, all closed", async () => {
    const c = await render();
    const items = [...c.querySelectorAll("#hoidap details")];
    expect(items.length).toBeGreaterThanOrEqual(4);
    for (const d of items) {
      expect(d.querySelector("summary")).not.toBeNull();
      expect(d.hasAttribute("name")).toBe(false);
      expect(d.open).toBe(false);
    }
  });

  it("claims no user counts, ratings, results, forgot-password link, or notes feature the app lacks", async () => {
    const c = await render();
    const text = c.querySelector("main").textContent;
    expect(text).not.toMatch(/\d[\d.,]*\s*\+?\s*(người dùng|học viên|sinh viên|lượt|đánh giá)/i);
    expect(text).not.toMatch(/\d+\s*%/);
    expect(text).not.toMatch(/ghi chú/i);
    expect(c.textContent).not.toMatch(/quên mật khẩu/i);
  });

  it.each([
    [/(mỗi|mọi|từng) ý[^.]*trích dẫn/i],
    [/(mỗi|mọi|từng) ý[^.]*(dẫn về|có nguồn)/i],
    [/chỉ dựa (trên|vào)/i],
    [/(^|[.!?]\s+)câu trả lời (đánh số|có|kèm) trích dẫn/i],
  ])("makes no absolute grounding promise: %s", async (re) => {
    const c = await render();
    const text = [...c.querySelectorAll("main p, main li, main dd, main figcaption")].map((e) => e.textContent).join(" ");
    expect(text).not.toMatch(re);
  });
});
