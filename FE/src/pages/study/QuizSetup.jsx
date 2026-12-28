import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import StudyShell from "../../components/study/StudyShell";
import { SkeletonBar } from "../../components/study/StudySkeleton";
import {
  DifficultyControl,
  QuestionBuilderSummary,
  QuestionCountControl,
  QuestionTypeControl,
} from "../../components/study/QuestionBuilder";
import { Icon } from "../../components/ui/Icon";
import Spinner from "../../components/ui/Spinner";
import { useStudyJob } from "../../hooks/useStudyJob";
import {
  generateQuiz,
  getDocument,
  getStudyMap,
  listDocuments,
  listSections,
  moTaLoi,
} from "../../utils/studyApi";
import { laKhongTimThay } from "../../utils/khongTimThay";
import "./quizSetup.css";

// V7 (owner, 2026-12-07): one heading for the whole practice setup, as in the reference.
const V7_HEADING = {
  eyebrow: "Tự kiểm tra để hiểu sâu hơn",
  title: "Một vòng luyện tập vừa sức",
  crumb: "Luyện tập",
  subtitle: "Chọn tài liệu, tự trả lời rồi đọc giải thích cho từng câu.",
};

export default function QuizSetup() {
  const [params] = useSearchParams();
  return <QuizForm key={params.toString()} documentId={params.get("document") || ""}
    mapId={params.get("map")} nodeId={params.get("node")} />;
}

