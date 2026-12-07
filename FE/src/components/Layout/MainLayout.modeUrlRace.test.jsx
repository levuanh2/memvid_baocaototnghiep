// @vitest-environment jsdom
//
// XB-5 (V9.3 final QA): a late `?tab=` commit of the app's OWN earlier write must never restore an
// older workspace mode over the user's latest choice.
//
// MainLayout writes the active mode into `?tab=` with `navigate(..., { replace: true })`. React
// Router's BrowserRouter updates window.history at once but commits the new location to React in a
// transition, so `requestedWorkspaceMode` (Workspace.jsx reads it from useSearchParams) can arrive
// after the user has already picked another mode. This test holds the router commit back on purpose:
// the mocked navigate updates window.history synchronously (as the real history does), and the test
// decides when each location is committed, by re-rendering with that location's `?tab=` and key.
import { describe, it, expect, vi, beforeAll, beforeEach, afterEach } from "vitest";
import { createRoot } from "react-dom/client";
import { act } from "react-dom/test-utils";
import MainLayout from "./MainLayout";
import { StudyContextProvider } from "../../study/StudyContextProvider";
import { resolveInitialTab } from "../../utils/workspaceInit";

const writes = [];
let keySeq = 0;

beforeAll(() => {
  window.matchMedia = window.matchMedia || function () {
    return { matches: false, addEventListener() {}, removeEventListener() {} };
  };
  Element.prototype.scrollIntoView = Element.prototype.scrollIntoView || (() => {});
  window.ResizeObserver = window.ResizeObserver || class {
    observe() {} unobserve() {} disconnect() {}
  };
});

vi.mock("react-router-dom", () => {
  // Like createBrowserHistory: the URL changes now, the React commit comes later (test-controlled).
  // One stable function, as the real useNavigate is while the pathname stays /app.
  const navigate = (to, opts = {}) => {
    if (typeof to !== "object") return;
    const key = `own${++keySeq}`;
    window.history.replaceState({ usr: opts.state, key }, "", `${to.pathname}${to.search || ""}${to.hash || ""}`);
    writes.push({ search: to.search || "", key });
  };
  return {
    Link: ({ children, to, ...rest }) => <a href={to} {...rest}>{children}</a>,
    useNavigate: () => navigate,
    useLocation: () => ({ pathname: "/app" }),
  };
});
vi.mock("../../auth/useAuth", () => ({
  useAuth: () => ({ user: { id: "u1", name: "Test User" }, logout: vi.fn() }),
}));
vi.mock("./SidebarLeft", () => ({ default: () => <div data-testid="sidebar-left-stub" /> }));
vi.mock("./SidebarRight", () => ({ default: () => <div data-testid="sidebar-right-stub" /> }));
vi.mock("./WorkspaceContainer", () => ({ default: ({ mode }) => <div data-testid="workspace-stub">{mode}</div> }));
vi.mock("../mindmap/KnowledgeInspector", () => ({ default: () => <div data-testid="inspector-stub" /> }));
vi.mock("../study/ResearchTimeline", () => ({ default: () => <div data-testid="timeline-stub" /> }));
vi.mock("./AccountMenu", () => ({ default: () => <div data-testid="account-menu-stub" /> }));
vi.mock("../ui/Toaster", () => ({ default: () => null }));
vi.mock("../shortcuts/ShortcutsOverlay", () => ({ default: () => null }));

let container;
let root;

beforeEach(() => {
  writes.length = 0;
  window.history.replaceState(null, "", "/app");
});

afterEach(() => {
  if (root) act(() => root.unmount());
  if (container) { document.body.removeChild(container); container = null; }
});

const tree = (search, key, navigationType = "REPLACE") => (
  <StudyContextProvider>
    <MainLayout
      selectedSources={[]}
      setSelectedSources={() => {}}
      initialWorkspaceMode="chat"
      requestedWorkspaceMode={resolveInitialTab(new URLSearchParams(search).get("tab"))}
      requestedLocationKey={key}
      requestedNavigationType={navigationType}
    />
  </StudyContextProvider>
);

