// @vitest-environment jsdom
// V9.3 P5b — Notes Preview storage (owner brief C): browser-only, one note per signed-in
// user and document, nothing synced, kept on logout (option A), in-memory drafts dropped.
import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import {
  NOTE_MAX, noteKey, readNote, writeNote, deleteNote,
  setPendingNote, flushPendingNotes, forgetPendingNotes, hasPendingNotes, takeNotesLostNotice,
  resolveWorkspaceDocument, appendToNote, noteCandidates, NOTE_WRITTEN_EVENT,
  writeNoteIfUnchanged, flushThenForgetPendingNotes, readRecoveredDraft, clearRecoveredDraft,
} from "./notesPreview";
import { xoaDuLieuPhienNguoiDung } from "../auth/phienNguoiDung";

beforeEach(() => { window.localStorage.clear(); forgetPendingNotes(); });
afterEach(() => { vi.restoreAllMocks(); });

const blockStorage = () => {
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new DOMException("blocked", "SecurityError"); });
};

describe("keys and isolation", () => {
  it("keys a note by user and document, and has no key without both", () => {
    expect(noteKey("u1", "d1")).toBe("studymap.notes.v1:u1:d1");
    expect(noteKey(null, "d1")).toBeNull();
    expect(noteKey("u1", "")).toBeNull();
  });

  it("never returns another user's or another document's note", () => {
    expect(writeNote("u1", "d1", "ghi chú của u1").ok).toBe(true);
    expect(readNote("u1", "d1").text).toBe("ghi chú của u1");
    expect(readNote("u2", "d1").text).toBe("");
    expect(readNote("u1", "d2").text).toBe("");
  });

  it("does not save without a signed-in user", () => {
    expect(writeNote(null, "d1", "x")).toEqual({ ok: false, error: "no_user" });
    expect(window.localStorage.length).toBe(0);
  });
});

describe("saving", () => {
  it("records when the note was saved", () => {
    const r = writeNote("u1", "d1", "abc");
    expect(r.ok).toBe(true);
    expect(typeof r.savedAt).toBe("string");
    expect(readNote("u1", "d1").savedAt).toBe(r.savedAt);
  });

  it("refuses a note over the limit instead of cutting it", () => {
    const r = writeNote("u1", "d1", "x".repeat(NOTE_MAX + 1));
    expect(r).toEqual({ ok: false, error: "too_long" });
    expect(readNote("u1", "d1").text).toBe("");
  });

  it("reports blocked storage instead of throwing", () => {
    blockStorage();
    expect(writeNote("u1", "d1", "abc")).toEqual({ ok: false, error: "blocked" });
  });

  it("deletes only that user's note for that document", () => {
    writeNote("u1", "d1", "a");
    writeNote("u1", "d2", "b");
    writeNote("u2", "d1", "c");
    expect(deleteNote("u1", "d1").ok).toBe(true);
    expect(readNote("u1", "d1").text).toBe("");
    expect(readNote("u1", "d2").text).toBe("b");
    expect(readNote("u2", "d1").text).toBe("c");
  });
});

describe("pending drafts and logout", () => {
  it("flushes pending drafts to storage", () => {
    setPendingNote("u1", "d1", "chưa lưu");
    expect(hasPendingNotes()).toBe(true);
    expect(flushPendingNotes()).toEqual({ ok: true });
    expect(readNote("u1", "d1").text).toBe("chưa lưu");
    expect(hasPendingNotes()).toBe(false);
  });

  it("keeps the draft pending and says so when storage is blocked", () => {
    setPendingNote("u1", "d1", "chưa lưu");
    blockStorage();
    expect(flushPendingNotes()).toEqual({ ok: false, failed: 1 });
    expect(hasPendingNotes()).toBe(true);
  });

  // Independent review of #210 (P2): forced session ends (401, bfcache user mismatch, logout
  // after a password change) called this cleanup, which dropped a pending draft unsaved and
  // silently. It now writes pending drafts first, then clears memory; saved notes stay (A).
  it("session cleanup writes pending drafts, then clears memory, and keeps saved notes (owner option A)", () => {
    writeNote("u1", "d1", "đã lưu");
    setPendingNote("u1", "d2", "nháp trong bộ nhớ");
    xoaDuLieuPhienNguoiDung();
    expect(hasPendingNotes()).toBe(false);
    expect(readNote("u1", "d1").text).toBe("đã lưu");
    expect(readNote("u1", "d2").text).toBe("nháp trong bộ nhớ");
    expect(takeNotesLostNotice()).toBe(false);
  });

  it("a forced session end that cannot save says so and never claims the draft was saved", () => {
    setPendingNote("u1", "d2", "nháp trong bộ nhớ");
    const realSetItem = Storage.prototype.setItem;
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(function (k, v) {
      if (String(k).startsWith("studymap.notes.v1")) throw new DOMException("blocked", "SecurityError");
      return realSetItem.call(this, k, v);
    });
    xoaDuLieuPhienNguoiDung();
    vi.restoreAllMocks();
    expect(hasPendingNotes()).toBe(false);
    expect(readNote("u1", "d2").text).toBe("");
    expect(takeNotesLostNotice()).toBe(true);
    expect(takeNotesLostNotice()).toBe(false); // shown once
  });
});

