import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import StudyShell from "../../components/study/StudyShell";
import { SkeletonBar, SkeletonStatRow } from "../../components/study/StudySkeleton";
import { useCachedQuery } from "../../hooks/useCachedQuery";
import {
  MASTERY_LABEL,
  formatDuration,
  getLibrary,
  getProgressAttempts,
  getProgressConcepts,
  getProgressOverview,
  masteryPercent,
  moTaLoi,
} from "../../utils/studyApi";
import {
  baiLam, diemDoVung, locKhaiNiem, moTaKhaiNiem, ngayLam, nhomTheoTaiLieu, tinhSoLieu, tomTatTienDo,
} from "../../utils/tienDoHoc";
import StatRow from "../../components/study/StatRow";
import { getReviewQueue, getWeeklyActivity } from "../../utils/v7Api";
import "./learningProgress.css";

const LOC = [
  { id: "can-on", nhan: "Cần ôn" },
  { id: "da-nam", nhan: "Đã nắm tốt" },
  { id: "tat-ca", nhan: "Tất cả" },
];

// First result (hollow) and the latest (filled) on one 0–100 track. Decorative: the row's
// text says the same numbers, so the track is hidden from assistive technology.
function MasteryTrack({ first, current }) {
  const dau = masteryPercent(first);
  const nay = masteryPercent(current);
  const huong = nay > dau ? "up" : nay < dau ? "down" : "flat";
  return (
    <div className="lp-track" data-trend={huong} aria-hidden="true">
      <span className="lp-track__rail" />
      {huong !== "flat" && (
        <span className="lp-track__span" style={{ left: `${Math.min(dau, nay)}%`, width: `${Math.abs(nay - dau)}%` }} />
      )}
      {huong !== "flat" && <span className="lp-track__first" style={{ left: `${dau}%` }} />}
      <span className="lp-track__now" style={{ left: `${nay}%` }} />
    </div>
  );
}