async function mount() {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => { root.render(tree("", "initial")); });
}
// Commit a location to React, the way BrowserRouter's transition eventually does.
const commit = (w) => act(async () => { root.render(tree(w.search, w.key)); });
// Browser Back/Forward: the history entry with that key becomes current, then React commits a POP.
const pop = (search, key) => act(async () => {
  window.history.replaceState({ key }, "", `/app${search}`);
  root.render(tree(search, key, "POP"));
});
// An external navigation that stays on /app (Command Palette, Continue, Back/Forward).
const external = (search, key) => act(async () => {
  window.history.replaceState({ key }, "", `/app${search}`);
  root.render(tree(search, key, "PUSH"));
});
const mode = () => container.querySelector('[data-testid="workspace-stub"]').textContent;
const pick = (title) => act(async () => {
  container.querySelector(`[role="tab"][title="${title}"]`).dispatchEvent(new MouseEvent("click", { bubbles: true }));
});

describe("XB-5: the latest explicit mode choice wins over a delayed ?tab= commit", () => {
  it("a late commit of the previous choice does not snap the mode back", async () => {
    await mount();
    await pick("Sơ đồ tư duy");
    await pick("Tóm tắt");
    expect(writes.map((w) => w.search)).toEqual(["?tab=mindmap", "?tab=summary"]);
    await commit(writes[0]); // the router commits ?tab=mindmap only now
    expect(mode()).toBe("summary");
    expect(window.location.search).toBe("?tab=summary");
    await commit(writes[1]);
    expect(mode()).toBe("summary");
  });

  it("rapid switching across all five modes ends on the last choice, commits landing in order", async () => {
    await mount();
    for (const t of ["Đọc nguồn", "Sơ đồ tư duy", "Tóm tắt", "Ghi chú", "Trò chuyện", "Sơ đồ tư duy"]) await pick(t);
    expect(mode()).toBe("mindmap");
    for (const w of writes.slice(0, -1)) {
      await commit(w);
      expect(mode()).toBe("mindmap");
    }
    await commit(writes[writes.length - 1]);
    expect(mode()).toBe("mindmap");
    expect(window.location.search).toBe("?tab=mindmap");
  });

  it("commits that skip intermediate writes (one batched transition) leave nothing behind for later navigations", async () => {
    await mount();
    await pick("Sơ đồ tư duy");
    await pick("Trò chuyện");
    await commit(writes[1]); // only the final location commits; its ?tab= equals the previous one
    expect(mode()).toBe("chat");
    await external("?tab=mindmap", "palette"); // Command Palette "Sơ đồ tư duy" must still work
    expect(mode()).toBe("mindmap");
  });

  it("an external navigation on /app still applies, also while the app's own writes are uncommitted", async () => {
    await mount();
    await pick("Đọc nguồn");
    await external("?tab=summary", "palette");
    expect(mode()).toBe("summary");
    await external("?tab=reader", "back"); // browser Back to an entry with another ?tab=
    expect(mode()).toBe("reader");
    await external("", "back2"); // no ?tab= at all means Chat
    expect(mode()).toBe("chat");
  });

  it("echo commits that land out of order never restore an older choice", async () => {
    await mount();
    await pick("Đọc nguồn");
    await pick("Sơ đồ tư duy");
    await commit(writes[1]); // the newer location first
    expect(mode()).toBe("mindmap");
    await commit(writes[0]); // then the older one
    expect(mode()).toBe("mindmap");
    expect(window.location.search).toBe("?tab=mindmap");
  });

  it("an external navigation whose ?tab= equals a pending own write still applies", async () => {
    await mount();
    await pick("Đọc nguồn");
    await pick("Sơ đồ tư duy");
    await external("?tab=reader", "palette"); // not our write, even though our "reader" is pending
    expect(mode()).toBe("reader");
  });

  it("Back to an entry the app rewrote applies once its own echo has committed", async () => {
    await mount();
    await pick("Sơ đồ tư duy");
    await commit(writes[0]); // our echo, consumed
    await external("?tab=summary", "palette");
    expect(mode()).toBe("summary");
    await pop("?tab=mindmap", writes[0].key); // Back: same entry key
    expect(mode()).toBe("mindmap");
  });

  it("Back to an entry the app wrote applies even if that write's echo never committed", async () => {
    await mount();
    await pick("Sơ đồ tư duy"); // own write, commit still pending
    await external("?tab=summary", "palette"); // a push makes that entry a real previous entry
    expect(mode()).toBe("summary");
    await pop("?tab=mindmap", writes[0].key); // Back to it
    expect(mode()).toBe("mindmap");
    expect(window.location.search).toBe("?tab=mindmap");
  });
});
