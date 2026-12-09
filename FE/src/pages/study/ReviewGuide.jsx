import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import StudyShell, { EmptyState } from "../../components/study/StudyShell";
import { SkeletonBar, SkeletonCircle } from "../../components/study/StudySkeleton";
import SealMeter from "../../components/study/SealMeter";
import {
  DifficultyControl,
  QuestionBuilderSummary,
  QuestionCountControl,
  QuestionTypeControl,
} from "../../components/study/QuestionBuilder";
import Modal from "../../components/ui/Modal";
import { Icon } from "../../components/ui/Icon";
import Spinner from "../../components/ui/Spinner";
import { useStudyJob } from "../../hooks/useStudyJob";
import { MASTERY_LABEL, moTaLoi, generatePractice, generateReviewPlan, getReviewPlan } from "../../utils/studyApi";
import { laKhongTimThay } from "../../utils/khongTimThay";
import "./quizJourney.css";

// "Luyện ngay" smart defaults — byte-identical to the prior hardcoded
// request (question_types intentionally OMITTED, exactly as before: BE's
// cau_hinh_quiz() defaults an absent field to all question types, so leaving
// it out here is what preserves that behavior, not naming all three).
const PRACTICE_QUICK_DEFAULTS = { question_count: 5, difficulty: "easy" };
// The Customize dialog needs an explicit starting value for every field
// (it's a real controlled form) — mirrors PRACTICE_QUICK_DEFAULTS's effective
// behavior (all three types allowed) rather than inventing a new default.
const PRACTICE_CUSTOM_DEFAULTS = { question_count: 5, difficulty: "easy", question_types: ["multiple_choice", "true_false", "short_answer"] };

