// @vitest-environment jsdom
// V93-F5 (P14): with local storage blocked, one notice says changes only last for this session.
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import StorageNotice from "./StorageNotice";
import { storageBlocked } from "../../utils/storageBlocked";

let container, root;
afterEach(() => { if (root) act(() => root.unmount()); container?.remove(); container = root = null; vi.restoreAllMocks(); });
const render = async () => {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => { root.render(<><StorageNotice /><StorageNotice /></>); });
};
const block = () => vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new DOMException("blocked", "SecurityError"); });

describe("StorageNotice", () => {
  it("detects blocked storage without throwing", () => {
    expect(storageBlocked()).toBe(false);
    block();
    expect(storageBlocked()).toBe(true);
  });

  it("shows nothing when storage works", async () => {
    await render();
    expect(container.querySelector("[data-storage-notice]")).toBeNull();
  });

  it("shows a single notice when storage is blocked, and it can be dismissed for this session", async () => {
    block();
    await render();
    const notices = container.querySelectorAll("[data-storage-notice]");
    expect(notices).toHaveLength(1);
    expect(notices[0].getAttribute("role")).toBe("status");
    expect(notices[0].textContent).toContain("chỉ giữ trong phiên này");
    await act(async () => { notices[0].querySelector("button").click(); });
    expect(container.querySelector("[data-storage-notice]")).toBeNull();
  });
});