function QuizForm({ documentId, mapId, nodeId }) {
  const navigate = useNavigate();
  const fromMap = mapId !== null || nodeId !== null;
  const [topic, setTopic] = useState("");

  const [doc, setDoc] = useState(null);
  const [documents, setDocuments] = useState([]);
  const [sections, setSections] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  // V93-F5 (P2): the chosen document is not this user's (403) or gone (404).
  const [khongTimThay, setKhongTimThay] = useState(false);

  const [count, setCount] = useState(10);
  const [difficulty, setDifficulty] = useState("mixed");
  const [types, setTypes] = useState(["multiple_choice", "true_false"]);
  const [sectionIds, setSectionIds] = useState([]);
  const [submitError, setSubmitError] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  // A ref, not just the `submitting` state: two rapid clicks in the same
  // tick both dispatch onSubmit before React's first setSubmitting(true)
  // commits, so a state-only guard lets both through (see GuidedMindmapDialog
  // .jsx's submitStartedRef for the same fix). The ref mutates synchronously.
  const submittingRef = useRef(false);

  const job = useStudyJob({
    onDone: (result) => {
      if (!result?.quiz_id) return;
      // Kiểm chất lượng loại bớt câu là chuyện thường, nhưng "xin 5 nhận 3" mà không nói
      // gì thì người dùng tưởng hệ thống hỏng. BE đã trả `rejected_count`; mang nó sang
      // trang làm bài để nói ra đúng một lần.
      navigate(`/app/study/quiz/${result.quiz_id}`, {
        replace: true,
        state: {
          asked: count,
          kept: result.question_count,
          rejected: result.rejected_count ?? 0,
          // Nguyên nhân do BE ĐẾM từ log kiểm chất lượng, không phải câu đoán viết sẵn
          // ở giao diện.
          reason: result.rejected_reason || "",
        },
      });
    },
  });

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    setKhongTimThay(false);
    try {
      if (!documentId) {
        setDocuments(await listDocuments());
      } else {
        const [d, s, map] = await Promise.all([
          getDocument(documentId), fromMap ? [] : listSections(documentId),
          mapId && nodeId ? getStudyMap(mapId) : null,
        ]);
        if (fromMap) {
          const node = map?.nodes?.find((n) => n.node_id === nodeId);
          if (!node?.chunk_ids?.length || !node.title || map.document_id !== documentId || map.map_id !== mapId) {
            setError("Không tìm thấy đoạn nguồn của nút trong tài liệu này.");
            return;
          }
          setTopic(node.title);
        }
        setDoc(d);
        setSections(s);
      }
    } catch (e) {
      setKhongTimThay(laKhongTimThay(e));
      setError(moTaLoi(e, "Không tải được tài liệu."));
    } finally {
      setLoading(false);
    }
  }, [documentId, fromMap, mapId, nodeId]);

  useEffect(() => { load(); }, [load]);

  const toggleSection = (id) =>
    setSectionIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));

  const scopeLabel = useMemo(
    () => topic || (sectionIds.length ? `${sectionIds.length} mục đã chọn` : "Toàn bộ tài liệu"),
    [sectionIds, topic],
  );

  const onSubmit = async (e) => {
    e.preventDefault();
    setSubmitError(null);
    if (!types.length) return setSubmitError("Chọn ít nhất một dạng câu hỏi.");
    // Giữa lúc bấm và lúc 202 về, form không đổi gì — nên bấm thêm là phản xạ đúng của
    // người dùng, và mỗi lần bấm là một job LLM nữa. Máy chỉ có 1 slot: job thừa xếp
    // hàng rồi chết với "LLM busy", kể cả khi quiz thật đã ra xong. Cờ đặt TRƯỚC await,
    // và trên REF (không chỉ state): hai click liên tiếp trong cùng một tick đều đọc
    // `submitting` cũ trước khi setSubmitting(true) đầu tiên kịp commit.
    if (submittingRef.current) return;
    submittingRef.current = true;
    setSubmitting(true);
    try {
      const body = await generateQuiz({
        document_id: documentId,
        question_count: count,
        difficulty,
        question_types: types,
        scope: fromMap ? { map_id: mapId, node_id: nodeId } : { section_ids: sectionIds },
      });
      if (body?.job_id) job.start(body.job_id);
      // Không có nhánh này thì nút hết quay và TUYỆT ĐỐI không có gì xảy ra: người dùng
      // bấm lại, và lần này có thể ra job thật — thành hai job cho một ý định.
      else setSubmitError("Máy chủ không trả về mã tiến trình nào. Thử lại.");
    } catch (err) {
      setSubmitError(moTaLoi(err, "Không tạo được quiz."));
    } finally {
      submittingRef.current = false;
      setSubmitting(false);
    }
  };

  // Chưa chọn tài liệu → cho chọn ngay tại đây thay vì đá về trang trước.
  if (!documentId) {
    return (
      <StudyShell {...V7_HEADING}
        loading={loading} skeleton={<QuizSetupSkeleton pickingDocument />} error={error} onRetry={load}>
        <QuizLayout doc={null}>
        {documents.length === 0 ? (
          // An empty list used to render nothing at all under the subtitle.
          <div className="surface-card max-w-[560px]" role="status">
            <p className="text-body text-text-primary">Chưa có tài liệu nào để ra đề.</p>
            <p className="mt-1 text-small text-text-secondary">Tải một tài liệu lên ở Thư viện; khi xử lý xong, nó sẽ có ở đây.</p>
            <button type="button" className="btn-secondary text-small inline-flex items-center gap-1.5 mt-4 min-h-[44px]"
              onClick={() => navigate("/app/study")}>
              <Icon name="ArrowLeft" size={14} aria-hidden="true" /> Về Thư viện
            </button>
          </div>
        ) : (
          <div className="qz-docs" role="group" aria-label="Chọn tài liệu để ra đề">
            {documents.map((d) => {
              // A document still being processed, or whose processing failed, has no passages to
              // write questions from; it used to be offered like any other and failed later.
              const ly_do = trangThaiChonDe(d);
              return (
                <button key={d.document_id} type="button"
                  className="qz-doc text-left flex items-center gap-3 disabled:cursor-not-allowed"
                  disabled={Boolean(ly_do)}
                  aria-describedby={ly_do ? `quiz-doc-${d.document_id}` : undefined}
                  onClick={() => navigate(`/app/study/quiz/new?document=${encodeURIComponent(d.document_id)}`)}>
                  <Icon name="FileText" size={17} className="text-text-muted" aria-hidden="true" />
                  <span className="min-w-0 flex-1">
                    <span className={`block font-display text-body-lg font-semibold truncate ${ly_do ? "text-text-secondary" : "text-text-primary"}`}>
                      {d.title}
                    </span>
                    {ly_do && <span id={`quiz-doc-${d.document_id}`} className="block text-small text-text-secondary mt-0.5">{ly_do}</span>}
                  </span>
                  {!ly_do && <Icon name="ArrowRight" size={15} className="text-text-muted" aria-hidden="true" />}
                </button>
              );
            })}
          </div>
        )}
        </QuizLayout>
      </StudyShell>
    );
  }

  return (
    <StudyShell
      {...V7_HEADING}
      loading={loading}
      skeleton={<QuizSetupSkeleton />}
      error={error}
      notFound={khongTimThay && Boolean(error)}
      onRetry={load}
    >
      <QuizLayout doc={doc} onDoiTaiLieu={() => navigate("/app/study/quiz/new")}>
      {job.jobId ? (
        <JobProgress job={job} />
      ) : (
        <form onSubmit={onSubmit} className="flex flex-col gap-6">
          <Field label="Số câu">
            <QuestionCountControl value={count} onChange={setCount} />
          </Field>

          <Field label="Độ khó">
            <DifficultyControl value={difficulty} onChange={setDifficulty} />
          </Field>

          <Field label="Dạng câu hỏi" hint="Trả lời ngắn được chấm bằng AI nên mất thêm ít phút.">
            <QuestionTypeControl value={types} onChange={setTypes} />
          </Field>

          {sections.length > 0 && (
            <Field label="Phạm vi" hint={scopeLabel}>
              <div className="flex flex-col gap-1 max-h-[240px] overflow-y-auto pr-1">
                {sections.map((s) => (
                  <button key={s.section_id} type="button"
                    className={`text-left rounded-[6px] px-3 py-2 text-body transition-all border ${
                      sectionIds.includes(s.section_id)
                        ? "border-accent text-accent"
                        : "border-transparent text-text-secondary hover:text-text-primary"
                    }`}
                    style={{ paddingLeft: `${12 + (s.level - 1) * 14}px` }}
                    onClick={() => toggleSection(s.section_id)}>
                    {s.title}
                  </button>
                ))}
              </div>
              {sectionIds.length > 0 && (
                <button type="button" className="text-small text-text-muted hover:text-accent mt-1"
                  onClick={() => setSectionIds([])}>Bỏ chọn, ra đề toàn tài liệu</button>
              )}
            </Field>
          )}

          <QuestionBuilderSummary count={count} difficulty={difficulty} types={types} scopeLabel={scopeLabel} />

          {submitError && (
            <div className="text-small flex items-center gap-1.5" style={{ color: "var(--err)" }}>
              <Icon name="AlertCircle" size={14} /> {submitError}
            </div>
          )}

          <button type="submit" disabled={submitting}
            className="btn-seal qz-submit inline-flex items-center justify-center gap-2 disabled:opacity-60 disabled:cursor-not-allowed">
            {submitting ? <Spinner size={15} /> : <Icon name="Zap" size={15} />}
            {submitting ? "Đang gửi yêu cầu…" : "Tạo quiz"}
          </button>
        </form>
      )}
      </QuizLayout>
    </StudyShell>
  );
}