export default function ReviewGuide() {
  const { attemptId } = useParams();
  const navigate = useNavigate();
  const [plan, setPlan] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  // V93-F5 (P2): the item is not this user's (403) or gone (404).
  const [khongTimThay, setKhongTimThay] = useState(false);
  const [busy, setBusy] = useState(false);
  const [practiceFor, setPracticeFor] = useState(null);
  const [customizeItem, setCustomizeItem] = useState(null);
  // "Tạo lại kế hoạch" archives the current topics (issue #18, owner option B): nothing
  // is deleted, practice quizzes and their results stay. It still asks first, saying
  // exactly that (owner decision 2026-11-17, PR #190; wording changed with the archive).
  const [xacNhanTaoLai, setXacNhanTaoLai] = useState(false);

  const job = useStudyJob({
    onDone: (result) => {
      if (result?.quiz_id) { navigate(`/app/study/practice/${result.quiz_id}`); return; }
      // Finished without a quiz: there is nowhere to go. Say so and unlock, or `practiceFor`
      // keeps every practice button disabled until a reload.
      setError("Bài luyện tập đã tạo xong nhưng máy chủ không trả về mã bài. Thử lại.");
      setPracticeFor(null);
    },
  });

  const load = useCallback(async () => {
    setLoading(true);
    setError(null); setKhongTimThay(false);
    try {
      setPlan(await getReviewPlan(attemptId));
    } catch (e) {
      // Chưa có plan (404) không phải lỗi — chỉ là chưa tạo. Trang tự tạo giúp.
      // agy review of #233: the server sends 404 both for a missing/foreign attempt and for an owned
      // attempt without a plan (review_plans.py); only "Review plan not found" means "no plan yet".
      if (e?.status === 404 && e?.message === "Review plan not found") setPlan(null);
      else { setKhongTimThay(laKhongTimThay(e)); setError(moTaLoi(e, "Không tải được kế hoạch ôn tập.")); }
    } finally {
      setLoading(false);
    }
  }, [attemptId]);

  useEffect(() => { load(); }, [load]);

  // Job luyện tập hỏng thì onDone không chạy, không có điều hướng nào — phải tự mở khoá
  // nút, nếu không trang này khoá vĩnh viễn cho tới khi F5.
  useEffect(() => { if (job.error) setPracticeFor(null); }, [job.error]);

  const build = async ({ force = false } = {}) => {
    setBusy(true);
    setError(null);
    try {
      setPlan(await generateReviewPlan(attemptId, { force }));
    } catch (e) {
      setKhongTimThay(laKhongTimThay(e));
      setError(moTaLoi(e, "Không tạo được kế hoạch ôn tập."));
    } finally {
      setBusy(false);
    }
  };

  // `config` defaults to the exact prior hardcoded body ("Luyện ngay"); the
  // Customize dialog calls this with a user-built config instead. Either way
  // it's the same job-start path, so job/error handling doesn't fork.
  const practiceStartingRef = useRef(false);
  const practise = async (item, config = PRACTICE_QUICK_DEFAULTS) => {
    // Cờ đặt TRƯỚC await và nút đọc chính cờ này, không đọc `job.running`: `job.jobId`
    // chỉ có SAU khi 202 về, nên giữa lúc bấm và lúc đó nút vẫn bấm được và mỗi lần bấm
    // là một job luyện tập nữa tranh 1 slot LLM. Đúng lỗi Q1 vòng 7, chưa vá ở đây.
    // The ref is the lock: `practiceFor` is state, so two clicks in the same tick both read the
    // old value and both start a job. Released only where `practiceFor` is reset below.
    if (practiceFor || practiceStartingRef.current) return;
    practiceStartingRef.current = true;
    setPracticeFor(item.review_item_id);
    setCustomizeItem(null);
    setError(null);
    try {
      const body = await generatePractice({ review_item_id: item.review_item_id, ...config });
      if (body?.job_id) job.start(body.job_id);
      else {
        setError("Máy chủ không trả về mã tiến trình nào. Thử lại.");
        setPracticeFor(null);
      }
    } catch (e) {
      setError(moTaLoi(e, "Không tạo được câu luyện tập."));
      setPracticeFor(null);
    } finally {
      // From here `practiceFor` (already committed) or the running job holds the lock.
      practiceStartingRef.current = false;
    }
  };

  return (
    <StudyShell
      eyebrow="Hướng dẫn ôn tập"
      title={plan?.summary ? "Phần cần ôn lại" : "Kế hoạch ôn tập"}
      backTo={`/app/study/result/${attemptId}`}
      backLabel="Kết quả"
      loading={loading}
      skeleton={<ReviewGuideSkeleton />}
      error={error}
      notFound={khongTimThay && Boolean(error)}
      onRetry={load}
      width="max-w-[1050px]"
      actions={
        plan && (
          <button type="button" className="btn-secondary text-small inline-flex items-center gap-1.5"
            disabled={busy} onClick={() => setXacNhanTaoLai(true)}>
            {busy ? <Spinner size={13} /> : <Icon name="RotateCcw" size={14} />} Tạo lại kế hoạch
          </button>
        )
      }
    >
      {!plan ? (
        <EmptyState
          icon="BookOpen"
          title="Chưa có kế hoạch ôn tập"
          hint="Hệ thống sẽ lấy các chủ đề bạn làm chưa tốt và chỉ đúng đoạn tài liệu cần đọc lại."
          action={
            <button type="button" className="btn-seal text-small mt-1 inline-flex items-center gap-2"
              disabled={busy} onClick={() => build()}>
              {busy ? <><Spinner size={13} /> Đang lập kế hoạch…</> : "Lập kế hoạch ôn tập"}
            </button>
          }
        />
      ) : (
        <>
          <p className="font-display text-title text-text-primary mb-6 quiz-review-summary">
            {plan.summary}
          </p>
          {plan.outdated && (
            <p className="text-body text-text-secondary -mt-4 mb-6" role="status">
              Bài làm đã được chấm lại sau khi tạo kế hoạch này, nên các chủ đề bên dưới có
              thể chưa khớp với kết quả mới.
            </p>
          )}
          {Number(plan.ungraded_count || 0) > 0 && (
            <p className="text-body text-text-secondary -mt-4 mb-6">
              Kế hoạch này chỉ dựa trên các câu đã chấm. {plan.ungraded_count} câu tự luận
              chưa chấm được nên không nằm trong kế hoạch.
            </p>
          )}

          {plan.items.length > 0 && (() => {
            const chunkCount = new Set(plan.items.flatMap((item) => item.chunk_ids || [])).size;
            return (
              <p className="quiz-review-overview">
                {plan.items.length} chủ đề cần ôn, chủ đề nắm yếu nhất đứng đầu.
                {chunkCount > 0 ? ` ${chunkCount} đoạn tài liệu cần đọc lại.` : ""}
              </p>
            );
          })()}

          {job.jobId && (
            <div className="surface-card !p-3.5 mb-5 flex items-center gap-2.5">
              {job.error
                ? <Icon name="AlertCircle" size={15} style={{ color: "var(--err)" }} />
                : <Spinner size={14} />}
              <span className="text-body text-text-secondary flex-1">
                {job.error || `Đang soạn câu luyện tập… ${job.status?.progress ?? 0}%`}
              </span>
              {job.error && (
                <button type="button" className="btn-secondary text-small"
                  onClick={() => { job.reset(); setPracticeFor(null); }}>Đóng</button>
              )}
            </div>
          )}

          {plan.items.length === 0 ? (
            <EmptyState
              icon="BookOpen"
              title="Không còn chủ đề nào cần ôn"
              hint="Bài làm này không để lại lỗ hổng nào. Thử một quiz khó hơn hoặc tài liệu khác."
              action={<Link to="/app/study" className="btn-secondary text-small mt-1">Về danh sách tài liệu</Link>}
            />
          ) : (
            <ol className="quiz-review-plan-list">
              {plan.items.map((item, index) => (
                <ReviewItem
                  key={item.review_item_id}
                  item={item}
                  primary={index === 0}
                  busy={practiceFor === item.review_item_id}
                  disabled={Boolean(practiceFor) || job.running}
                  onPractise={() => practise(item)}
                  onCustomize={() => setCustomizeItem(item)}
                />
              ))}
            </ol>
          )}
          <ArchivedTopics items={plan.archived_items} />
        </>
      )}

      <RegenerateConfirm
        open={xacNhanTaoLai}
        onCancel={() => setXacNhanTaoLai(false)}
        onConfirm={async () => {
          // Errors stay in the dialog (it shows them and keeps itself open).
          setPlan(await generateReviewPlan(attemptId, { force: true }));
          setXacNhanTaoLai(false);
        }}
      />
      {customizeItem && (
        <PracticeCustomizeDialog
          item={customizeItem}
          submitting={practiceFor === customizeItem.review_item_id}
          onClose={() => setCustomizeItem(null)}
          onSubmit={(config) => practise(customizeItem, config)}
        />
      )}
    </StudyShell>
  );
}

