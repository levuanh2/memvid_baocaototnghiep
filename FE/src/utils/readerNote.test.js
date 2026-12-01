// @vitest-environment jsdom
// V93-F2 (N7): a Reader passage handed to Notes with its real source.
import { describe, it, expect, afterEach } from "vitest";
import { readerNoteSource, readerNoteBlock, selectionInReader } from "./readerNote";

afterEach(() => { document.body.innerHTML = ""; window.getSelection().removeAllRanges(); });

describe("readerNoteSource", () => {
  const document_ = { document_id: "d1", title: "Hệ điều hành.pdf" };
  it("names the document, the section and the passage position", () => {
    expect(readerNoteSource({ document: document_, section: { title: "Tiến trình", order_index: 1 }, first: { chunk_index: 4 }, last: { chunk_index: 4 } }))
      .toBe("Hệ điều hành.pdf · Mục 2: Tiến trình · đoạn 5");
  });
  it("names both sections when the passage runs from one section into the next (#230 review P2)", () => {
    expect(readerNoteSource({ document: document_, section: { title: "Tiến trình", order_index: 0 }, lastSection: { title: "Bộ nhớ", order_index: 1 }, first: { chunk_index: 3 }, last: { chunk_index: 4 } }))
      .toBe("Hệ điều hành.pdf · Mục 1: Tiến trình – Mục 2: Bộ nhớ · đoạn 4–5");
  });
  it("gives a range when the passage spans several paragraphs, and omits a missing section", () => {
    expect(readerNoteSource({ document: document_, section: null, first: { chunk_index: 4 }, last: { chunk_index: 6 } }))
      .toBe("Hệ điều hành.pdf · đoạn 5–7");
  });
});

describe("readerNoteBlock", () => {
  it("quotes the passage and puts the source on its own line", () => {
    expect(readerNoteBlock({ text: "Tiến trình là chương trình đang chạy.", source: "A.pdf · đoạn 1" }))
      .toBe("“Tiến trình là chương trình đang chạy.”\n— A.pdf · đoạn 1");
  });
});

describe("selectionInReader", () => {
  const mount = () => {
    document.body.innerHTML = `
      <p id="outside">Ngoài trình đọc</p>
      <article id="reader">
        <div data-reader-chunk="c4"><p id="p4">Tiến trình là chương trình đang chạy.</p></div>
        <div data-reader-chunk="c5"><p id="p5">Mỗi tiến trình có bộ nhớ riêng.</p></div>
      </article>`;
    return document.getElementById("reader");
  };
  const select = (startNode, startOffset, endNode, endOffset) => {
    const range = document.createRange();
    range.setStart(startNode, startOffset);
    range.setEnd(endNode, endOffset);
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(range);
    return sel;
  };

  it("returns the selected text and the paragraphs it starts and ends in", () => {
    const root = mount();
    const t4 = document.getElementById("p4").firstChild;
    const t5 = document.getElementById("p5").firstChild;
    expect(selectionInReader(root, select(t4, 0, t4, 10))).toEqual({ text: "Tiến trình", firstChunkId: "c4", lastChunkId: "c4" });
    expect(selectionInReader(root, select(t4, 11, t5, 4))).toMatchObject({ firstChunkId: "c4", lastChunkId: "c5" });
  });

  it("refuses a selection that starts or ends outside a paragraph (heading, notice) (#230 review P3)", () => {
    document.body.innerHTML = `
      <article id="reader">
        <h2 id="h">Tiến trình</h2>
        <div data-reader-chunk="c4"><p id="p4">Tiến trình là chương trình đang chạy.</p></div>
      </article>`;
    const root = document.getElementById("reader");
    const h = document.getElementById("h").firstChild;
    const t4 = document.getElementById("p4").firstChild;
    expect(selectionInReader(root, select(h, 0, t4, 10))).toBeNull();
  });

  it("ignores no selection, a collapsed one, whitespace only, and a selection outside the reader", () => {
    const root = mount();
    const t4 = document.getElementById("p4").firstChild;
    expect(selectionInReader(root, null)).toBeNull();
    expect(selectionInReader(root, select(t4, 3, t4, 3))).toBeNull();
    expect(selectionInReader(root, select(t4, 10, t4, 11))).toBeNull();
    const out = document.getElementById("outside").firstChild;
    expect(selectionInReader(root, select(out, 0, out, 4))).toBeNull();
  });
});
