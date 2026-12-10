// @vitest-environment jsdom
// Perf (2026-12-10): coming back to the Library draws the last list at once (per-account cache)
// and refreshes it quietly; an answer that predates a write never overwrites the list.
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { StudyContextProvider } from "../../study/StudyContextProvider";
import { patchDocument } from "../../utils/studyApi";
import DocumentList from "./DocumentList";

vi.mock("../../auth/useAuth", () => ({ useAuth: () => ({ user: { id: "u1", display_name: "Lan" } }) }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const doc = (id, name) => ({ document_id: id, source_stem: id, title: `${name}.pdf`, display_name: name, status: "completed",
  ingest_status: "index_ready", created_at: "2026-12-01T00:00:00Z", ai: { index: "ready" } });
let libraryBody, hold, host, root;
beforeEach(() => {
  libraryBody = { documents: [doc("d1", "Kinh tế vi mô")], collections: [] };
  hold = false;
  localStorage.setItem("memvid-token", "token-a");
  vi.stubGlobal("fetch", vi.fn((url, opts = {}) => {
    const path = new URL(String(url), "http://x").pathname;
    if ((opts.method || "GET") !== "GET") return Promise.resolve(new Response("{}", { status: 200 }));
    if (path === "/api/library" && hold) return new Promise((resolve) => { hold = resolve; });
    return Promise.resolve(new Response(JSON.stringify(path === "/api/library" ? libraryBody : {}), { status: 200 }));
  }));
});
afterEach(() => { act(() => root?.unmount()); host?.remove(); vi.unstubAllGlobals(); localStorage.clear(); });

const flush = () => act(async () => { for (let i = 0; i < 12; i += 1) await new Promise((r) => setTimeout(r, 0)); });
async function mount() {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => root.render(<MemoryRouter><StudyContextProvider><DocumentList /></StudyContextProvider></MemoryRouter>));
}

it("a return visit shows the last list before the network answers", async () => {
  await mount();
  await flush();
  expect(host.textContent).toContain("Kinh tế vi mô");
  act(() => root.unmount());
  host.remove();

  hold = true; // the refresh will not answer
  await mount();
  expect(host.textContent).toContain("Kinh tế vi mô");
});

it("a refresh that started before a write does not put old values back", async () => {
  await mount();
  await flush();
  act(() => root.unmount());
  host.remove();

  hold = true;
  await mount(); // drawn from cache, quiet refresh pending
  const resolveOld = hold;
  await act(async () => { await patchDocument("d1", { display_name: "Tên mới" }); });
  // The answer computed before the write still lists a document the write has since changed.
  const stale = { documents: [doc("d1", "Kinh tế vi mô"), doc("d2", "Bản trước khi sửa")], collections: [] };
  await act(async () => resolveOld(new Response(JSON.stringify(stale), { status: 200 })));
  await flush();
  expect(host.textContent).not.toContain("Bản trước khi sửa");
  expect(host.querySelector('[role="alert"]')).toBeNull();
});
