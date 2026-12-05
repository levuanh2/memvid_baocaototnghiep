// @vitest-environment jsdom
// V9.5 Phase I: one-time reset link. Token from the URL fragment, dropped after use.
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ resetPassword: vi.fn() }));
vi.mock("../utils/api", () => api);
import ResetPassword from "./ResetPassword";

let container;
let root;

async function render() {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => { root.render(<MemoryRouter><ResetPassword /></MemoryRouter>); });
  return container;
}

async function type(input, value) {
  const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
  await act(async () => {
    set.call(input, value);
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

async function go(c, pw, again = pw) {
  await type(c.querySelector("#reset-password"), pw);
  await type(c.querySelector("#reset-confirm"), again);
  await act(async () => { c.querySelector("form").requestSubmit(); });
}

const alertText = (c) => c.querySelector('[role="alert"]')?.textContent || "";

beforeEach(() => {
  api.resetPassword.mockReset();
  window.history.replaceState(null, "", "/reset-password#tok123");
});
afterEach(() => { act(() => root.unmount()); container.remove(); });

describe("ResetPassword", () => {
  it("sends the fragment token and the new password, then drops the token from the URL", async () => {
    api.resetPassword.mockResolvedValue({ ok: true });
    const c = await render();
    await go(c, "new-password-1");
    expect(api.resetPassword).toHaveBeenCalledWith({ token: "tok123", password: "new-password-1" });
    expect(c.textContent).toContain("Đã đặt mật khẩu mới");
    expect(window.location.hash).toBe("");
  });

  it("removes the token from the address bar on arrival, before any submit", async () => {
    await render();
    expect(window.location.hash).toBe("");
    expect(window.location.pathname).toBe("/reset-password");
  });

  it("checks length and match before calling the server", async () => {
    const c = await render();
    await go(c, "short");
    expect(alertText(c)).toContain("ít nhất 8 ký tự");
    await go(c, "new-password-1", "other-password");
    expect(alertText(c)).toContain("không khớp");
    expect(api.resetPassword).not.toHaveBeenCalled();
  });

  it("says what to do when the link is used or expired", async () => {
    api.resetPassword.mockRejectedValue(Object.assign(new Error("x"), { code: "invalid_reset_link" }));
    const c = await render();
    await go(c, "new-password-1");
    expect(alertText(c)).toContain("xin một liên kết mới");
  });

  it("refuses to submit without a token", async () => {
    window.history.replaceState(null, "", "/reset-password");
    const c = await render();
    expect(c.querySelector('button[type="submit"]').disabled).toBe(true);
    expect(alertText(c)).toContain("xin một liên kết mới");
  });
});