function ReviewItem({ item, primary, busy, disabled, onPractise, onCustomize }) {
  return (
    <li className="surface-card quiz-review-plan-item">
      <div className="flex items-start gap-4">
        <SealMeter score={item.mastery_score} status={item.status} size={46} />

        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-1">
            {/* Số thứ tự là ƯU TIÊN thật (mastery thấp trước), không phải đánh số cho đẹp. */}
            <span className="font-mono text-caption text-text-muted">Ưu tiên {item.priority}</span>
            <span className="font-mono text-caption text-text-muted">·</span>
            <span className="font-mono text-caption" style={{ color: "var(--accent)" }}>
              {MASTERY_LABEL[item.status] || item.status}
            </span>
          </div>

          <h3 className="font-display text-title font-semibold text-text-primary">
            {item.topic}
          </h3>
          <p className="text-body text-text-secondary mt-1.5">{item.reason}</p>

          {item.review_tasks?.length > 0 && (
            <ul className="mt-3 flex flex-col gap-1.5">
              {item.review_tasks.map((task, i) => (
                <li key={i} className="flex items-start gap-2 text-body text-text-primary">
                  <Icon name="ArrowRight" size={13} className="mt-1 shrink-0 text-text-muted" />
                  <span>{task}</span>
                </li>
              ))}
            </ul>
          )}

          <div className="flex flex-wrap items-center gap-3 mt-4">
            {item.chunk_ids?.length > 0 && (
              <span className="inline-flex items-center gap-1.5 font-mono text-caption text-text-muted">
                <Icon name="Quote" size={12} />
                {item.chunk_ids.length} đoạn cần đọc lại
              </span>
            )}
            <button type="button" className={`${primary ? "btn-seal" : "btn-secondary"} text-small inline-flex items-center gap-1.5`}
              data-emphasis={primary ? "primary" : "secondary"}
              disabled={disabled} onClick={onPractise}>
              {busy ? <><Spinner size={12} /> Đang soạn…</> : <><Icon name="Zap" size={13} /> Luyện ngay (5 câu)</>}
            </button>
            <button type="button" className="btn-secondary text-small inline-flex items-center gap-1.5"
              disabled={disabled} onClick={onCustomize}>
              <Icon name="Sliders" size={13} /> Tùy chỉnh
            </button>
          </div>
        </div>
      </div>
    </li>
  );
}

