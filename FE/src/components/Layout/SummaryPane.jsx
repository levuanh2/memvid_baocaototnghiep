// Summary — Workspace mode content (Workspace architecture, approved audit
// point 3). Same content SummaryModal used to render, minus the `Modal`
// dialog wrapper: rendered directly inside WorkspaceContainer's central
// region now, not portaled as a focus-trapped overlay. Summary GENERATION
// logic (SidebarRight's job/poller) is untouched — this component only ever
// displays a finished record, exactly as SummaryModal did.
import { useEffect, useRef, useState } from "react";
import { MdProse } from "../ui/Markdown";
import { Icon } from "../ui/Icon";
import { normalizeSummaryRecord } from "../../utils/summaryJob";
import { useStudyContext } from "../../study/useStudyContext";
import { listDocuments } from "../../utils/studyApi";
import { appendToNote, noteCandidates, NOTE_MAX } from "../../utils/notesPreview";
import { summaryToText, summaryFileName, downloadSummaryTxt } from "../../utils/summaryExport";
import OperationUsage from "./OperationUsage";

const CHIP_CAP = 6;

const LENGTH_LABELS = { short: "Ngắn", medium: "Vừa", detailed: "Chi tiết" };

// Danh sách bullet có tiêu đề — dùng cho các block study; rỗng → không render.
function StudyList({ title, items }) {
  if (!Array.isArray(items) || items.length === 0) return null;
  return (
    <div className="mb-3">
      <div className="text-small font-semibold text-text-primary mb-1.5">{title}</div>
      <ul className="pl-5 list-disc marker:text-slate text-body text-text-primary">
        {items.map((it, i) => <li key={i} className="mb-1">{String(it)}</li>)}
      </ul>
    </div>
  );
}

const docName = (d) => d?.title || d?.filename || d?.document_id || "tài liệu";
const SAVE_ERRORS = {
  blocked: "Chưa lưu được: trình duyệt đang chặn lưu cục bộ.",
  no_user: "Đăng nhập để lưu vào ghi chú.",
  // V93-F6 integration: another tab saved this note over the draft typed here.
  conflict: "Ghi chú này vừa được sửa ở tab khác. Mở chế độ Ghi chú để chọn bản giữ lại, rồi thử lại.",
};

