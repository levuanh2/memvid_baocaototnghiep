// @vitest-environment jsdom
// Controller-level lifecycle with a REAL Mind Elixir instance: the canvas
// selection (mind.bus "selectNodes") and the React selection must clear together,
// and the instance/transform must stay untouched.
import { describe, it, expect, vi, beforeAll, afterEach } from "vitest";
import { createRoot } from "react-dom/client";
import { act } from "react-dom/test-utils";
import MindElixir from "mind-elixir";
import { useMindMapController } from "./useMindMapController";
import { isRootOnly, setRootOnly } from "../utils/mindElixirRootOnly";
import { StudyContextProvider } from "../study/StudyContextProvider";

beforeAll(() => {
  window.matchMedia = window.matchMedia || (() => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  window.ResizeObserver = window.ResizeObserver || class { observe() {} unobserve() {} disconnect() {} };
});

function record(id, topics) {
  return {
    id,
    title: `Map ${id}`,
    nodes: [
      { id: "root", parent: null, kind: "root", title: "Root" },
      ...topics.map((t) => ({ id: t, parent: "root", kind: "topic", title: t.toUpperCase() })),
    ],
    relations: [],
    sources: [],
  };
}

function tree(topics) {
  return {
    nodeData: { id: "root", topic: "Root", expanded: true, children: topics.map((t) => ({ id: t, topic: t.toUpperCase(), children: [] })) },
    arrows: [],
    summaries: [],
  };
}

let container;
let root;
let latest;
afterEach(() => {
  act(() => { root?.unmount(); });
  container?.remove();
  container = null;
  root = null;
  latest = null;
});

function Harness({ data, mindRef }) {
  latest = useMindMapController(data);
  mindRef.current = latest;
  return null;
}

async function renderController(data, mindRef) {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => {
    root.render(<StudyContextProvider><Harness data={data} mindRef={mindRef} /></StudyContextProvider>);
  });
  return root;
}

async function rerenderController(data, mindRef) {
  await act(async () => {
    root.render(<StudyContextProvider><Harness data={data} mindRef={mindRef} /></StudyContextProvider>);
  });
}

// V93-F3: the concept list (and every other jumpTo caller) can name a node inside a collapsed
// branch. jumpTo used to no-op there (findEle finds nothing until the branch is open).
describe("useMindMapController — jumpTo into a collapsed branch", () => {
  it("opens the collapsed ancestors, then selects the node", async () => {
    const mindRef = { current: null };
    const data = { id: "map-c", title: "Map", nodes: [
      { id: "root", parent: null, kind: "root", title: "Root" },
      { id: "a", parent: "root", kind: "topic", title: "A" },
      { id: "a1", parent: "a", kind: "topic", title: "A1" },
    ], relations: [], sources: [] };
    await renderController(data, mindRef);
    const mindContainer = document.createElement("div");
    mindContainer.style.width = "1200px";
    mindContainer.style.height = "800px";
    document.body.appendChild(mindContainer);
    const mind = new MindElixir({ el: mindContainer, direction: MindElixir.SIDE, editable: false, keypress: false, toolBar: false, contextMenu: false });
    mind.init({ nodeData: { id: "root", topic: "Root", expanded: true, children: [
      { id: "a", topic: "A", expanded: false, children: [{ id: "a1", topic: "A1", children: [] }] },
    ] }, arrows: [], summaries: [] });
    mindRef.current.registerMindInstance(mind, new Map());
    mind.bus.addListener("selectNodes", (nodes) => mindRef.current.onNodeSelected(nodes));

    await act(async () => { mindRef.current.jumpTo("a1"); });

    expect(mind.nodeData.children[0].expanded).not.toBe(false);
    expect(mindRef.current.selected?.id).toBe("a1");
    mindContainer.remove();
  });

  it("leaves 'Chỉ chủ đề trung tâm' (root only) to select a branch node, and says so on the bus", async () => {
    const mindRef = { current: null };
    const data = { id: "map-r", title: "Map", nodes: [
      { id: "root", parent: null, kind: "root", title: "Root" },
      { id: "a", parent: "root", kind: "topic", title: "A" },
    ], relations: [], sources: [] };
    await renderController(data, mindRef);
    const mindContainer = document.createElement("div");
    mindContainer.style.width = "1200px";
    mindContainer.style.height = "800px";
    document.body.appendChild(mindContainer);
    const mind = new MindElixir({ el: mindContainer, direction: MindElixir.SIDE, editable: false, keypress: false, toolBar: false, contextMenu: false });
    mind.init({ nodeData: { id: "root", topic: "Root", expanded: true, children: [{ id: "a", topic: "A", children: [] }] }, arrows: [], summaries: [] });
    mindRef.current.registerMindInstance(mind, new Map());
    mind.bus.addListener("selectNodes", (nodes) => mindRef.current.onNodeSelected(nodes));
    const expandEvents = [];
    mind.bus.addListener("expandNode", () => expandEvents.push(1));
    setRootOnly(mind, true);
    expect(isRootOnly(mind)).toBe(true);

    await act(async () => { mindRef.current.jumpTo("a"); });

    expect(isRootOnly(mind)).toBe(false);
    expect(mindRef.current.selected?.id).toBe("a");
    expect(expandEvents.length).toBeGreaterThan(0);
    mindContainer.remove();
  });
});

