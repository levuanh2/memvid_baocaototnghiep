// @vitest-environment jsdom
// V93-F5 (P2): an unknown address shows a real 404 page with a way back, not a silent redirect.
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it } from "vitest";
import NotFoundPage from "./NotFoundPage";

let container, root;
afterEach(() => { if (root) act(() => root.unmount()); container?.remove(); container = root = null; });

async function render(signedIn) {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => {
    root.render(<MemoryRouter initialEntries={["/khong-co-trang-nay"]}><Routes><Route path="*" element={<NotFoundPage signedIn={signedIn} />} /></Routes></MemoryRouter>);
  });
}

describe("NotFoundPage", () => {
  it("says the page does not exist, names the address, and offers a way back", async () => {
    await render(false);
    expect(container.querySelector("h1").textContent).toBe("Không tìm thấy trang này");
    expect(container.textContent).toContain("/khong-co-trang-nay");
    expect(container.querySelector("a[href='/']").textContent).toBe("Về trang chủ");
    expect(container.querySelector("a[href='/app']")).toBeNull();
    expect(document.title).toContain("Không tìm thấy trang");
  });

  it("offers the study space to a signed-in user", async () => {
    await render(true);
    expect(container.querySelector("a[href='/app']").textContent).toBe("Mở không gian học");
  });
});
