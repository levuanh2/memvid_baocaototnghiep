// @vitest-environment jsdom
// V93-F3 (N9/P7): an accessible linear view of the map — same nodes, tree order, levels,
// keyboard navigation, and choosing a row selects that node.
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { createRoot } from "react-dom/client";
import { act } from "react-dom/test-utils";
import ConceptList from "./ConceptList";

const NODES = [
  { id: "root", parent: null, title: "Hệ điều hành", order: 0 },
  { id: "a", parent: "root", title: "Tiến trình", order: 0 },
  { id: "a1", parent: "a", title: "Ngữ cảnh", order: 0 },
  { id: "b", parent: "root", title: "Bộ nhớ", order: 1 },
];

let container, root;
beforeEach(() => { container = document.createElement("div"); document.body.appendChild(container); root = createRoot(container); });
afterEach(() => { act(() => root.unmount()); container.remove(); });

const render = async (props) => { await act(async () => { root.render(<ConceptList nodes={NODES} onSelect={() => {}} {...props} />); }); };
const items = () => [...container.querySelectorAll("[role='treeitem']")];
const key = async (k) => { await act(async () => { document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true })); }); };

describe("ConceptList", () => {
  it("is a labelled tree with every node in order and its level, position and set size", async () => {
    await render();
    expect(container.querySelector("[role='tree']").getAttribute("aria-label")).toBe("Danh sách khái niệm");
    expect(items().map((li) => [li.textContent, li.getAttribute("aria-level"), li.getAttribute("aria-posinset"), li.getAttribute("aria-setsize")])).toEqual([
      ["Hệ điều hành", "1", "1", "1"],
      ["Tiến trình", "2", "1", "2"],
      ["Ngữ cảnh", "3", "1", "1"],
      ["Bộ nhớ", "2", "2", "2"],
    ]);
    // No collapse control exists, so no aria-expanded (Codex review of #231, P3).
    expect(items()[1].hasAttribute("aria-expanded")).toBe(false);
    expect(items()[2].hasAttribute("aria-expanded")).toBe(false);
  });

  it("has one tab stop and moves with the arrow keys, Home and End", async () => {
    await render();
    expect(items().map((li) => li.tabIndex)).toEqual([0, -1, -1, -1]);
    items()[0].focus();
    await key("ArrowDown");
    expect(document.activeElement.textContent).toBe("Tiến trình");
    await key("End");
    expect(document.activeElement.textContent).toBe("Bộ nhớ");
    await key("ArrowDown");
    expect(document.activeElement.textContent).toBe("Bộ nhớ");
    await key("Home");
    expect(document.activeElement.textContent).toBe("Hệ điều hành");
    await key("ArrowUp");
    expect(document.activeElement.textContent).toBe("Hệ điều hành");
    expect(items().filter((li) => li.tabIndex === 0)).toHaveLength(1);
  });

  it("Enter, Space and a click select the node; the selected row says so", async () => {
    const onSelect = vi.fn();
    await render({ onSelect, selectedId: "a1" });
    expect(items()[2].getAttribute("aria-selected")).toBe("true");
    expect(items()[0].getAttribute("aria-selected")).toBe("false");
    expect(items()[2].tabIndex).toBe(0);
    items()[2].focus();
    await key("Enter");
    await key("ArrowDown");
    await key(" ");
    await act(async () => { items()[0].click(); });
    expect(onSelect.mock.calls).toEqual([["a1"], ["b"], ["root"]]);
  });

  it("says plainly when the map has no nodes", async () => {
    await render({ nodes: [] });
    expect(container.textContent).toContain("Sơ đồ chưa có khái niệm nào.");
    expect(container.querySelector("[role='tree']")).toBeNull();
  });
});