// V93-F1 (N6): copy, save to the document's note, TXT. Client-side only; the document list is
// the same read NotesPane makes. Saving appends to that user's note for that document and never
// replaces it; when the summary's source matches more than one document the user picks one.
function SummaryActions({ rec, userId, loadDocuments }) {
  const [message, setMessage] = useState(null); // { text, error }
  const [choice, setChoice] = useState(null); // { userId, summaryId, docs, picked }
  const [busy, setBusy] = useState(false);
  // A save belongs to the account and summary it started for; anything else drops its result.
  const scope = useRef({ userId, id: rec.id });
  scope.current = { userId, id: rec.id };
  useEffect(() => { setMessage(null); setChoice(null); setBusy(false); }, [userId, rec.id]);
  // #229 review (Codex P2): a picker belongs to the summary and account it was opened for; until the
  // effect above clears it, a mismatched one is neither shown nor usable.
  const openChoice = choice && choice.userId === userId && choice.summaryId === rec.id ? choice : null;
  const saveButtonRef = useRef(null);
  const pickerRef = useRef(null);
  const [focusTarget, setFocusTarget] = useState(null); // "picker" | "save"
  useEffect(() => {
    if (focusTarget === "picker") pickerRef.current?.focus();
    else if (focusTarget === "save") saveButtonRef.current?.focus();
    if (focusTarget) setFocusTarget(null);
  }, [focusTarget]);
  const closeChoice = () => { setChoice(null); setFocusTarget("save"); };

  const say = (text, error = false) => setMessage({ text, error });

  const copy = async () => {
    const owner = userId;
    const summaryId = rec.id;
    let ok = true;
    try {
      if (!navigator.clipboard?.writeText) throw new Error("no clipboard");
      await navigator.clipboard.writeText(summaryToText(rec));
    } catch {
      ok = false;
    }
    if (scope.current.userId !== owner || scope.current.id !== summaryId) return;
    if (ok) say("Đã sao chép tóm tắt.");
    else say("Chưa sao chép được: trình duyệt không cho truy cập bộ nhớ tạm. Dùng Tải TXT để lấy nội dung.", true);
  };

  const download = () => {
    try {
      downloadSummaryTxt(rec);
      say(`Đã tạo tệp ${summaryFileName(rec)}.`);
    } catch {
      say("Chưa tạo được tệp TXT.", true);
    }
  };

  const saveTo = (owner, summaryId, doc) => {
    if (scope.current.userId !== owner || scope.current.id !== summaryId) return;
    const stamp = new Date().toLocaleString("vi-VN", { hour12: false });
    const r = appendToNote(owner, doc.document_id, `[Tóm tắt thêm lúc ${stamp}]\n${summaryToText(rec)}`);
    setChoice(null);
    if (r.ok) say(`Đã thêm tóm tắt vào cuối ghi chú của “${docName(doc)}” trên trình duyệt này.`);
    else if (r.error === "too_long") say(`Ghi chú của “${docName(doc)}” sẽ vượt giới hạn ${NOTE_MAX.toLocaleString("vi-VN")} ký tự, nên chưa lưu. Rút gọn ghi chú trong chế độ Ghi chú rồi thử lại.`, true);
    else say(SAVE_ERRORS[r.error] || SAVE_ERRORS.blocked, true);
  };

  const startSave = async () => {
    const owner = userId;
    const summaryId = rec.id;
    setMessage(null);
    setBusy(true);
    let docs;
    try {
      docs = await loadDocuments();
    } catch {
      if (scope.current.userId === owner && scope.current.id === summaryId) {
        setBusy(false);
        say("Không tải được danh sách tài liệu, nên chưa lưu. Thử lại.", true);
      }
      return;
    }
    if (scope.current.userId !== owner || scope.current.id !== summaryId) return;
    setBusy(false);
    const candidates = noteCandidates(rec.sources, docs);
    if (candidates.length === 1) saveTo(owner, summaryId, candidates[0]);
    else if (candidates.length > 1) { setChoice({ userId: owner, summaryId, docs: candidates, picked: "" }); setFocusTarget("picker"); }
    else say("Không tìm thấy tài liệu của bản tóm tắt này trong Thư viện, nên chưa lưu.", true);
  };

  const picked = openChoice?.docs.find((d) => d.document_id === openChoice.picked) || null;

  return (
    <div className="summary-actions mb-4 flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Thao tác với tóm tắt">
        <button type="button" className="notes-pane__btn inline-flex items-center gap-1.5" onClick={copy}>
          <Icon name="Copy" size={14} />Sao chép
        </button>
        <button type="button" ref={saveButtonRef} className="notes-pane__btn inline-flex items-center gap-1.5" onClick={startSave}
          disabled={!userId || busy || Boolean(openChoice)} aria-busy={busy || undefined}
          title={userId ? undefined : "Đăng nhập để lưu vào ghi chú"}>
          <Icon name="Pencil" size={14} />Lưu vào ghi chú
        </button>
        <button type="button" className="notes-pane__btn inline-flex items-center gap-1.5" onClick={download}>
          <Icon name="Download" size={14} />Tải TXT
        </button>
      </div>
      {openChoice && (
        <div className="flex flex-wrap items-center gap-2 text-small" role="group" aria-label="Chọn tài liệu nhận ghi chú"
          onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); closeChoice(); } }}>
          <span>Nguồn này khớp nhiều tài liệu. Thêm vào ghi chú của:</span>
          <select ref={pickerRef} aria-label="Tài liệu nhận ghi chú" className="notes-pane__select max-w-full min-w-0" value={openChoice.picked}
            onChange={(e) => setChoice({ ...openChoice, picked: e.target.value })}>
            <option value="">Chọn tài liệu…</option>
            {openChoice.docs.map((d) => <option key={d.document_id} value={d.document_id}>{docName(d)}</option>)}
          </select>
          <button type="button" className="notes-pane__btn" disabled={!picked} onClick={() => { saveTo(openChoice.userId, openChoice.summaryId, picked); setFocusTarget("save"); }}>Lưu</button>
          <button type="button" className="notes-pane__btn" onClick={closeChoice}>Huỷ</button>
        </div>
      )}
      <p data-summary-action-status="" role={message?.error ? "alert" : "status"}
        className={`text-small ${message?.error ? "notes-pane__alert" : "text-text-secondary"}`}
        hidden={!message}>
        {message?.text || ""}
      </p>
    </div>
  );
}