describe("useMindMapController — selection lifecycle with a real Mind Elixir instance", () => {
  it("clearSelectedNode clears React selection AND the canvas selection, without touching the instance or transform", async () => {
    const mindRef = { current: null };
    const data = record("map-a", ["a", "b"]);
    await renderController(data, mindRef);

    const mindContainer = document.createElement("div");
    mindContainer.style.width = "1200px";
    mindContainer.style.height = "800px";
    document.body.appendChild(mindContainer);
    const mind = new MindElixir({ el: mindContainer, direction: MindElixir.SIDE, editable: false, keypress: false, toolBar: false, contextMenu: false });
    mind.init(tree(["a", "b"]));
    const toCenter = vi.spyOn(mind, "toCenter");
    const scaleFit = vi.spyOn(mind, "scaleFit");

    const controller = mindRef.current;
    controller.registerMindInstance(mind, new Map());
    // Same wiring MindElixirView uses: canvas selection -> controller.
    mind.bus.addListener("selectNodes", (nodes) => controller.onNodeSelected(nodes));

    await act(async () => { mind.selectNode(mind.findEle("a")); });
    expect(mindRef.current.selected?.id).toBe("a");
    const rootTransformBefore = mindContainer.querySelector("me-root")?.style.transform ?? "";

    await act(async () => { mindRef.current.clearSelectedNode(); });

    expect(mindRef.current.selected).toBeNull();
    expect(mindContainer.querySelectorAll("me-tpc.selected").length).toBe(0);
    expect(mind.currentNode ?? null).toBeNull();
    expect(mindContainer.querySelector("me-root")?.style.transform ?? "").toBe(rootTransformBefore);
    expect(toCenter).not.toHaveBeenCalled();
    expect(scaleFit).not.toHaveBeenCalled();

    mindContainer.remove();
  });

  it("switching to another map clears the selection, and returning to the first map starts with none", async () => {
    const mindRef = { current: null };
    await renderController(record("map-a", ["a"]), mindRef);
    await act(async () => { mindRef.current.onNodeSelected([{ id: "a", topic: "A" }]); });
    expect(mindRef.current.selected?.id).toBe("a");

    await rerenderController(record("map-b", ["x"]), mindRef);
    expect(mindRef.current.selected).toBeNull();

    await rerenderController(record("map-a", ["a"]), mindRef);
    expect(mindRef.current.selected).toBeNull();
  });
});

describe("useMindMapController — lastSelectedForExport (H3A)", () => {
  it("clearSelectedNode({ preserveExportIntent: true }) clears the live selection but keeps lastSelectedForExport", async () => {
    const mindRef = { current: null };
    await renderController(record("map-a", ["a", "b"]), mindRef);
    await act(async () => { mindRef.current.onNodeSelected([{ id: "a", topic: "A" }]); });
    expect(mindRef.current.selected?.id).toBe("a");
    expect(mindRef.current.lastSelectedForExport).toBe("a");

    await act(async () => { mindRef.current.clearSelectedNode({ preserveExportIntent: true }); });

    expect(mindRef.current.selected).toBeNull();
    expect(mindRef.current.lastSelectedForExport).toBe("a"); // survives a panel-only close
  });

  it("plain clearSelectedNode() (no args) clears BOTH the live selection and lastSelectedForExport", async () => {
    const mindRef = { current: null };
    await renderController(record("map-a", ["a", "b"]), mindRef);
    await act(async () => { mindRef.current.onNodeSelected([{ id: "a", topic: "A" }]); });

    await act(async () => { mindRef.current.clearSelectedNode(); });

    expect(mindRef.current.selected).toBeNull();
    expect(mindRef.current.lastSelectedForExport).toBeNull(); // leaving the workspace is a real "start fresh" signal
  });

  it("selecting a different node after a preserved close updates lastSelectedForExport to the new node", async () => {
    const mindRef = { current: null };
    await renderController(record("map-a", ["a", "b"]), mindRef);
    await act(async () => { mindRef.current.onNodeSelected([{ id: "a", topic: "A" }]); });
    await act(async () => { mindRef.current.clearSelectedNode({ preserveExportIntent: true }); });
    expect(mindRef.current.lastSelectedForExport).toBe("a");

    await act(async () => { mindRef.current.onNodeSelected([{ id: "b", topic: "B" }]); });
    expect(mindRef.current.lastSelectedForExport).toBe("b");
  });

  it("switching maps clears lastSelectedForExport too -- never leaks a pick from one map into another", async () => {
    const mindRef = { current: null };
    await renderController(record("map-a", ["a"]), mindRef);
    await act(async () => { mindRef.current.onNodeSelected([{ id: "a", topic: "A" }]); });
    await act(async () => { mindRef.current.clearSelectedNode({ preserveExportIntent: true }); });
    expect(mindRef.current.lastSelectedForExport).toBe("a");

    await rerenderController(record("map-b", ["x"]), mindRef);
    expect(mindRef.current.lastSelectedForExport).toBeNull();
  });
});