// Pre-filled with the SAME reusable Question Builder controls QuizSetup
// uses. The weak topic / authoritative chunk source is fixed context, shown
// read-only — the user tunes count/difficulty/types, never re-picks the
// topic (that would let a client request questions from chunks outside the
// review item's authoritative scope).
function PracticeCustomizeDialog({ item, submitting, onClose, onSubmit }) {
  const [count, setCount] = useState(PRACTICE_CUSTOM_DEFAULTS.question_count);
  const [difficulty, setDifficulty] = useState(PRACTICE_CUSTOM_DEFAULTS.difficulty);
  const [types, setTypes] = useState(PRACTICE_CUSTOM_DEFAULTS.question_types);
  const [typeError, setTypeError] = useState(null);

  const submit = () => {
    if (!types.length) { setTypeError("Chọn ít nhất một dạng câu hỏi."); return; }
    onSubmit({ question_count: count, difficulty, question_types: types });
  };

  return (
    <Modal open title="Tùy chỉnh luyện tập" subtitle={item.topic} onClose={submitting ? undefined : onClose}
      footer={
        <div className="practice-customize-dialog__actions flex justify-end gap-2">
          <button type="button" className="btn-secondary text-small" disabled={submitting} onClick={onClose}>Huỷ</button>
          <button type="button" className="btn-seal text-small inline-flex items-center gap-1.5"
            disabled={submitting} onClick={submit}>
            {submitting ? <><Spinner size={13} /> Đang soạn…</> : <><Icon name="Zap" size={13} /> Tạo câu luyện tập</>}
          </button>
        </div>
      }
    >
      <div className="practice-customize-dialog flex flex-col gap-5 p-5">
        <div className="surface-card !p-3 flex items-center gap-2 font-mono text-caption text-text-muted">
          <Icon name="Quote" size={12} />
          Nguồn: {item.chunk_ids?.length || 0} đoạn từ chủ đề "{item.topic}" — cố định, không đổi được ở đây.
        </div>

        <div className="flex flex-col gap-2">
          <span className="font-mono text-metadata uppercase text-text-muted">Số câu</span>
          <QuestionCountControl value={count} onChange={setCount} />
        </div>

        <div className="flex flex-col gap-2">
          <span className="font-mono text-metadata uppercase text-text-muted">Độ khó</span>
          <DifficultyControl value={difficulty} onChange={setDifficulty} />
        </div>

        <div className="flex flex-col gap-2">
          <span className="font-mono text-metadata uppercase text-text-muted">Dạng câu hỏi</span>
          <QuestionTypeControl value={types} onChange={(v) => { setTypeError(null); setTypes(v); }} />
          {typeError && (
            <span className="text-small flex items-center gap-1.5" style={{ color: "var(--err)" }}>
              <Icon name="AlertCircle" size={14} /> {typeError}
            </span>
          )}
        </div>

        <QuestionBuilderSummary count={count} difficulty={difficulty} types={types} scopeLabel={`Chủ đề: ${item.topic}`} />
      </div>
    </Modal>
  );
}