describe("resolveWorkspaceDocument", () => {
  const docs = [
    { document_id: "a", source_stem: "kinh_te", title: "Kinh tế.pdf" },
    { document_id: "b", source_stem: "trung", title: "Trùng 1.pdf" },
    { document_id: "c", source_stem: "trung", title: "Trùng 2.pdf" },
  ];
  it("picks the one document whose stem matches the active source", () => {
    expect(resolveWorkspaceDocument(["kinh_te"], docs)).toEqual({ document: docs[0], reason: "unique" });
  });
  it("never guesses between two documents with the same stem", () => {
    expect(resolveWorkspaceDocument(["trung"], docs)).toEqual({ document: null, reason: "ambiguous" });
  });
  it("asks when no source is selected or nothing matches", () => {
    expect(resolveWorkspaceDocument([], docs)).toEqual({ document: null, reason: "none" });
    expect(resolveWorkspaceDocument(["khac"], docs)).toEqual({ document: null, reason: "none" });
  });
});

describe("appendToNote (V93-F1 save summary to note)", () => {
  it("adds the block after the existing note, never replacing it", () => {
    writeNote("u1", "d1", "ghi chú cũ");
    const r = appendToNote("u1", "d1", "Tóm tắt mới");
    expect(r.ok).toBe(true);
    expect(readNote("u1", "d1").text).toBe("ghi chú cũ\n\nTóm tắt mới");
  });

  it("writes the block alone when there is no note yet, for that user and document only", () => {
    expect(appendToNote("u1", "d1", "Tóm tắt").ok).toBe(true);
    expect(readNote("u1", "d1").text).toBe("Tóm tắt");
    expect(readNote("u2", "d1").text).toBe("");
    expect(readNote("u1", "d2").text).toBe("");
  });

  it("first writes a draft still pending for that note, so the typed text is kept", () => {
    writeNote("u1", "d1", "đã lưu");
    setPendingNote("u1", "d1", "đã lưu và đang gõ");
    expect(appendToNote("u1", "d1", "Tóm tắt").ok).toBe(true);
    expect(readNote("u1", "d1").text).toBe("đã lưu và đang gõ\n\nTóm tắt");
    expect(hasPendingNotes()).toBe(false);
  });

  it("refuses, and changes nothing, when the result would pass the note limit", () => {
    writeNote("u1", "d1", "x".repeat(NOTE_MAX - 5));
    expect(appendToNote("u1", "d1", "Tóm tắt dài")).toEqual({ ok: false, error: "too_long" });
    expect(readNote("u1", "d1").text).toBe("x".repeat(NOTE_MAX - 5));
  });

  it("reports blocked storage and does not claim success", () => {
    blockStorage();
    expect(appendToNote("u1", "d1", "Tóm tắt")).toEqual({ ok: false, error: "blocked" });
  });

  it("needs a user and a document", () => {
    expect(appendToNote(null, "d1", "x")).toEqual({ ok: false, error: "no_user" });
  });

  it("announces the write so an open Notes pane reloads instead of saving its stale copy", () => {
    const seen = [];
    const on = (e) => seen.push(e.detail);
    window.addEventListener(NOTE_WRITTEN_EVENT, on);
    appendToNote("u1", "d1", "Tóm tắt");
    window.removeEventListener(NOTE_WRITTEN_EVENT, on);
    expect(seen).toEqual([{ userId: "u1", documentId: "d1" }]);
  });
});

describe("noteCandidates", () => {
  const docs = [
    { document_id: "d1", source_stem: "giai-tich" },
    { document_id: "d2", source_stem: "giai-tich" },
    { document_id: "d3", source_stem: "dai-so" },
  ];
  it("lists every caller document behind any of the summary's sources", () => {
    expect(noteCandidates(["giai-tich"], docs).map((d) => d.document_id)).toEqual(["d1", "d2"]);
    expect(noteCandidates(["dai-so", "giai-tich"], docs).map((d) => d.document_id)).toEqual(["d1", "d2", "d3"]);
    expect(noteCandidates(["khac"], docs)).toEqual([]);
    expect(noteCandidates([], docs)).toEqual([]);
  });
});

