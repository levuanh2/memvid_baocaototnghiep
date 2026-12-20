import assert from "node:assert/strict";
import test from "node:test";
import { citationMatchesChunk, resolveWorkspaceDocument } from "../src/utils/readerModel.js";

test("D19 resolves the selected document and exact cited paragraph", () => {
  const document = { document_id: "fixture-doc", source_stem: "fixture-prism" };
  const selected = resolveWorkspaceDocument(["fixture-prism"], [document]);
  assert.equal(selected, document);
  const citation = {kind: "studymap", id: "fixture-b", text: "dải màu tím"};
  const paragraphs = [
    {chunk_id: "fixture-a", text: "Cũng có dải màu tím."},
    {chunk_id: "fixture-b", text: "Quan sát dải màu tím ở cuối."},
  ];
  assert.deepEqual(paragraphs.filter(p => citationMatchesChunk(p, citation)), [paragraphs[1]]);
  assert.equal(citationMatchesChunk(paragraphs[1], {...citation, text: "không có ở đây"}), false);
});
