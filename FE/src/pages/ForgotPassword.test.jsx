// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import ForgotPassword from "./ForgotPassword";
import Login from "./Login";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

vi.mock("../auth/useAuth", () => ({
  useAuth: () => ({ user: null, loading: false, login: vi.fn(), error: "", setError: vi.fn() }),
}));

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

describe("F3 ForgotPassword & Login link", () => {
  it("renders 'Quên mật khẩu?' link on Login pointing to /forgot-password", async () => {
    const c = await renderNode(<Login />);
    const link = [...c.querySelectorAll("a")].find((a) => a.textContent.includes("Quên mật khẩu?"));
    expect(link).toBeTruthy();
    expect(link.getAttribute("href")).toBe("/forgot-password");
  });

  it("renders two-column ForgotPassword instructions with no email input and back to login link", async () => {
    const c = await renderNode(<ForgotPassword />);
    expect(c.querySelector(".auth-intro.lp-ink")).not.toBeNull();
    expect(c.querySelectorAll("input").length).toBe(0);
    expect(c.textContent).toContain("quản trị viên");
    expect(c.textContent).toContain("/reset-password");
    const back = [...c.querySelectorAll("a")].find((a) => a.textContent.includes("Quay lại đăng nhập"));
    expect(back?.getAttribute("href")).toBe("/login");
  });
});
