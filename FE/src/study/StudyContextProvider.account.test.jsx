// @vitest-environment jsdom
// Codex review of PR 281, round 4 (2026-12-10): the study selection and history sit above the auth
// gate, so they must be forgotten when the signed-in person changes (logout, other account), and
// kept when the same person stays.
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it } from "vitest";
import { AuthContext } from "../auth/context";
import { StudyContextProvider } from "./StudyContextProvider";
import { useStudyContext } from "./useStudyContext";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let host, root, ctx;
afterEach(() => { act(() => root?.unmount()); host?.remove(); });

function Probe() { ctx = useStudyContext(); return null; }
const ui = (user) => (
  <AuthContext.Provider value={{ user }}>
    <StudyContextProvider><Probe /></StudyContextProvider>
  </AuthContext.Provider>
);

async function start() {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => root.render(ui({ id: "a" })));
  await act(async () => { ctx.selectDocument("doc-of-a"); ctx.selectQuestion("question-of-a"); });
  expect(ctx.selectedDocument).toBe("doc-of-a");
}

it("another account starts with an empty selection and history", async () => {
  await start();
  await act(async () => root.render(ui({ id: "b" })));
  expect(ctx.selectedDocument).toBeNull();
  expect(ctx.selectedQuestion).toBeNull();
  expect(ctx.history ?? []).toHaveLength(0);
});

it("logout forgets the selection", async () => {
  await start();
  await act(async () => root.render(ui(null)));
  expect(ctx.selectedDocument).toBeNull();
});

it("the same person (a new user object, same id) keeps the selection", async () => {
  await start();
  await act(async () => root.render(ui({ id: "a", display_name: "refreshed" })));
  expect(ctx.selectedDocument).toBe("doc-of-a");
});