// One series (score per graded attempt), so one ink and no legend. Each dot carries its value
// in <title>; the same numbers are in a visually hidden table for screen readers.
function MasteryTrend({ attempts }) {
  const pts = diemDoVung(attempts);
  if (pts.length < 2) {
    return <p className="text-body text-text-secondary">Cần ít nhất 2 bài chấm xong để vẽ điểm qua các bài.</p>;
  }
  const W = 600, H = 160, L = 34, R = 12, T = 10, B = 22;
  const x = (i) => L + (i * (W - L - R)) / (pts.length - 1);
  const y = (p) => T + ((100 - Math.max(0, Math.min(100, p))) * (H - T - B)) / 100;
  const ngay = (a) => new Date(a.submitted_at).toLocaleDateString("vi-VN", { day: "2-digit", month: "2-digit" });
  return (
    <>
      <svg className="lp-trend" viewBox={`0 0 ${W} ${H}`} role="img"
        aria-label={`Điểm qua ${pts.length} bài đã chấm: từ ${Math.round(pts[0].percentage)}% đến ${Math.round(pts.at(-1).percentage)}%`}>
        {[0, 50, 100].map((v) => (
          <g key={v} className="lp-trend__grid">
            <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} />
            <text x={L - 6} y={y(v) + 4} textAnchor="end">{v}</text>
          </g>
        ))}
        <polyline className="lp-trend__line" points={pts.map((a, i) => `${x(i)},${y(a.percentage)}`).join(" ")} />
        {pts.map((a, i) => (
          <circle key={a.attempt_id} className="lp-trend__dot" cx={x(i)} cy={y(a.percentage)} r="5">
            <title>{`${ngay(a)}: ${Math.round(a.percentage)}% (${a.quiz_title || "bài không tên"})`}</title>
          </circle>
        ))}
        <text className="lp-trend__axis" x={L} y={H - 4}>{ngay(pts[0])}</text>
        <text className="lp-trend__axis" x={W - R} y={H - 4} textAnchor="end">{ngay(pts.at(-1))}</text>
      </svg>
      <table className="sr-only">
        <caption>Điểm từng bài đã chấm</caption>
        <thead><tr><th>Ngày</th><th>Bài</th><th>Điểm</th></tr></thead>
        <tbody>
          {pts.map((a) => (
            <tr key={a.attempt_id}><td>{ngay(a)}</td><td>{a.quiz_title || "Bài không tên"}</td><td>{Math.round(a.percentage)}%</td></tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

// A block still waiting for its first answer: shape-matched placeholder, announced once.
function Dang({ children }) {
  return <div role="status"><span className="sr-only">Đang tải…</span>{children}</div>;
}

// A block whose read failed with nothing to show: says which part, retries only that part.
function LoiPhan({ text, onRetry }) {
  return (
    <div className="surface-card flex flex-wrap items-center gap-3">
      <span role="alert" className="text-body" style={{ color: "var(--err)" }}>{text}</span>
      <button type="button" className="btn-secondary text-small" onClick={onRetry}>Thử lại</button>
    </div>
  );
}

// Perf (2026-12-10): each part loads on its own. The page used to wait for all six requests
// (one Promise.all) before drawing anything; now the stat row, the summary + concepts, and the
// chart + attempt list each appear when their own data arrives, from the per-account cache first
// (hooks/useCachedQuery.js). A failed part shows its own error and retry; the rest stays usable.
export default function LearningProgress() {
  const [loc, setLoc] = useState(null);
  const ov = useCachedQuery(getProgressOverview);
  const kn = useCachedQuery(getProgressConcepts);
  // 200 (the API cap) for the chart, so open or ungraded attempts cannot hide older scores;
  // the "Bài đã làm" list still shows the newest 20.
  const at = useCachedQuery(getProgressAttempts, { limit: 200 });
  // Titles only, for the concept groups: until it answers (or if it fails) groups fall back to
  // their stored names; it never holds up the learner's own results.
  const lib = useCachedQuery(getLibrary);
  const w = useCachedQuery(getWeeklyActivity);
  const q = useCachedQuery(getReviewQueue);

  const concepts = useMemo(() => kn.data || [], [kn.data]);
  const soCanOn = concepts.filter((c) => c.status !== "mastered").length;
  const locDangChon = loc || (soCanOn ? "can-on" : "tat-ca");
  const nhom = useMemo(
    () => nhomTheoTaiLieu(locKhaiNiem(concepts, locDangChon), lib.data),
    [concepts, locDangChon, lib.data],
  );
  const dem = { "can-on": soCanOn, "da-nam": concepts.length - soCanOn, "tat-ca": concepts.length };
  const allAttempts = at.data || [];
  const attempts = allAttempts.slice(0, 20);
  const thesis = kn.data ? tomTatTienDo(ov.data, concepts) : null;
  const gia = (r) => (r.data !== undefined ? r.data : null);
  // Whole-page error only when every part of the learner's own results failed.
  const hongHet = [ov, kn, at].every((r) => r.error && r.data === undefined);
  const thuLaiHet = () => { ov.reload(); kn.reload(); at.reload(); };

  return (
    <StudyShell
      eyebrow="Tiến độ"
      title="Tiến độ học"
      subtitle={null}
      backTo="/app/study"
      error={hongHet ? moTaLoi(ov.error, "Không tải được tiến độ học.") : null}
      onRetry={thuLaiHet}
      width="max-w-[880px]"
    >
      <div className="lp-page">
          {ov.loading ? (
            <Dang><SkeletonStatRow count={4} /></Dang>
          ) : (
            <StatRow loading={w.loading || q.loading}
              stats={tinhSoLieu({ overview: gia(ov), weekly: gia(w), queue: gia(q) })} />
          )}
          {/* The thesis also quotes the overview average: wait for both, or it grows a line later. */}
          {kn.loading || ov.loading ? (
            <Dang><ThesisSkeleton /></Dang>
          ) : kn.data === undefined ? (
            <LoiPhan text="Chưa tải được mức nắm khái niệm." onRetry={kn.reload} />
          ) : thesis ? (
            <p className="lp-thesis font-display">{thesis}</p>
          ) : (
            <div className="lp-empty">
              <p className="lp-thesis font-display">Chưa có bài nào được chấm.</p>
              <p className="text-body text-text-secondary">
                Làm một bài kiểm tra từ tài liệu: mức nắm từng khái niệm sẽ hiện ở đây sau khi chấm.
              </p>
              <Link to="/app/study" className="btn-seal mt-4 inline-flex">Chọn tài liệu để kiểm tra</Link>
            </div>
          )}

          {at.loading ? (
            <Dang><TrendSkeleton /></Dang>
          ) : at.data === undefined ? (
            <LoiPhan text="Chưa tải được điểm các bài đã làm." onRetry={at.reload} />
          ) : attempts.length > 0 && (
            <section className="lp-section" aria-labelledby="lp-trend">
              <h2 id="lp-trend" className="lp-h2 font-display">Điểm qua các bài đã chấm</h2>
              <MasteryTrend attempts={allAttempts} />
            </section>
          )}

          {kn.loading && <Dang><ConceptsSkeleton /></Dang>}
          {concepts.length > 0 && (
            <section className="lp-section" aria-labelledby="lp-concepts">
              <div className="lp-section__head">
                <h2 id="lp-concepts" className="lp-h2 font-display">Mức nắm từng khái niệm</h2>
                <div role="group" aria-label="Lọc khái niệm" className="lp-filter">
                  {LOC.map((o) => (
                    <button key={o.id} type="button" aria-pressed={locDangChon === o.id}
                      className="lp-filter__opt" onClick={() => setLoc(o.id)}>
                      {o.nhan} <span className="lp-filter__n">{dem[o.id]}</span>
                    </button>
                  ))}
                </div>
              </div>
              <p className="lp-legend text-small text-text-muted">
                Chấm rỗng: lần đầu làm bài. Chấm đặc: kết quả gần nhất.
              </p>
              {nhom.length === 0 && (
                <p className="text-body text-text-secondary">Không có khái niệm nào trong mục này.</p>
              )}
              {nhom.map((g) => (
                <div key={g.documentId || g.ten} className="lp-doc">
                  <h3 className="lp-doc__title">
                    {g.documentId
                      ? <Link to={`/app/study/map/${encodeURIComponent(g.documentId)}`}>{g.ten}</Link>
                      : g.ten}
                  </h3>
                  <ul className="lp-concepts">
                    {g.khaiNiem.map((c) => (
                      <li key={c.concept_name} className="lp-concept" data-status={c.status}>
                        <div className="lp-concept__text">
                          <span className="lp-concept__name">{c.concept_name}</span>
                          <span className="lp-concept__meta">
                            {MASTERY_LABEL[c.status] || c.status}. {moTaKhaiNiem(c)}
                          </span>
                        </div>
                        <MasteryTrack first={c.first_mastery_score} current={c.mastery_score} />
                        {c.status !== "mastered" && c.last_attempt_id && (
                          <Link className="lp-concept__action"
                            to={`/app/study/review/${encodeURIComponent(c.last_attempt_id)}`}
                            aria-label={`Ôn lại ${c.concept_name}`}>
                            Ôn lại
                          </Link>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </section>
          )}

          {at.loading && <Dang><AttemptsSkeleton /></Dang>}
          {attempts.length > 0 && (
            <section className="lp-section" aria-labelledby="lp-attempts">
              <h2 id="lp-attempts" className="lp-h2 font-display">Bài đã làm</h2>
              <ol className="lp-attempts">
                {attempts.map((a) => {
                  const b = baiLam(a);
                  return (
                    <li key={a.attempt_id} className="lp-attempt">
                      <span className="lp-attempt__date">{ngayLam(a)}</span>
                      <span className="lp-attempt__title">
                        {a.quiz_title || "Bài không tên"}
                        <span className="lp-attempt__type">{b.loai}</span>
                      </span>
                      <span className="lp-attempt__result" data-provisional={b.tamTinh || undefined}>
                        {b.ketQua}
                        {a.duration_seconds != null && a.status === "graded" && (
                          <span className="lp-attempt__time">{formatDuration(a.duration_seconds)}</span>
                        )}
                      </span>
                      {b.den && (
                        <Link className="lp-attempt__action" to={b.den}
                          aria-label={`${b.nhanDen}: ${a.quiz_title || "bài không tên"}`}>
                          {b.nhanDen}
                        </Link>
                      )}
                    </li>
                  );
                })}
              </ol>
            </section>
          )}
      </div>
    </StudyShell>
  );
}

function ThesisSkeleton() {
  return (
    // Lines of the real thesis type: the usual three-sentence summary runs 4 lines on a phone,
    // 3 on wider screens (the third bar hides there), so the blocks below do not jump.
    <div className="lp-thesis-skel" aria-hidden="true">
      {["100%", "94%", "82%", "56%"].map((w, i) => (
        <span key={i} className="block">
          <SkeletonBar width={w} height="0.9em" className="!inline-block align-middle" />{"\u200b"}
        </span>
      ))}
    </div>
  );
}

function TrendSkeleton() {
  return (
    <div className="lp-section" aria-hidden="true">
      <SkeletonBar width={220} height={20} />
      <div className="surface-card !p-5">
        <SkeletonBar width="100%" height={180} radius={8} />
      </div>
    </div>
  );
}

function ConceptsSkeleton() {
  return (
      <div className="lp-section" aria-hidden="true">
        <div className="lp-section__head">
          <SkeletonBar width={200} height={20} />
          <SkeletonBar width={220} height={40} radius={999} />
        </div>
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="lp-concept">
            <div className="lp-concept__text gap-2">
              <SkeletonBar width={`${52 + i * 9}%`} height={18} />
              <SkeletonBar width="42%" height={15} />
            </div>
            <div className="lp-track flex items-center">
              <SkeletonBar width="100%" height={8} radius={999} />
            </div>
            <SkeletonBar width={68} height={44} radius={8} className="lp-concept__action !border-0 !p-0" />
          </div>
        ))}
      </div>
  );
}

function AttemptsSkeleton() {
  return (
      <div className="lp-section" aria-hidden="true">
        <SkeletonBar width={130} height={20} />
        {[0, 1, 2].map((i) => (
          <div key={i} className="lp-attempt">
            <SkeletonBar width={72} height={15} className="lp-attempt__date" />
            <SkeletonBar width={`${58 + i * 10}%`} height={18} className="lp-attempt__title" />
            <SkeletonBar width={64} height={18} className="lp-attempt__result" />
            <SkeletonBar width={82} height={44} radius={8} className="lp-attempt__action !border-0 !p-0" />
          </div>
        ))}
      </div>
  );
}