// A plain <div>, not <label>: children include real labelable controls
// (QuestionCountControl's custom-count <input>), and a <label> wrapping
// multiple/foreign labelable descendants makes the browser treat the first
// one as this wrapper's implicit target — clicking an unrelated preset pill
// would silently steal focus onto that input.
function Field({ label, hint, children }) {
  return (
    <div className="flex flex-col gap-2">
      <span className="font-mono text-metadata uppercase text-text-muted">
        {label}
      </span>
      {children}
      {hint && <span className="text-small text-text-muted">{hint}</span>}
    </div>
  );
}

// The quiz job reports its internal step names ("BuildContext", "BuSoCauThieu"…), which the
// page used to show as they are. Learners see what is happening instead; an unknown step is
// never shown raw.
const BUOC_RA_DE = {
  Queued: "Đang chờ đến lượt",
  BuildContext: "Đang đọc tài liệu",
  GenerateQuestions: "Đang viết câu hỏi",
  Validate: "Đang kiểm tra câu hỏi",
  BuSoCauThieu: "Đang viết thêm câu cho đủ số câu",
  Persist: "Đang lưu quiz",
  Cancelled: "Đã huỷ",
};
// eslint-disable-next-line react-refresh/only-export-components
export const nhanBuocRaDe = (node) => (Object.hasOwn(BUOC_RA_DE, node || "") ? BUOC_RA_DE[node] : "Đang chuẩn bị");

/** Why a document cannot be used for a quiz yet, or null when it can. */
// eslint-disable-next-line react-refresh/only-export-components
export function trangThaiChonDe(d) {
  if (d?.status === "failed" || d?.ingest_status === "error") return "Xử lý tài liệu bị lỗi nên chưa ra đề được.";
  if (d?.status === "processing" || d?.status === "uploaded" || d?.ingest_status === "processing") {
    return "Đang xử lý tài liệu; ra đề được khi xử lý xong.";
  }
  return null;
}

