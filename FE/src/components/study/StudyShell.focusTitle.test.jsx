// @vitest-environment jsdom
// V93-F7 (P11, Codex P3 on #237): the page title takes focus once per item. React Router reuses the
// result page when only :attemptId changes, so a new item must take focus again; a quiet reload of
// the same item must not.
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import StudyShell from "./StudyShell";

vi.mock("../../study/useStudyContext", () => ({
  useStudyContext: () => ({ selectedDocument: null, selectedTopic: null, selectedEntity: null, selectedQuestion: null, selectionSource: null }),
}));

let container, root;
afterEach(() => { if (root) act(() => root.unmount()); container?.remove(); container = root = null; });

const shell = (props) => (
  <MemoryRouter initialEntries={["/app/study/result/a"]}>
    <StudyShell eyebrow="Kết quả" backTo="/app/study" {...props}><button type="button">Khác</button></StudyShell>
  </MemoryRouter>
);
async function render(props) {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => { root.render(shell(props)); });
}
const rerender = (props) => act(async () => { root.render(shell(props)); });
const h1 = () => container.querySelector("h1");

describe("StudyShell focusTitle", () => {
  it("focuses the title once the first item is in", async () => {
    await render({ title: "Bài A", loading: true, focusTitle: "a" });
    expect(document.activeElement).not.toBe(h1());
    await rerender({ title: "Bài A", loading: false, focusTitle: "a" });
    expect(document.activeElement).toBe(h1());
  });

  it("focuses the title again for a new item in the same mounted page", async () => {
    await render({ title: "Bài A", loading: false, focusTitle: "a" });
    container.querySelector("main button").focus();
    await rerender({ title: "Bài B", loading: true, focusTitle: "b" });
    await rerender({ title: "Bài B", loading: false, focusTitle: "b" });
    expect(document.activeElement).toBe(h1());
  });

  it("does not take focus back for a quiet reload of the same item", async () => {
    await render({ title: "Bài A", loading: false, focusTitle: "a" });
    const other = container.querySelector("main button");
    other.focus();
    await rerender({ title: "Bài A (đã chấm lại)", loading: false, focusTitle: "a" });
    expect(document.activeElement).toBe(other);
  });

  it("never focuses the title without focusTitle, or on error/notFound", async () => {
    await render({ title: "Bài A", loading: false });
    expect(document.activeElement).not.toBe(h1());
    await rerender({ title: "Bài A", loading: false, focusTitle: "a", error: "Lỗi" });
    expect(document.activeElement).not.toBe(h1());
    await rerender({ title: "Bài A", loading: false, focusTitle: "a", notFound: true, error: "Không có" });
    expect(document.activeElement).not.toBe(h1());
  });
});