export default function SummaryPane({ data, onContextChange, toolbarExtra = null, noteUserId = null, loadDocuments = listDocuments }) {
  // Study Context (Phase 4A.2) — cùng khoá STEM mà StudyMapView dùng. `rec.sources`
  // là mảng vì API hỗ trợ tóm tắt nhiều nguồn, nhưng luồng dùng thật của app luôn
  // đúng một tài liệu mỗi lượt mở — lấy phần tử đầu là đủ.
  const { selectDocument, selectSummary, selectEntity, selectedSummary } = useStudyContext();

  const rec = normalizeSummaryRecord(data);

  useEffect(() => {
    selectDocument(rec?.sources?.[0] || null, { source: "summary" });
  }, [rec?.sources, selectDocument]);

  if (!rec) {
    return (
      <div className="h-full flex items-center justify-center text-center px-6">
        <div>
          <Icon name="ScrollText" size={26} className="mx-auto mb-2.5 opacity-50 text-text-muted" />
          <p className="text-small text-text-secondary">Chưa có tóm tắt nào được mở.</p>
        </div>
      </div>
    );
  }

  const degraded = Boolean(rec.generator?.degraded);
  const missing = Array.isArray(rec.generator?.missing) ? rec.generator.missing : [];
  const lengthLabel = LENGTH_LABELS[rec.lengthMode];

  const openEvidence = (section) => onContextChange?.({ sectionId: section.id });

  return (
    <div className="relative h-full overflow-y-auto">
      <div className="artifact-toolbar sticky top-0 z-10">
        <Icon name="ScrollText" size={16} className="artifact-toolbar__icon" />
        <div className="artifact-toolbar__identity">
          <strong>{rec.title || "Tóm tắt tài liệu"}</strong>
          {(rec.sources?.length || lengthLabel) && (
            <small>
              {[rec.sources?.length
                  ? (rec.sources.length <= 4 ? rec.sources.join(" · ") : `${rec.sources.length} tài liệu`)
                  : null,
                lengthLabel ? `độ dài: ${lengthLabel}` : null]
                .filter(Boolean).join(" · ")}
            </small>
          )}
        </div>
        <OperationUsage usage={rec.usage} className="artifact-toolbar__usage" />
        {toolbarExtra}
      </div>

      <div className="p-5 max-w-[840px] mx-auto">
        <SummaryActions rec={rec} userId={noteUserId} loadDocuments={loadDocuments} />
        {degraded && (
          <div className="mb-4 rounded-[7px] border px-3 py-2.5 text-small"
            style={{ borderColor: "var(--warn)", background: "color-mix(in srgb, var(--warn) 8%, transparent)", color: "var(--text-secondary)" }}>
            <Icon name="TriangleAlert" size={13} className="inline-block mr-1.5 align-[-2px]" />
            Một số phần chưa tóm tắt được{missing.length ? `: ${missing.join(", ")}` : "."} Bạn có thể tạo lại để thử lần nữa.
          </div>
        )}

        {rec.sections.length > 0 ? (
          <>
            {rec.overview && (
              <>
                <div className="font-mono text-metadata uppercase text-text-muted mb-2">Tổng quan</div>
                <div className="surface-card font-display mb-4">
                  <MdProse text={rec.overview} dropCap />
                </div>
              </>
            )}

            <div className="font-mono text-metadata uppercase text-text-muted mb-2">Theo mục</div>
            <div className="flex flex-col gap-3">
              {rec.sections.map((s) => {
                const refs = Array.isArray(s.chunk_refs) ? s.chunk_refs : [];
                const daChon = selectedSummary === s.id;
                return (
                  <section key={s.id} className="surface-card font-display"
                           style={daChon ? { borderColor: "var(--accent)" } : undefined}>
                    <h3 className="mb-2">
                      <button type="button" onClick={() => { selectSummary(s.id, { source: "summary" }); onContextChange?.({ sectionId: s.id }); }}
                              className="font-display text-title font-semibold text-left"
                              style={{ color: daChon ? "var(--accent)" : "var(--text-primary)" }}>
                        {s.title}
                      </button>
                    </h3>
                    {/* M2.5 (Provenance Adoption) — deterministic per-section
                        source (source_stems, BE/services/provenance.py).
                        Absent means unresolved — render nothing, no
                        "Unknown document" filler, no fallback to the
                        summary's whole-record `rec.sources`. */}
                    {s.sourceStems?.length > 0 && (
                      <p className="text-caption text-text-muted mb-1.5">
                        Nguồn: {s.sourceStems.join(" · ")}
                      </p>
                    )}
                    {s.summary
                      ? <MdProse text={s.summary} />
                      : <p className="text-small italic text-text-muted">Mục này chưa tóm tắt được.</p>}
                    {Array.isArray(s.key_points) && s.key_points.length > 0 && (
                      <ul className="pl-5 mt-2.5 list-disc marker:text-slate text-body text-text-primary">
                        {s.key_points.map((p, i) => <li key={i} className="mb-1">{p}</li>)}
                      </ul>
                    )}
                    {refs.length > 0 && (
                      <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                        {refs.slice(0, CHIP_CAP).map((r) => (
                          <button
                            key={r}
                            onClick={() => openEvidence(s)}
                            className="cite-chip !text-caption"
                            title={`Xem bằng chứng: đoạn ${r}`}
                          >
                            đoạn {r}
                          </button>
                        ))}
                        {refs.length > CHIP_CAP && (
                          <button onClick={() => openEvidence(s)} className="text-caption text-text-muted hover:text-accent underline">
                            +{refs.length - CHIP_CAP} đoạn
                          </button>
                        )}
                      </div>
                    )}
                  </section>
                );
              })}
            </div>

            {rec.entities.length > 0 && (
              <div className="mt-4">
                <div className="font-mono text-metadata uppercase text-text-muted mb-2">Khái niệm then chốt</div>
                <div className="flex flex-wrap gap-1.5">
                  {rec.entities.map((e, i) => (
                    <button key={i} type="button" onClick={() => selectEntity(e, { source: "summary" })}
                            className="pill-tab !px-2.5 !py-1">{e}</button>
                  ))}
                </div>
              </div>
            )}

            {rec.mode === "study" && rec.study && (
              <div className="mt-5 border-t pt-4" style={{ borderColor: "var(--border-color)" }}>
                <div className="font-mono text-metadata uppercase text-text-muted mb-3">Ôn tập</div>
                <StudyList title="Khái niệm then chốt" items={rec.study.key_concepts} />
                <StudyList title="Định nghĩa" items={rec.study.definitions} />
                <StudyList title="Công thức" items={rec.study.formulas} />
                <StudyList title="Ví dụ" items={rec.study.examples} />
                <StudyList title="Lỗi thường gặp" items={rec.study.common_mistakes} />

                {Array.isArray(rec.study.self_check) && rec.study.self_check.length > 0 && (
                  <div className="mb-3">
                    <div className="text-small font-semibold text-text-primary mb-1.5">Tự kiểm tra</div>
                    <ol className="pl-5 list-decimal marker:text-slate text-body text-text-primary">
                      {rec.study.self_check.map((q, i) => (
                        <li key={i} className="mb-1">
                          {typeof q === "string" ? q : q?.q}
                          {q?.a_hint ? <span className="text-text-muted"> — gợi ý: {q.a_hint}</span> : null}
                        </li>
                      ))}
                    </ol>
                  </div>
                )}

                {Array.isArray(rec.study.recommended_review) && rec.study.recommended_review.length > 0 && (
                  <div>
                    <div className="text-small font-semibold text-text-primary mb-1.5">Nên ôn lại</div>
                    <ul className="flex flex-col gap-1.5">
                      {rec.study.recommended_review.map((r, i) => (
                        <li key={i} className="text-small text-text-secondary">
                          <span className="text-text-primary">{r?.title || r?.section_title || "Mục"}</span>
                          {r?.page != null ? <span className="text-text-muted"> · trang {r.page}</span> : null}
                          {r?.reason ? <span className="text-text-muted"> — {r.reason}</span> : null}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}
          </>
        ) : (
          <>
            <div className="font-mono text-metadata uppercase text-text-muted mb-2">Bản tóm tắt</div>
            <div className="surface-card font-display">
              <MdProse text={rec.legacyMd || "Không có tóm tắt."} />
            </div>
          </>
        )}
      </div>

    </div>
  );
}