function JobProgress({ job }) {
  const progress = job.status?.progress ?? 0;
  return (
    <div className="surface-card flex flex-col gap-4">
      <div className="flex items-center gap-2.5">
        {job.error ? (
          <Icon name="AlertCircle" size={16} style={{ color: "var(--err)" }} />
        ) : (
          <Spinner size={15} />
        )}
        <div className="flex-1">
          <div className="text-body font-semibold text-text-primary">
            {job.error ? "Tạo quiz thất bại" : "Đang ra đề từ tài liệu"}
          </div>
          <div className="text-small text-text-secondary mt-0.5" aria-live="polite">
            {job.error || nhanBuocRaDe(job.status?.current_node)}
          </div>
        </div>
        <span className="font-mono text-small text-text-secondary">{progress}%</span>
      </div>

      <div className="progress-track">
        <div className="progress-fill" style={{ width: `${progress}%` }} />
      </div>

      <div className="flex gap-2">
        {job.error ? (
          <button type="button" className="btn-secondary text-small" onClick={job.reset}>
            Sửa cấu hình và thử lại
          </button>
        ) : (
          <button type="button" className="btn-secondary text-small" onClick={job.cancel}>
            Huỷ
          </button>
        )}
      </div>
    </div>
  );
}

/** V7 practice layout: what a session is (left), the setup itself (right). Facts only: every
 * line below describes what the quiz flow really does. */
function QuizLayout({ doc, onDoiTaiLieu, children }) {
  const ten = doc?.title;
  return (
    <div className="qz-layout">
      <section className="qz-intro" aria-labelledby="qz-intro-title">
        <span className="qz-intro__badge" aria-hidden="true"><Icon name="ClipboardCheck" size={22} /></span>
        <p className="qz-intro__tag">{ten || "Chưa chọn tài liệu"}</p>
        <h2 id="qz-intro-title" className="qz-intro__title">Hiểu khái niệm,<br />không chỉ nhớ đáp án.</h2>
        <p className="qz-intro__body">
          Đề được ra từ chính tài liệu của bạn. Mỗi câu giữ liên kết tới đoạn văn nguồn, để bạn quay
          lại đúng phần còn vướng.
        </p>
        <ul className="qz-facts">
          <li><strong>Đề từ tài liệu của bạn</strong><span>Không dùng bộ câu hỏi soạn sẵn</span></li>
          <li><strong>Không giới hạn thời gian</strong><span>Bạn tự quyết nhịp làm</span></li>
          <li><strong>Giải thích từng câu</strong><span>Kèm đoạn nguồn để đối chiếu</span></li>
          <li><strong>Ôn đúng chỗ</strong><span>Khái niệm chưa vững vào lịch Ôn tập</span></li>
        </ul>
        {ten && (
          <div className="qz-source">
            <strong>Nguồn học</strong>
            <span>{ten}</span>
          </div>
        )}
      </section>
      <section className="qz-setup" aria-labelledby="qz-setup-title">
        <h2 id="qz-setup-title" className="qz-setup__title">Thiết lập phiên luyện</h2>
        {ten && onDoiTaiLieu && (
          <div className="qz-chosen">
            <span className="qz-chosen__label">Tài liệu</span>
            <span className="qz-chosen__name">{ten}</span>
            <button type="button" className="qz-chosen__change" onClick={onDoiTaiLieu}>Đổi tài liệu</button>
          </div>
        )}
        {children}
      </section>
    </div>
  );
}

function QuizSetupSkeleton({ pickingDocument = false }) {
  return (
    <div className="qz-layout" aria-hidden="true">
      <div className="qz-intro">
        <SkeletonBar width={50} height={50} radius={12} />
        <SkeletonBar width={150} height={26} radius={6} className="mt-5" />
        <SkeletonBar width="84%" height={26} className="mt-4" />
        <SkeletonBar width="60%" height={26} className="mt-2" />
        <SkeletonBar width="92%" height={15} className="mt-4" />
        <SkeletonBar width="78%" height={15} className="mt-2" />
        <ul className="qz-facts">
          {[0, 1, 2, 3].map((i) => (
            <li key={i}>
              <SkeletonBar width="74%" height={15} />
              <SkeletonBar width="90%" height={13} />
            </li>
          ))}
        </ul>
      </div>
      <div className="qz-setup flex flex-col gap-5">
        <SkeletonBar width={200} height={22} />
        {pickingDocument ? (
          <div className="qz-docs">
            {[0, 1, 2, 3].map((i) => (
              <SkeletonBar key={i} width="100%" height={52} radius={8} />
            ))}
          </div>
        ) : (
          <>
            <div className="pb-4 border-b flex items-center justify-between gap-3" style={{ borderColor: "var(--border-color)" }}>
              <SkeletonBar width="62%" height={18} />
              <SkeletonBar width={96} height={40} radius={8} />
            </div>
            <SkeletonBar width="78%" height={40} radius={8} />
            <SkeletonBar width="86%" height={40} radius={8} />
            <SkeletonBar width="100%" height={76} radius={8} />
            <SkeletonBar width="100%" height={48} radius={8} />
          </>
        )}
      </div>
    </div>
  );
}
