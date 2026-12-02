// @vitest-environment jsdom
// V6 account page: usage, appearance and security sections under the personal details.
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import ProfileSections from "./ProfileSections";
import { usageByActivity } from "../../hooks/useAiUsage";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let usageResponse;
vi.mock("../../utils/api", () => ({
  apiFetch: vi.fn((path) => (path === "/usage/me" ? usageResponse() : Promise.resolve({ ok: true, json: async () => ({}) }))),
}));
vi.mock("./ChangePasswordDialog", () => ({
  default: ({ open, onDoiXong }) => (open ? <div role="dialog" aria-label="Đổi mật khẩu"><button type="button" onClick={onDoiXong}>xong</button></div> : null),
}));

const USAGE = {
  plan: "free", used: 1500, reserved: 0, limit: 10000, remaining: 8500, percentage: 15,
  reset_at: "2026-12-01T00:00:00Z", breakdown: { chat: 400, answer: 600, summary: 300, quiz: 200 },
};
const ok = (body) => () => Promise.resolve({ ok: true, json: async () => body });

let host, root;
beforeEach(() => {
  localStorage.setItem("memvid-theme", "light");
  usageResponse = ok(USAGE);
});
afterEach(() => {
  act(() => root?.unmount());
  host?.remove(); host = null; root = null;
  localStorage.clear();
  document.documentElement.classList.remove("dark");
});

async function render(props = {}) {
  host = document.createElement("div"); document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<ProfileSections laNks={false} email="ban@vidu.com" onLogout={() => {}} {...props} />); });
  await act(async () => { await Promise.resolve(); await Promise.resolve(); await Promise.resolve(); });
}
const button = (text) => [...host.querySelectorAll("button")].find((b) => b.textContent.includes(text));

describe("usageByActivity", () => {
  it("names activities for learners, adds keys that share a name, and sorts largest first", () => {
    expect(usageByActivity(USAGE.breakdown)).toEqual([["Hỏi đáp", 1000], ["Tóm tắt", 300], ["Tạo quiz", 200]]);
  });
  it("keeps an unknown key visible instead of dropping its tokens", () => {
    expect(usageByActivity({ new_thing: 5 })).toEqual([["new_thing", 5]]);
  });
});

describe("ProfileSections", () => {
  it("shows this month's usage with learner-facing activity names, never the internal keys", async () => {
    await render();
    const text = host.textContent;
    expect(text).toContain("15%");
    expect(text).toContain("Hỏi đáp");
    expect(text).not.toContain("answer");
    expect(text).not.toContain("chat");
    const bar = host.querySelector('[role="progressbar"]');
    expect(bar.getAttribute("aria-valuenow")).toBe("15");
  });

  it("near the limit, the state is said in words and no text is coloured with the warning orange", async () => {
    usageResponse = ok({ ...USAGE, used: 8500, remaining: 1500, percentage: 85 });
    await render();
    expect(host.textContent).toContain("Sắp hết hạn mức tháng này.");
    const coloured = [...host.querySelectorAll("p, span, dd, dt")].filter((el) => /--warn|--err/.test(el.getAttribute("style") || ""));
    expect(coloured).toEqual([]);
  });

  it("the usage figures and a failed load are announced", async () => {
    await render();
    expect(host.querySelector('[role="status"]').textContent).toContain("15%");
    act(() => root.unmount());
    host.remove();
    usageResponse = () => Promise.resolve({ ok: false, status: 500, json: async () => ({}) });
    await render();
    expect(host.querySelector('[role="alert"]').textContent).toContain("Chưa tải được mức sử dụng.");
  });

  it("a failed usage load says so and can be reloaded", async () => {
    usageResponse = () => Promise.resolve({ ok: false, status: 500, json: async () => ({}) });
    await render();
    expect(host.textContent).toContain("Chưa tải được mức sử dụng.");
    usageResponse = ok(USAGE);
    await act(async () => { button("Tải lại").click(); });
    await act(async () => { await Promise.resolve(); await Promise.resolve(); await Promise.resolve(); });
    expect(host.textContent).toContain("15%");
  });

  // V9.3 F4 (owner brief, scope P1/P13) supersedes the V6 "one theme control, in the header"
  // decision: the account page now has an Appearance section. Sign-out stays in the menu only.
  it("adds no second sign-out (the account menu has it)", async () => {
    await render({ laNks: true });
    expect(button("Đăng xuất")).toBeUndefined();
  });

  describe("Appearance (V93-F4)", () => {
    const radio = (name) => [...host.querySelectorAll('[role="radio"]')].find((r) => r.textContent.includes(name));
    const click = async (el) => { await act(async () => { el.click(); }); };

    it("offers light and dark as previews with a pressed state, and switches the app theme", async () => {
      await render();
      expect(host.querySelector('section[aria-labelledby] h2#profile-appearance')?.textContent).toBe("Giao diện");
      expect(radio("Nền sáng").getAttribute("aria-checked")).toBe("true");
      expect(radio("Nền tối").getAttribute("aria-checked")).toBe("false");
      await click(radio("Nền tối"));
      expect(radio("Nền tối").getAttribute("aria-checked")).toBe("true");
      expect(document.documentElement.classList.contains("dark")).toBe(true);
      expect(localStorage.getItem("memvid-theme")).toBe("dark");
    });

    it("has a motion choice that follows the system by default, is saved in this browser, and marks the page", async () => {
      window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
      await render();
      expect(radio("Theo hệ thống").getAttribute("aria-checked")).toBe("true");
      await click(radio("Giảm chuyển động"));
      expect(radio("Giảm chuyển động").getAttribute("aria-checked")).toBe("true");
      expect(localStorage.getItem("studymap.motion.v1")).toBe("reduce");
      expect(document.documentElement.dataset.motion).toBe("reduce");
    });

    it("says these choices stay in this browser and are not synced to the account", async () => {
      await render();
      expect(host.textContent).toContain("Chỉ lưu trên trình duyệt này");
      expect(host.textContent).not.toMatch(/đồng bộ (với|theo) tài khoản/i);
    });
  });

  it("a local account has no password section at all", async () => {
    await render({ laNks: false });
    expect(button("Đổi mật khẩu")).toBeUndefined();
    expect(host.textContent).not.toContain("Mật khẩu");
  });

  it("an NKS account can change its password here; finishing signs out with the password-change reason", async () => {
    const onLogout = vi.fn();
    await render({ laNks: true, onLogout });
    await act(async () => { button("Đổi mật khẩu").click(); });
    expect(host.querySelector('[role="dialog"]')).toBeTruthy();
    await act(async () => { button("xong").click(); });
    expect(onLogout).toHaveBeenCalledWith({ lyDo: "doi-mat-khau" });
  });
});