/** "Tạo lại kế hoạch" archives, never deletes (issue #18): say what really happens. */
function RegenerateConfirm({ open, onConfirm, onCancel }) {
  const [dangGui, setDangGui] = useState(false);
  const [loi, setLoi] = useState("");
  const guiRef = useRef(false);
  if (!open) return null;
  const xacNhan = async () => {
    if (guiRef.current) return;
    guiRef.current = true;
    setDangGui(true);
    setLoi("");
    try {
      await onConfirm();
    } catch (e) {
      setLoi(moTaLoi(e, "Chưa tạo lại được kế hoạch. Thử lại sau ít phút."));
    } finally {
      guiRef.current = false;
      setDangGui(false);
    }
  };
  return (
    <Modal open title="Tạo lại kế hoạch ôn tập?" onClose={dangGui ? undefined : onCancel}
      footer={
        <>
          <button type="button" className="btn-secondary" onClick={onCancel} disabled={dangGui}>Huỷ</button>
          <button type="button" className="btn-seal inline-flex items-center gap-2" onClick={xacNhan}
            disabled={dangGui} aria-busy={dangGui}>
            {dangGui ? <><Spinner size={13} /> Đang tạo lại…</> : "Tạo lại kế hoạch"}
          </button>
        </>
      }>
      <p className="text-body text-text-secondary">
        Các chủ đề hiện tại được chuyển sang mục “Kế hoạch trước”. Bài luyện tập đã tạo và
        kết quả làm bài của chúng vẫn được giữ nguyên. Chủ đề cũ không tạo được bài luyện
        tập mới.
      </p>
      {loi && (
        <p className="text-small mt-3" role="alert" style={{ color: "var(--err)" }}>{loi}</p>
      )}
    </Modal>
  );
}

/** Topics replaced by a regeneration: read-only history with their practice quizzes. */
function ArchivedTopics({ items }) {
  if (!items?.length) return null;
  return (
    <section className="mt-8" aria-labelledby="ke-hoach-truoc">
      <h2 id="ke-hoach-truoc" className="font-display text-body-lg text-text-primary mb-1">
        Kế hoạch trước
      </h2>
      <p className="text-small text-text-secondary mb-3">
        Các chủ đề này thuộc kế hoạch cũ. Bạn vẫn xem và làm tiếp được bài luyện tập đã tạo,
        nhưng không tạo bài mới từ chúng.
      </p>
      <ul className="flex flex-col gap-2">
        {items.map((item) => (
          <li key={item.review_item_id} className="surface-card !p-3.5">
            <div className="text-body text-text-primary">{item.topic}</div>
            <div className="text-small text-text-secondary">
              Lưu trữ lúc {new Date(item.archived_at).toLocaleString("vi-VN")}
            </div>
            {item.practice_quiz_ids?.length > 0 && (
              <div className="flex flex-wrap gap-2 mt-2">
                {item.practice_quiz_ids.map((quizId, i) => (
                  <Link key={quizId} to={`/app/study/practice/${quizId}`} className="btn-secondary text-small">
                    Bài luyện tập {i + 1}
                  </Link>
                ))}
              </div>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

function ReviewGuideSkeleton() {
  return (
    <div aria-hidden="true">
      <div className="quiz-review-summary mb-6 flex flex-col gap-2.5">
        <SkeletonBar width="86%" height={20} />
        <SkeletonBar width="58%" height={20} />
      </div>
      <SkeletonBar width={260} height={14} className="mb-6" />
      <div className="quiz-review-plan-list">
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="surface-card quiz-review-plan-item flex items-start gap-4">
            <SkeletonCircle size={46} />
            <div className="flex-1 min-w-0 flex flex-col gap-2.5">
              <SkeletonBar width={132} height={12} />
              <SkeletonBar width="74%" height={18} />
              <SkeletonBar width="92%" height={14} />
              <SkeletonBar width="76%" height={14} />
              <div className="flex flex-wrap gap-3 mt-2">
                <SkeletonBar width={156} height={44} radius={8} />
                <SkeletonBar width={104} height={44} radius={8} />
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
