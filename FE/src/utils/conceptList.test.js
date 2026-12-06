// V93-F3 (N9/P7): the map's nodes as a linear list in tree order, from the map record itself.
import { describe, it, expect } from "vitest";
import { conceptRows, liveConceptNodes } from "./conceptList";

const NODES = [
  { id: "b", parent: "root", title: "Bộ nhớ", order: 1 },
  { id: "root", parent: null, title: "Hệ điều hành", order: 0 },
  { id: "a2", parent: "a", title: "Lập lịch", order: 1 },
  { id: "a", parent: "root", title: "Tiến trình", order: 0 },
  { id: "a1", parent: "a", title: "Ngữ cảnh", order: 0 },
];

describe("conceptRows", () => {
  it("walks the tree depth first in each parent's order, with level, position and set size", () => {
    expect(conceptRows(NODES)).toEqual([
      { id: "root", title: "Hệ điều hành", level: 1, posinset: 1, setsize: 1, hasChildren: true },
      { id: "a", title: "Tiến trình", level: 2, posinset: 1, setsize: 2, hasChildren: true },
      { id: "a1", title: "Ngữ cảnh", level: 3, posinset: 1, setsize: 2, hasChildren: false },
      { id: "a2", title: "Lập lịch", level: 3, posinset: 2, setsize: 2, hasChildren: false },
      { id: "b", title: "Bộ nhớ", level: 2, posinset: 2, setsize: 2, hasChildren: false },
    ]);
  });

  it("keeps the record's order when `order` is missing, and strips Markdown from titles", () => {
    const rows = conceptRows([
      { id: "r", parent: null, title: "**Gốc**" },
      { id: "x", parent: "r", title: "Thứ nhất" },
      { id: "y", parent: "r", title: "Thứ hai" },
    ]);
    expect(rows.map((r) => r.title)).toEqual(["Gốc", "Thứ nhất", "Thứ hai"]);
  });

  it("returns nothing for no nodes and never loops on a broken parent chain", () => {
    expect(conceptRows([])).toEqual([]);
    expect(conceptRows(undefined)).toEqual([]);
    const rows = conceptRows([{ id: "r", parent: null, title: "R" }, { id: "x", parent: "x", title: "Vòng" }]);
    expect(rows.map((r) => r.id)).toEqual(["r"]);
  });
});

describe("review of #231 (Codex)", () => {
  it("keeps nodes whose parent is missing, under the root, as the canvas does", () => {
    const rows = conceptRows([{ id: "r", parent: null, title: "Gốc" }, { id: "x", parent: "ghost", title: "Mồ côi" }]);
    expect(rows.map((r) => [r.id, r.level])).toEqual([["r", 1], ["x", 2]]);
  });

  it("reads the live canvas tree (unsaved edits included) when a mind instance is there", () => {
    const record = { nodes: [{ id: "r", parent: null, title: "Gốc" }, { id: "a", parent: "r", title: "A cũ" }] };
    const mind = { nodeData: { id: "r", topic: "Gốc", children: [{ id: "a", topic: "A đã sửa", children: [] }, { id: "n", topic: "Nút mới", children: [] }] }, arrows: [] };
    expect(conceptRows(liveConceptNodes(mind, record)).map((r) => r.title)).toEqual(["Gốc", "A đã sửa", "Nút mới"]);
    expect(conceptRows(liveConceptNodes(null, record)).map((r) => r.title)).toEqual(["Gốc", "A cũ"]);
  });
});