describe("writeNoteIfUnchanged (V93-F6 cross-tab conflicts)", () => {
  it("writes when the stored note is still the one this tab loaded", () => {
    const first = writeNote("u1", "d1", "bản đầu");
    const r = writeNoteIfUnchanged("u1", "d1", "bản sửa", first.rev);
    expect(r.ok).toBe(true);
    expect(readNote("u1", "d1").text).toBe("bản sửa");
  });

  it("refuses, and keeps the other tab's text, when another tab saved since", () => {
    const first = writeNote("u1", "d1", "bản đầu");
    writeNote("u1", "d1", "tab khác đã lưu");
    window.localStorage.setItem("studymap.notes.v1:u1:d1", JSON.stringify({ text: "tab khác đã lưu", savedAt: "2099-01-01T00:00:00.000Z" }));
    const r = writeNoteIfUnchanged("u1", "d1", "bản của tab này", first.rev);
    expect(r).toMatchObject({ ok: false, error: "conflict", current: { text: "tab khác đã lưu" } });
    expect(readNote("u1", "d1").text).toBe("tab khác đã lưu");
  });

  it("treats a note created by another tab as a conflict for a tab that loaded none", () => {
    writeNote("u1", "d1", "tab khác tạo");
    expect(writeNoteIfUnchanged("u1", "d1", "tab này", null)).toMatchObject({ ok: false, error: "conflict" });
  });
});

describe("review of #234 (agy P1)", () => {
  it("two saves in the same millisecond still get different versions, so a stale tab cannot overwrite", () => {
    vi.spyOn(Date.prototype, "toISOString").mockReturnValue("2026-12-02T00:00:00.000Z");
    const mine = writeNote("u1", "d1", "bản đầu");
    writeNote("u1", "d1", "tab khác cùng mili giây");
    expect(writeNoteIfUnchanged("u1", "d1", "tab này", mine.rev ?? mine.savedAt)).toMatchObject({ ok: false, error: "conflict" });
    expect(readNote("u1", "d1").text).toBe("tab khác cùng mili giây");
  });

  it("a pending draft written at session end never overwrites a newer version from another tab", () => {
    const first = writeNote("u1", "d1", "bản đầu");
    setPendingNote("u1", "d1", "nháp tab này", first.rev ?? first.savedAt);
    writeNote("u1", "d1", "tab khác đã lưu");
    // Since #234 delta review (Codex P2) the refused draft is kept for recovery, not counted lost.
    expect(flushPendingNotes()).toEqual({ ok: true, recovered: 1 });
    expect(readNote("u1", "d1").text).toBe("tab khác đã lưu");
    expect(readRecoveredDraft("u1", "d1").text).toBe("nháp tab này");
  });
});

describe("review of #234 (Codex P2): a conflicted draft at session end stays recoverable", () => {
  it("keeps the refused draft under a recovery key instead of dropping it", () => {
    const first = writeNote("u1", "d1", "bản đầu");
    setPendingNote("u1", "d1", "nháp tab này", first.rev);
    writeNote("u1", "d1", "tab khác đã lưu");
    flushThenForgetPendingNotes();
    expect(readNote("u1", "d1").text).toBe("tab khác đã lưu");
    expect(readRecoveredDraft("u1", "d1")?.text).toBe("nháp tab này");
    expect(readRecoveredDraft("u2", "d1")).toBeNull();
    clearRecoveredDraft("u1", "d1");
    expect(readRecoveredDraft("u1", "d1")).toBeNull();
  });
});

describe("review of #234 delta 2 (Codex P1/P2)", () => {
  const conflictAtSessionEnd = (draft) => {
    const base = writeNote("u1", "d1", "bản gốc").rev;
    setPendingNote("u1", "d1", draft, base);
    writeNote("u1", "d1", "tab khác");
    return flushThenForgetPendingNotes();
  };

  it("a second refused session draft is added to the recovered one, never replacing it", () => {
    conflictAtSessionEnd("nháp A");
    conflictAtSessionEnd("nháp B");
    const kept = readRecoveredDraft("u1", "d1").text;
    expect(kept).toContain("nháp A");
    expect(kept).toContain("nháp B");
  });

  it("does not announce a loss when the refused draft was kept for recovery", () => {
    window.sessionStorage.clear();
    conflictAtSessionEnd("nháp A");
    expect(takeNotesLostNotice()).toBe(false);
  });
});

describe("F1 + F6 integration: appendToNote and another tab", () => {
  it("does not write a stale pending draft plus the summary over another tab's newer version", () => {
    const base = writeNote("u1", "d1", "bản gốc").rev;
    setPendingNote("u1", "d1", "nháp cũ của tab này", base);
    writeNote("u1", "d1", "tab khác đã lưu");
    expect(appendToNote("u1", "d1", "Tóm tắt")).toMatchObject({ ok: false, error: "conflict" });
    expect(readNote("u1", "d1").text).toBe("tab khác đã lưu");
  });
});
