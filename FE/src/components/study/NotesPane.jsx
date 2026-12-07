// V9.3 P5b — "Ghi chú" workspace mode: Notes Preview, browser only (owner brief C).
// One plain-text note per signed-in user and document, in this browser's localStorage.
// Nothing reaches the server. The pane stays mounted when hidden, so the typed text
// survives mode switches and Focus Mode; switching document saves the previous one first.
import { useCallback, useEffect, useRef, useState } from "react";
import { listDocuments } from "../../utils/studyApi";
import {
  NOTE_MAX, readNote, deleteNote,
  setPendingNote, clearPendingNote, resolveWorkspaceDocument, NOTE_WRITTEN_EVENT,
  writeNoteIfUnchanged, noteKey, readRecoveredDraft, clearRecoveredDraft, getPendingNote,
} from "../../utils/notesPreview";
import { readerNoteBlock } from "../../utils/readerNote";

const SAVE_DELAY_MS = 600;
const soVN = (n) => n.toLocaleString("vi-VN");
const gio = (iso) => new Date(iso).toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit", hour12: false });

export default function NotesPane({ active, userId, selectedSources = [], loadDocuments = listDocuments, handoff = null, onHandoffDone }) {
  // Every piece of per-account state carries the account it belongs to, and is only used while
  // that is still the signed-in account: a direct account switch renders nothing of the previous
  // account, not even for the first commit before the reload effect runs (V9.3 Task 6A).
  const [docsFor, setDocsFor] = useState({ userId: null, list: null });
  const [errorFor, setErrorFor] = useState(null);
  const [pickedFor, setPickedFor] = useState({ userId: null, id: "" });
  const docs = docsFor.userId === userId ? docsFor.list : null;
  const loadError = errorFor !== null && errorFor === userId;
  const pickedId = pickedFor.userId === userId ? pickedFor.id : "";
  const [text, setText] = useState("");
  const [status, setStatus] = useState({ kind: "idle" });
  const [confirming, setConfirming] = useState(false);
  const timer = useRef(null);
  const current = useRef({ userId: null, docId: null, text: "", dirty: false });
  // The identity the shown text was loaded for. The textarea only renders when it equals the
  // current props, and edits are keyed by it, never by props (#210 review P1).
  const [loaded, setLoaded] = useState({ userId: null, docId: null });
  const docsRequest = useRef(0);
  const deleteRef = useRef(null);
  const cancelRef = useRef(null);
  const returnFocus = useRef(false);
  // Nothing renders or loads until the mode is first opened (the pane is mounted hidden).
  const [opened, setOpened] = useState(false);

  const load = useCallback(() => {
    // One list per account; a response for an earlier request (another account) is dropped.
    const request = ++docsRequest.current;
    const owner = userId;
    setErrorFor(null);
    setDocsFor({ userId: owner, list: null });
    loadDocuments()
      .then((list) => { if (request === docsRequest.current) setDocsFor({ userId: owner, list: list || [] }); })
      .catch(() => { if (request === docsRequest.current) setErrorFor(owner); });
  }, [loadDocuments, userId]);
  useEffect(() => {
    if (active && !opened) setOpened(true);
  }, [active, opened]);
  useEffect(() => {
    if (!opened) return undefined;
    setPickedFor({ userId, id: "" });
    load();
    return () => { docsRequest.current += 1; };
  }, [opened, userId, load]);

  // V93-F2 (N7): a Reader passage for this account, staged until the user adds or discards it.
  // It is never saved on arrival; "Thêm vào ghi chú" is the explicit confirmation.
  const [settledNonce, setSettledNonce] = useState(null);
  const [stagedError, setStagedError] = useState("");
  const staged = handoff && handoff.userId === userId && handoff.nonce !== settledNonce ? handoff : null;
  const stagedDoc = staged ? docs?.find((d) => d.document_id === staged.documentId) || null : null;
  const pickedForHandoff = useRef(null);
  useEffect(() => {
    if (!staged || !stagedDoc || pickedForHandoff.current === staged.nonce) return;
    pickedForHandoff.current = staged.nonce;
    setStagedError("");
    setPickedFor({ userId, id: staged.documentId });
  }, [staged, stagedDoc, userId]);

  const resolved = docs ? resolveWorkspaceDocument(selectedSources, docs) : null;
  const docId = pickedId || resolved?.document?.document_id || "";
  const doc = docs?.find((d) => d.document_id === docId) || null;

  // V93-F6 (P9): another tab saving the same note. `conflict` holds the other tab's version until
  // the user picks; autosave is paused meanwhile, so neither text is lost or silently replaced.
  const [conflict, setConflict] = useState(null); // { text, savedAt }
  const [conflictMsg, setConflictMsg] = useState("");
  const [recovered, setRecovered] = useState(null); // { text, savedAt }
  useEffect(() => { if (!conflict) setConflictMsg(""); }, [conflict]);
  const conflictRef = useRef(null);
  conflictRef.current = conflict;

  const save = useCallback((uid, id, value) => {
    // Only over the version this tab last loaded or saved (`base`); otherwise it is a conflict.
    const r = writeNoteIfUnchanged(uid, id, value, current.current.base);
    if (r.ok) {
      current.current.base = r.rev;
      clearPendingNote(uid, id);
      setStatus({ kind: "saved", at: r.savedAt });
    } else if (r.error === "conflict") {
      setConfirming(false);
      setConflict(r.current);
    } else {
      setStatus({ kind: "error", error: r.error });
    }
    return r;
  }, []);

  const flushNow = useCallback(() => {
    clearTimeout(timer.current);
    timer.current = null;
    const c = current.current;
    if (!c.dirty || !c.userId || !c.docId || conflictRef.current) return;
    c.dirty = !save(c.userId, c.docId, c.text).ok;
  }, [save]);
  const flushNowRef = useRef(null);
  flushNowRef.current = flushNow;

  // Load this user's note for this document; on the way out (document switch, account
  // switch, unmount at logout) write the previous one first.
  useEffect(() => {
    const r = readNote(userId, docId);
    setText(r.text);
    setConfirming(false);
    setStatus(r.error ? { kind: "error", error: "blocked" } : r.savedAt ? { kind: "saved", at: r.savedAt } : { kind: "idle" });
    current.current = { userId, docId, text: r.text, dirty: false, base: r.rev || null };
    setConflict(null);
    // #234 delta review P3: a draft left unsaved here (e.g. by a conflict) comes back to the editor
    // when the user returns, with the version it was typed over; the next save re-checks it.
    const draft = getPendingNote(userId, docId);
    if (draft && draft.text !== r.text) {
      setText(draft.text);
      current.current = { userId, docId, text: draft.text, dirty: true, base: draft.base ?? null };
      clearTimeout(timer.current);
      timer.current = setTimeout(() => flushNowRef.current?.(), SAVE_DELAY_MS);
    }
    // #234 review (Codex P2): a draft an earlier session could not save over another tab's version.
    setRecovered(readRecoveredDraft(userId, docId));
    setLoaded({ userId, docId });
    return () => flushNow();
  }, [userId, docId, flushNow]);

  // V93-F1: a note written elsewhere in this tab (Summary's "Lưu vào ghi chú", which first writes
  // any pending draft of ours) replaces the copy held here, so the timer never saves the old text.
  useEffect(() => {
    const onWritten = (e) => {
      const c = current.current;
      if (e.detail?.userId !== c.userId || e.detail?.documentId !== c.docId) return;
      clearTimeout(timer.current);
      timer.current = null;
      const r = readNote(c.userId, c.docId);
      setText(r.text);
      current.current = { ...c, text: r.text, dirty: false, base: r.rev || null }; // V93-F6: new version
      setStatus(r.savedAt ? { kind: "saved", at: r.savedAt } : { kind: "idle" });
    };
    window.addEventListener(NOTE_WRITTEN_EVENT, onWritten);
    return () => window.removeEventListener(NOTE_WRITTEN_EVENT, onWritten);
  }, []);

  // Another tab wrote this user's note for this document (other keys are ignored): with nothing
  // unsaved here, show its text; with unsaved typing here, keep both until the user picks.
  useEffect(() => {
    const onStorage = (e) => {
      const c = current.current;
      if (!c.userId || !c.docId || e.key !== noteKey(c.userId, c.docId)) return;
      let theirs = { text: "", savedAt: null, rev: null };
      try { const v = e.newValue ? JSON.parse(e.newValue) : null; if (v) theirs = { text: String(v.text ?? ""), savedAt: v.savedAt || null, rev: v.rev || v.savedAt || null }; } catch { /* unreadable: treat as empty */ }
      if (c.dirty || conflictRef.current) { setConfirming(false); setConflict(theirs); return; }
      setText(theirs.text);
      current.current = { ...c, text: theirs.text, base: theirs.rev };
      setStatus(theirs.savedAt ? { kind: "saved", at: theirs.savedAt } : { kind: "idle" });
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, []);

  const settleRecovered = (add) => {
    const c = current.current;
    if (add && recovered) {
      const next = c.text ? `${c.text}\n\n— Bản nháp chưa lưu được ở phiên trước —\n${recovered.text}` : recovered.text;
      if (next.length > NOTE_MAX) { setStatus({ kind: "error", error: "too_long" }); return; }
      setText(next);
      current.current = { ...c, text: next, dirty: true };
      if (!save(c.userId, c.docId, next).ok) return;
      current.current.dirty = false;
    }
    clearRecoveredDraft(c.userId, c.docId);
    setRecovered(null);
  };

  const resolveConflict = (choice) => {
    const c = current.current;
    const theirs = conflictRef.current;
    if (!theirs) return;
    clearTimeout(timer.current);
    timer.current = null;
    if (choice === "theirs") {
      // Integration review (Codex P2): the shown version may be stale (a third tab saved since, its
      // event not yet delivered). Re-read storage: a newer one becomes the conflict instead.
      const now = readNote(c.userId, c.docId);
      if ((now.rev || null) !== (theirs.rev || null)) {
        setConflict({ text: now.text, savedAt: now.savedAt, rev: now.rev });
        setConflictMsg("Tab khác vừa lưu một bản mới hơn. Xem lại rồi chọn lần nữa.");
        return;
      }
      setText(theirs.text);
      current.current = { ...c, text: theirs.text, dirty: false, base: theirs.rev };
      clearPendingNote(c.userId, c.docId);
      setStatus(theirs.savedAt ? { kind: "saved", at: theirs.savedAt } : { kind: "idle" });
      setConflict(null);
      return;
    }
    const next = choice === "both" ? `${c.text}\n\n— Bản đã lưu ở tab khác —\n${theirs.text}` : c.text;
    if (next.length > NOTE_MAX) { setConflictMsg(`Gộp cả hai sẽ vượt giới hạn ${soVN(NOTE_MAX)} ký tự. Chọn một bản, hoặc rút gọn rồi thử lại.`); return; }
    // The user chose explicitly over the version they were shown; a newer one saved since (a third
    // tab, a delayed event) becomes the new conflict instead of being overwritten (#234 review P1).
    const r = writeNoteIfUnchanged(c.userId, c.docId, next, theirs.rev);
    if (!r.ok && r.error === "conflict") { setConflict(r.current); setConflictMsg("Tab khác vừa lưu một bản mới hơn. Xem lại rồi chọn lần nữa."); return; }
    if (!r.ok) { setStatus({ kind: "error", error: r.error }); return; }
    setText(next);
    current.current = { ...c, text: next, dirty: false, base: r.rev };
    clearPendingNote(c.userId, c.docId);
    setStatus({ kind: "saved", at: r.savedAt });
    setConflict(null);
  };

  const onChange = (e) => {
    const value = e.target.value;
    setText(value);
    current.current = { ...current.current, userId: loaded.userId, docId: loaded.docId, text: value, dirty: true };
    setPendingNote(loaded.userId, loaded.docId, value, current.current.base ?? null);
    clearTimeout(timer.current);
    timer.current = setTimeout(flushNow, SAVE_DELAY_MS);
  };

  const remove = () => {
    if (conflictRef.current) return; // never delete while another tab's version is unresolved
    clearTimeout(timer.current);
    const r = deleteNote(loaded.userId, loaded.docId);
    setConfirming(false);
    returnFocus.current = true;
    if (!r.ok) { setStatus({ kind: "error", error: r.error }); return; }
    setText("");
    current.current = { userId: loaded.userId, docId: loaded.docId, text: "", dirty: false };
    setStatus({ kind: "idle" });
  };
  const cancelDelete = () => { setConfirming(false); returnFocus.current = true; };

  const settleStaged = () => {
    setSettledNonce(staged.nonce);
    setStagedError("");
    onHandoffDone?.();
  };
  const addStaged = () => {
    const block = readerNoteBlock(staged);
    const next = text ? `${text}\n\n${block}` : block;
    if (next.length > NOTE_MAX) {
      setStagedError(`Thêm đoạn trích sẽ vượt giới hạn ${soVN(NOTE_MAX)} ký tự của một ghi chú, nên chưa thêm. Rút gọn ghi chú rồi thử lại.`);
      return;
    }
    clearTimeout(timer.current);
    timer.current = null;
    setText(next);
    // V93-F6 integration: keep the version this text was based on, so the save is checked, not refused.
    current.current = { ...current.current, userId: loaded.userId, docId: loaded.docId, text: next, dirty: true };
    setPendingNote(loaded.userId, loaded.docId, next, current.current.base ?? null);
    current.current.dirty = !save(loaded.userId, loaded.docId, next).ok;
    settleStaged();
  };
  // #210 review P3: focus goes into the confirmation (the safe choice) and back to the trigger.
  useEffect(() => {
    if (confirming) cancelRef.current?.focus();
    else if (returnFocus.current) { returnFocus.current = false; deleteRef.current?.focus(); }
  }, [confirming]);

  if (!opened) return null;

  return (
    <section className="notes-pane flex-1 min-h-0 overflow-y-auto" aria-labelledby="notes-pane-title">
      <div className="mx-auto w-full max-w-[940px] px-4 py-5 flex flex-col gap-4">
        <header className="flex flex-wrap items-center gap-2">
          <h2 id="notes-pane-title" className="text-title font-semibold text-text-primary">Ghi chú</h2>
          <span className="notes-pane__badge rounded-full border border-border px-2.5 py-0.5 text-caption text-text-secondary">
            Bản xem trước · chỉ lưu trên trình duyệt này
          </span>
        </header>
        <p className="text-small text-text-secondary max-w-[72ch]">
          Ghi chú không đồng bộ sang tài khoản, thiết bị hay trình duyệt khác. Xoá dữ liệu trình duyệt
          hoặc dùng cửa sổ ẩn danh sẽ làm mất ghi chú. Ghi chú lưu dạng văn bản thường: ai dùng chung hồ sơ
          trình duyệt này đều đọc được.
        </p>

        {!userId ? (
          <p className="text-small text-text-primary">Đăng nhập để ghi chú.</p>
        ) : loadError ? (
          <div role="alert" className="flex items-center gap-3 text-small">
            <span>Không tải được danh sách tài liệu.</span>
            <button type="button" className="notes-pane__btn" onClick={load}>Thử lại</button>
          </div>
        ) : docs === null ? (
          <p className="text-small text-text-secondary">Đang tải tài liệu để ghi chú…</p>
        ) : docs.length === 0 ? (
          <p className="text-small text-text-primary">Chưa có tài liệu nào để ghi chú. Tải tài liệu lên trong Thư viện.</p>
        ) : (
          <>
            <div className="flex flex-col gap-1.5">
              <label htmlFor="notes-pane-document" className="text-small font-medium text-text-primary">Tài liệu</label>
              <select id="notes-pane-document" className="notes-pane__select" value={docId}
                onChange={(e) => setPickedFor({ userId, id: e.target.value })}>
                <option value="">Chọn tài liệu…</option>
                {docs.map((d) => <option key={d.document_id} value={d.document_id}>{d.title || d.filename || d.document_id}</option>)}
              </select>
              {!docId && resolved?.reason === "ambiguous" && (
                <p className="text-caption text-text-secondary">Có nhiều tài liệu cùng tên nguồn này. Chọn đúng tài liệu để ghi chú.</p>
              )}
            </div>

            {staged && (
              <div data-notes-staged="" role="region" aria-label="Đoạn trích chờ thêm vào ghi chú"
                className="notes-pane__staged flex flex-col gap-2 rounded-[8px] border border-border px-3 py-3 text-small">
                {!stagedDoc ? (
                  <p>Tài liệu của đoạn trích này không còn trong Thư viện, nên không thêm được vào ghi chú.</p>
                ) : (
                  <>
                    <p className="text-text-secondary">Đoạn trích từ Đọc tài liệu, chưa lưu. Xem lại rồi chọn thêm hoặc bỏ.</p>
                    <blockquote className="border-l-2 border-border pl-3 text-text-primary whitespace-pre-wrap">“{staged.text}”</blockquote>
                    <p className="text-caption text-text-secondary">— {staged.source}</p>
                    {docId !== staged.documentId && (
                      <p className="text-caption text-text-secondary">Đoạn trích thuộc “{stagedDoc.title || stagedDoc.document_id}”. Chọn lại tài liệu đó để thêm.</p>
                    )}
                  </>
                )}
                {stagedError && <p role="alert" className="notes-pane__alert">{stagedError}</p>}
                <div className="flex flex-wrap items-center gap-2">
                  {stagedDoc && docId === staged.documentId && loaded.userId === userId && loaded.docId === docId && (
                    <button type="button" className="notes-pane__btn" onClick={addStaged}>Thêm vào ghi chú</button>
                  )}
                  <button type="button" className="notes-pane__btn" onClick={settleStaged}>Bỏ đoạn trích</button>
                </div>
              </div>
            )}

            {doc && loaded.userId === userId && loaded.docId === docId && (
              <div className="flex flex-col gap-2">
                {recovered && (
                  <div data-notes-recovered="" role="region" aria-label="Bản nháp từ phiên trước" className="notes-pane__alert flex flex-col gap-2 text-small">
                    <p>Phiên trước có bản nháp chưa lưu được vì tab khác đã lưu bản mới hơn. Bản nháp vẫn còn ở đây:</p>
                    <blockquote className="whitespace-pre-wrap border-l-2 border-border pl-3 max-h-40 overflow-y-auto">{recovered.text || "(trống)"}</blockquote>
                    <div className="flex flex-wrap gap-2">
                      <button type="button" className="notes-pane__btn" onClick={() => settleRecovered(true)}>Thêm bản nháp vào ghi chú</button>
                      <button type="button" className="notes-pane__btn" onClick={() => settleRecovered(false)}>Bỏ bản nháp</button>
                    </div>
                  </div>
                )}
                {conflict && (
                  <div data-notes-conflict="" role="region" aria-label="Ghi chú bị sửa ở tab khác"
                    className="notes-pane__alert flex flex-col gap-2 text-small">
                    <p role="alert">Tab khác vừa lưu ghi chú này, trong khi tab này còn thay đổi chưa lưu. Chưa bản nào bị ghi đè: chọn bản giữ lại.</p>
                    <div>
                      <p className="text-caption text-text-secondary mb-1">Bản đã lưu ở tab khác</p>
                      <blockquote className="whitespace-pre-wrap border-l-2 border-border pl-3 max-h-40 overflow-y-auto">{conflict.text || "(trống)"}</blockquote>
                    </div>
                    <p className="text-caption text-text-secondary">Bản của tab này là nội dung đang có trong ô bên dưới.</p>
                    {conflictMsg && <p role="alert">{conflictMsg}</p>}
                    <div className="flex flex-wrap gap-2">
                      <button type="button" className="notes-pane__btn" onClick={() => resolveConflict("mine")}>Giữ bản của tab này</button>
                      <button type="button" className="notes-pane__btn" onClick={() => resolveConflict("theirs")}>Dùng bản của tab khác</button>
                      <button type="button" className="notes-pane__btn" onClick={() => resolveConflict("both")}>Giữ cả hai</button>
                    </div>
                  </div>
                )}
                <textarea
                  className="notes-pane__text"
                  aria-label={`Ghi chú cho ${doc.title || doc.document_id}`}
                  aria-describedby="notes-pane-count notes-pane-status"
                  value={text}
                  onChange={onChange}
                  onBlur={flushNow}
                  maxLength={NOTE_MAX}
                  rows={14}
                  placeholder="Viết ghi chú cho tài liệu này…"
                />
                <div className="flex flex-wrap items-center justify-between gap-2 text-caption text-text-secondary">
                  <span id="notes-pane-count">
                    {soVN(text.length)}/{soVN(NOTE_MAX)} ký tự
                    {text.length >= NOTE_MAX && " · Đã đến giới hạn của một ghi chú."}
                  </span>
                  <span id="notes-pane-status" aria-live="polite">
                    {status.kind === "saved" && `Đã lưu trên trình duyệt này lúc ${gio(status.at)}`}
                  </span>
                </div>
                {status.kind === "error" && (
                  <div role="alert" className="notes-pane__alert flex flex-wrap items-center gap-3 text-small">
                    <span>Chưa lưu được: trình duyệt đang chặn lưu cục bộ. Ghi chú vẫn còn trong tab này, hãy sao chép lại nếu cần.</span>
                    <button type="button" className="notes-pane__btn" onClick={() => {
                      current.current.dirty = !save(userId, docId, current.current.text).ok;
                    }}>Thử lưu lại</button>
                  </div>
                )}
                <div className="flex flex-wrap items-center gap-2">
                  {!confirming ? (
                    <button type="button" ref={deleteRef} className="notes-pane__btn" disabled={Boolean(conflict)} onClick={() => setConfirming(true)}>Xoá ghi chú trên trình duyệt này</button>
                  ) : (
                    <div role="group" aria-label="Xác nhận xoá ghi chú" className="flex flex-wrap items-center gap-2 text-small"
                      onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); cancelDelete(); } }}>
                      <span>Xoá hẳn ghi chú của tài liệu này trên trình duyệt này? Không khôi phục được.</span>
                      <button type="button" className="notes-pane__btn notes-pane__btn--danger" onClick={remove}>Xoá</button>
                      <button type="button" ref={cancelRef} className="notes-pane__btn" onClick={cancelDelete}>Huỷ</button>
                    </div>
                  )}
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </section>
  );
}
