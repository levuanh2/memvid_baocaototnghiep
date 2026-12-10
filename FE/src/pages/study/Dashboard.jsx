import { useMemo, useRef } from "react";
import { Link } from "react-router-dom";
import StudyShell, { EmptyState } from "../../components/study/StudyShell";
import { SkeletonBar, SkeletonCircle, SkeletonStatRow } from "../../components/study/StudySkeleton";
import DocThumb from "../../components/study/DocThumb";
import { Icon } from "../../components/ui/Icon";
import { useAuth } from "../../auth/useAuth";
import { useCachedQuery } from "../../hooks/useCachedQuery";
import { useOpenSurface } from "../../study/useOpenSurface";
import { hanhTrinhHoc } from "../../study/learningJourney";
import {
  MASTERY_LABEL, getLibrary, getProgressAttempts, getProgressConcepts, getProgressOverview, moTaLoi,
} from "../../utils/studyApi";
import { getRecentActivity, getReviewQueue, getWeeklyActivity, localDate, weekStart } from "../../utils/v7Api";
import { chiaMuc, coTheTiepTuc, loc, sapXep, tenHienThi } from "../../utils/thuVienTaiLieu";
import { tiepTucHoc } from "../../utils/tiepTucHoc";
import { baiLam, tinhSoLieu } from "../../utils/tienDoHoc";
import StatRow from "../../components/study/StatRow";
import "./dashboard.css";

// V7 Tổng quan (owner, 2026-12-07): the reference design's dashboard, from real data only.
// Sources: /api/library, /api/progress/{overview,concepts,attempts}, and the V7 routes
// /api/review/queue, /api/progress/weekly, /api/activity/recent. A failed V7 request hides
// its block's numbers and says so; it never shows a made-up value.

const SO_BAI_GAN_NHAT = 5;
const SO_TIEP_TUC = 4;

// Codex P1 (#203): keyed by account, so a previous account's late responses land nowhere.
export default function Dashboard() {
  const { user } = useAuth();
  return <TongQuan key={user?.id ?? "khach"} user={user} />;
}

const nhanNgay = (d = new Date()) => {
  const s = d.toLocaleDateString("vi-VN", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  return s.charAt(0).toUpperCase() + s.slice(1);
};

// Perf (2026-12-10): every block loads on its own. The page heading and frame are drawn at once;
// a slow or failed library no longer hides the rhythm and practice blocks (the shell used to
// swap the whole page for a skeleton until /api/library answered). Each read comes from the
// per-account cache first and refreshes in the background (hooks/useCachedQuery.js).
// `gia`: the answer, `null` when the read failed with nothing to show, `undefined` while loading.
const gia = (q) => (q.data !== undefined ? q.data : q.error ? null : undefined);

function TongQuan({ user }) {
  const moBeMat = useOpenSurface();
  const khungTienDoRef = useRef(null);
  const lib = useCachedQuery(getLibrary, { kemBoSuuTap: true });
  const ov = useCachedQuery(getProgressOverview);
  const kn = useCachedQuery(getProgressConcepts, { weakOnly: true });
  const bl = useCachedQuery(getProgressAttempts, { limit: SO_BAI_GAN_NHAT });
  const q = useCachedQuery(getReviewQueue);
  const w = useCachedQuery(getWeeklyActivity);
  const a = useCachedQuery(getRecentActivity, 5);

  const documents = lib.data?.documents;
  const mucHienThi = useMemo(() => chiaMuc(sapXep(loc(documents || []), "newest")), [documents]);
  const ten = user?.display_name?.trim();
  const tienDo = { overview: gia(ov), concepts: gia(kn), attempts: gia(bl) };

  return (
    <StudyShell
      eyebrow={nhanNgay()}
      title={`Chào ${ten || "bạn"}, hôm nay học gì?`}
      crumb="Tổng quan"
      subtitle="Một chút tập trung hôm nay, một phần kiến thức vững hơn ngày mai."
      backTo="/app/study"
      backLabel="Thư viện"
      actions={
        <Link to="/app/study" className="btn-seal dash-add">
          <Icon name="Plus" size={16} aria-hidden="true" /> Tải tài liệu lên
        </Link>
      }
    >
      <div aria-busy={lib.loading || undefined}>
        {lib.loading ? (
          <div role="status">
            <span className="sr-only">Đang tải tài liệu…</span>
            <TopSkeleton />
          </div>
        ) : documents === undefined ? (
          <div className="surface-card flex flex-col items-start gap-3 mb-6">
            <div role="alert" className="flex items-center gap-2 text-body" style={{ color: "var(--err)" }}>
              <Icon name="AlertCircle" size={15} /> {moTaLoi(lib.error, "Không tải được thư viện tài liệu.")}
            </div>
            <button type="button" className="btn-secondary text-small" onClick={lib.reload}>Thử lại</button>
          </div>
        ) : (
          <>
            {lib.error && (
              <div className="dash-note dash-note--error mb-4" role="alert">
                <span>Chưa cập nhật được thư viện; đang hiện danh sách lần trước.</span>
                <button type="button" className="btn-secondary text-small" onClick={lib.reload}>Thử lại</button>
              </div>
            )}
            {documents.length === 0 ? (
              <EmptyState
                icon="Upload"
                title="Chưa có tài liệu nào"
                hint="Tóm tắt, sơ đồ và quiz đều dựng từ tài liệu bạn tải lên ở Thư viện."
                action={<Link to="/app/study" className="btn-seal text-small mt-1">Tải tài liệu lên ở Thư viện</Link>}
              />
            ) : (
              <>
                <div className="dash-top">
                  <ResumeHero dangHoc={mucHienThi.tiepTucHoc} onMo={moBeMat} />
                  <NhipHomNay dangHoc={mucHienThi.tiepTucHoc} nhip={{ dangTai: q.loading, queue: gia(q) }}
                    onMo={moBeMat} />
                </div>
                <StatRow loading={ov.loading || w.loading || q.loading}
                  stats={tinhSoLieu({ overview: gia(ov), weekly: gia(w), queue: gia(q) })} />
                <TiepTucTaiLieu docs={[mucHienThi.tiepTucHoc, ...mucHienThi.hocGanDay].filter(Boolean).slice(0, SO_TIEP_TUC)}
                  onMo={moBeMat} />
              </>
            )}
          </>
        )}
      </div>

      <section className="dash-block" aria-labelledby="dash-rhythm">
        <div className="dash-block__head">
          <h2 id="dash-rhythm" className="dash-h2">Nhìn lại nhịp học</h2>
          <Link to="/app/study/progress" className="dash-link">Xem tiến độ</Link>
        </div>
        <div className="dash-rhythm">
          <HoatDongGanDay nhip={{ dangTai: a.loading, recent: gia(a) }} onThuLai={a.reload} />
          <TuanNay nhip={{ dangTai: w.loading, weekly: gia(w) }} onThuLai={w.reload} />
        </div>
      </section>

      <KetQuaLuyenTap khungRef={khungTienDoRef} tienDo={{ ...tienDo, dangTai: ov.loading }} onThuLai={ov.reload} />
      {!kn.loading && <CanCungCo khungRef={khungTienDoRef} tienDo={tienDo} onThuLai={kn.reload} />}
      {!bl.loading && (tienDo.attempts === null || tienDo.attempts?.length > 0) && (
        <BaiGanNhat khungRef={khungTienDoRef} attempts={tienDo.attempts} onThuLai={bl.reload} />
      )}
    </StudyShell>
  );
}

function ResumeHero({ dangHoc, onMo }) {
  const tiepTuc = dangHoc ? tiepTucHoc(dangHoc) : null;
  const coTheHoc = coTheTiepTuc(dangHoc);
  const hong = dangHoc?.ingest_status === "error" || dangHoc?.status === "failed";
  return (
    <section className="dash-hero" aria-labelledby="dash-hero-title">
      <div className="dash-hero__text">
        <p className="dash-eyebrow">Tiếp tục hành trình của bạn</p>
        <h2 id="dash-hero-title" className="dash-hero__title">
          {tiepTuc ? tenHienThi(dangHoc) : "Chọn một tài liệu để bắt đầu"}
        </h2>
        {tiepTuc ? (
          <>
            <p className="dash-hero__body">
              Mở lần cuối {tiepTuc.nhanThoiGian || "gần đây"}
              {tiepTuc.beMat ? <>, ở <strong>{tiepTuc.nhanBeMat}</strong></> : null}.
            </p>
            {coTheHoc ? (
              <button type="button" className="btn-seal dash-hero__cta"
                onClick={() => onMo(dangHoc, tiepTuc.beMat || "studymap")}>
                <Icon name="Play" size={16} aria-hidden="true" /> Tiếp tục phiên học
              </button>
            ) : (
              <p className="dash-hero__body">
                {hong
                  ? "Xử lý tài liệu này bị lỗi nên chưa mở tiếp được."
                  : "Tài liệu này chưa lập chỉ mục xong nên chưa mở tiếp được."}
              </p>
            )}
          </>
        ) : (
          <>
            <p className="dash-hero__body">
              Mở một tài liệu bằng Tóm tắt, Sơ đồ hoặc Hỏi tài liệu; lần sau nó sẽ nằm ở đây để bạn học tiếp.
            </p>
            <Link to="/app/study" className="btn-seal dash-hero__cta">
              <Icon name="BookOpen" size={16} aria-hidden="true" /> Mở thư viện
            </Link>
          </>
        )}
      </div>
      <div className="dash-hero__art" aria-hidden="true">
        <span className="dash-hero__ring" />
        <span className="dash-hero__book"><Icon name="BookOpen" size={34} /></span>
        <span className="dash-hero__node dash-hero__node--a"><Icon name="Network" size={14} /></span>
        <span className="dash-hero__node dash-hero__node--b"><Icon name="Lightbulb" size={14} /></span>
        <span className="dash-hero__node dash-hero__node--c"><Icon name="Check" size={14} /></span>
      </div>
    </section>
  );
}

function NhipHomNay({ dangHoc, nhip, onMo }) {
  const tiepTuc = dangHoc && coTheTiepTuc(dangHoc) ? tiepTucHoc(dangHoc) : null;
  const queue = nhip.queue;
  const phut = queue ? queue.reduce((s, i) => s + (Number(i.est_minutes) || 0), 0) : 0;
  const today = new Date();
  return (
    <section className="dash-card dash-today" aria-labelledby="dash-today-title">
      <div className="dash-card__head">
        <div>
          <h2 id="dash-today-title" className="dash-card__title">Nhịp học hôm nay</h2>
          <p className="dash-card__sub">Chọn một việc vừa sức để bắt đầu.</p>
        </div>
        <span className="dash-chip">{today.getDate()}/{today.getMonth() + 1}</span>
      </div>
      <ul className="dash-today__list">
        <li>
          <Link to="/app/study/review" className="dash-today__row">
            <span className="dash-today__icon"><Icon name="Repeat" size={16} aria-hidden="true" /></span>
            <span className="dash-today__text">
              <strong>
                {nhip.dangTai ? "Lịch ôn tập"
                  : queue === null ? "Lịch ôn tập"
                    : queue.length ? `Ôn ${queue.length} mục kiến thức` : "Không có mục nào đến hạn ôn"}
              </strong>
              <span>
                {nhip.dangTai ? "Đang tải…"
                  : queue === null ? "Chưa tải được hàng đợi ôn tập"
                    : queue.length ? `${queue[0].topic}${phut ? `, khoảng ${phut} phút` : ""}` : "Xem lịch ôn tháng này"}
              </span>
            </span>
            <Icon name="ChevronRight" size={16} aria-hidden="true" />
          </Link>
        </li>
        {tiepTuc && (
          <li>
            <button type="button" className="dash-today__row" onClick={() => onMo(dangHoc, tiepTuc.beMat || "studymap")}>
              <span className="dash-today__icon"><Icon name="BookOpen" size={16} aria-hidden="true" /></span>
              <span className="dash-today__text">
                <strong>Đọc tiếp {tenHienThi(dangHoc)}</strong>
                <span>{tiepTuc.nhanBeMat}, mở {tiepTuc.nhanThoiGian || "gần đây"}</span>
              </span>
              <Icon name="ChevronRight" size={16} aria-hidden="true" />
            </button>
          </li>
        )}
        <li>
          <Link to="/app/study/quiz/new" className="dash-today__row">
            <span className="dash-today__icon"><Icon name="ClipboardCheck" size={16} aria-hidden="true" /></span>
            <span className="dash-today__text">
              <strong>Tự kiểm tra kiến thức</strong>
              <span>Tạo quiz từ một tài liệu đã sẵn sàng</span>
            </span>
            <Icon name="ChevronRight" size={16} aria-hidden="true" />
          </Link>
        </li>
      </ul>
    </section>
  );
}

function TiepTucTaiLieu({ docs, onMo }) {
  if (!docs.length) return null;
  return (
    <section className="dash-block" aria-labelledby="dash-continue">
      <div className="dash-block__head">
        <div>
          <h2 id="dash-continue" className="dash-h2">Tiếp tục từ nơi bạn dừng lại</h2>
          <p className="dash-def">Mỗi tài liệu chỉ xuất hiện một lần.</p>
        </div>
        <Link to="/app/study" className="dash-link">Xem thư viện</Link>
      </div>
      <ul className="dash-docs">
        {docs.map((d) => {
          const tt = tiepTucHoc(d);
          const chang = hanhTrinhHoc(d);
          const daQua = chang.filter((c) => c.dat).length;
          const pct = Math.round((daQua / chang.length) * 100);
          const mo = coTheTiepTuc(d);
          return (
            <li key={d.document_id} className="dash-card dash-doc">
              <DocThumb doc={d} />
              <div className="dash-doc__body">
                <p className="dash-doc__title" title={tenHienThi(d)}>{tenHienThi(d)}</p>
                <p className="dash-doc__meta">{tt ? `${tt.nhanBeMat}, ${tt.nhanThoiGian || "gần đây"}` : "Chưa mở"}</p>
                <div className="dash-progress" role="img"
                  aria-label={`Hành trình học: đã qua ${daQua} trên ${chang.length} chặng`}>
                  <span style={{ width: `${pct}%` }} />
                </div>
                <div className="dash-doc__foot">
                  <span className="dash-doc__meta">Đã qua {daQua}/{chang.length} chặng</span>
                  <button type="button" className="btn-secondary dash-doc__go" disabled={!mo}
                    onClick={() => onMo(d, tt?.beMat || "studymap")}>
                    Học tiếp<span className="sr-only"> {tenHienThi(d)}</span>
                  </button>
                </div>
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

const ICON_HOAT_DONG = {
  attempt_submitted: "ClipboardCheck",
  document_uploaded: "Upload",
  document_opened: "BookOpen",
  mindmap_generated: "Network",
  summary_generated: "ScrollText",
};

function nhanThoiDiem(iso) {
  const t = new Date(iso);
  if (Number.isNaN(t.getTime())) return "";
  const homNay = localDate(new Date());
  const homQua = new Date(); homQua.setDate(homQua.getDate() - 1);
  if (localDate(t) === homNay) return "Hôm nay";
  if (localDate(t) === localDate(homQua)) return "Hôm qua";
  return `${t.getDate()}/${t.getMonth() + 1}`;
}

function HoatDongGanDay({ nhip, onThuLai }) {
  const items = nhip.recent;
  return (
    <section className="dash-card dash-card--flush" aria-labelledby="dash-recent">
      <div className="dash-card__head dash-card__head--rule">
        <h3 id="dash-recent" className="dash-card__title">Hoạt động gần đây</h3>
      </div>
      {nhip.dangTai ? (
        <div role="status"><span className="sr-only">Đang tải…</span><RecentSkeleton /></div>
      ) : items === null ? (
        <div className="dash-card__empty" role="alert">Chưa tải được hoạt động gần đây. <ThuLai onThuLai={onThuLai} /></div>
      ) : !items.length ? (
        <p className="dash-card__empty">Chưa có hoạt động nào. Mở một tài liệu hoặc làm một bài quiz để bắt đầu.</p>
      ) : (
        <ul className="dash-activity">
          {items.map((it, i) => {
            const noiDung = (
              <>
                <Icon name={ICON_HOAT_DONG[it.kind] || "FileText"} size={16} aria-hidden="true" />
                <span className="dash-activity__text">
                  <span className="dash-activity__title">{it.title}</span>
                  {it.subtitle && <span className="dash-activity__sub">{it.subtitle}</span>}
                </span>
                <span className="dash-activity__at">{nhanThoiDiem(it.at)}</span>
              </>
            );
            return (
              <li key={`${it.kind}-${it.at}-${i}`}>
                {it.link?.startsWith("/app")
                  ? <Link to={it.link} className="dash-activity__row">{noiDung}</Link>
                  : <div className="dash-activity__row">{noiDung}</div>}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

const THU = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"];

function TuanNay({ nhip, onThuLai }) {
  const w = nhip.weekly;
  const days = w?.days || [];
  // Minutes when the backend measured any (submitted quiz time only), else activity counts.
  const dungPhut = days.some((d) => d.minutes > 0);
  const gia = (d) => (dungPhut ? d.minutes : d.events) || 0;
  const max = Math.max(1, ...days.map(gia));
  const homNay = localDate(new Date());
  const dau = weekStart();
  const cuoi = new Date(dau); cuoi.setDate(cuoi.getDate() + 6);
  const donVi = dungPhut ? "phút" : "hoạt động";
  return (
    <section className="dash-card dash-card--flush" aria-labelledby="dash-week">
      <div className="dash-card__head dash-card__head--rule">
        <h3 id="dash-week" className="dash-card__title">{dungPhut ? "Thời gian học trong tuần" : "Hoạt động trong tuần"}</h3>
        <span className="dash-chip">{dau.getDate()}–{cuoi.getDate()}/{cuoi.getMonth() + 1}</span>
      </div>
      {nhip.dangTai ? (
        <div role="status"><span className="sr-only">Đang tải…</span><WeekSkeleton /></div>
      ) : !w ? (
        <div className="dash-card__empty" role="alert">Chưa tải được số liệu tuần này. <ThuLai onThuLai={onThuLai} /></div>
      ) : (
        <>
          <ol className="dash-week" aria-label={`${dungPhut ? "Số phút làm bài" : "Số hoạt động"} mỗi ngày trong tuần`}>
            {days.map((d, i) => (
              <li key={d.date} data-today={d.date === homNay ? "true" : undefined}>
                <span className="dash-week__bar" style={{ height: `${Math.max(gia(d) ? 8 : 0, (gia(d) / max) * 100)}%` }}
                  title={`${gia(d)} ${donVi}`} />
                <span className="dash-week__day">{THU[i]}</span>
                <span className="sr-only">: {gia(d)} {donVi}</span>
              </li>
            ))}
          </ol>
          <p className="dash-card__note">
            {dungPhut
              ? "Chỉ tính thời gian làm bài quiz đã nộp; đọc và hỏi đáp chưa được đo."
              : "Số lần mở tài liệu, hỏi đáp, tạo tóm tắt, sơ đồ và nộp bài mỗi ngày."}
          </p>
        </>
      )}
    </section>
  );
}

function ThuLai({ onThuLai }) {
  return <button type="button" className="dash-link" onClick={onThuLai}>Thử lại</button>;
}

function NutThuLai({ khungRef, onThuLai }) {
  return (
    <button type="button" className="btn-secondary text-small"
            onClick={() => { khungRef.current?.focus(); onThuLai(); }}>Thử lại</button>
  );
}

function KetQuaLuyenTap({ khungRef, tienDo, onThuLai }) {
  const ov = tienDo.overview;
  return (
    <section ref={khungRef} tabIndex={-1} className="dash-section" aria-labelledby="dash-practice"
             aria-busy={tienDo.dangTai || undefined}>
      <h2 id="dash-practice" className="dash-h2">Kết quả luyện tập</h2>
      {tienDo.dangTai ? (
        <div role="status"><span className="sr-only">Đang tải…</span><div aria-hidden="true" className="dash-stats">{[0, 1, 2].map((i) => <div key={i} className="flex flex-col gap-2"><SkeletonBar width={90} height={13} /><SkeletonBar width={120} height={26} /><SkeletonBar width="80%" height={13} /></div>)}</div></div>
      ) : !ov ? (
        <div className="dash-note dash-note--error" role="alert">
          <span>Chưa tải được số liệu luyện tập. Phần tài liệu ở trên vẫn dùng được.</span>
          <NutThuLai khungRef={khungRef} onThuLai={onThuLai} />
        </div>
      ) : !ov.attempt_count ? (
        <p className="dash-note">
          Chưa làm bài nào. Tạo một quiz từ tài liệu đã sẵn sàng để thấy kết quả ở đây.{" "}
          <Link to="/app/study/quiz/new" className="dash-link">Tạo quiz</Link>
        </p>
      ) : (
        <>
          <dl className="dash-stats">
            <div>
              <dt>Bài đã làm</dt>
              <dd className="dash-num">{ov.attempt_count}</dd>
              <dd className="dash-def">Mọi lần làm quiz, kể cả bài chưa chấm xong.</dd>
            </div>
            <div>
              <dt>Điểm trung bình</dt>
              <dd className="dash-num">
                {ov.average_percentage != null ? `${ov.average_percentage}% điểm` : "Chưa có bài chấm xong"}
              </dd>
              <dd className="dash-def">Chỉ tính các bài đã chấm xong.</dd>
            </div>
            {(ov.mastered_concept_count != null || ov.weak_concept_count != null) && <div>
              <dt>Khái niệm</dt>
              <dd className="dash-num">
                {ov.mastered_concept_count ?? 0} đã nắm, {ov.weak_concept_count ?? 0} cần củng cố
              </dd>
              <dd className="dash-def">Theo kết quả quiz mới nhất của từng khái niệm.</dd>
            </div>}
          </dl>
          <Link to="/app/study/progress" className="dash-link">Xem tiến độ từng khái niệm</Link>
        </>
      )}
    </section>
  );
}

function CanCungCo({ khungRef, tienDo, onThuLai }) {
  if (tienDo.concepts === null) {
    return tienDo.overview ? (
      <section className="dash-section" aria-labelledby="dash-weak">
        <h2 id="dash-weak" className="dash-h2">Cần củng cố</h2>
        <div className="dash-note dash-note--error" role="alert">
          <span>Chưa tải được danh sách khái niệm cần củng cố.</span>
          <NutThuLai khungRef={khungRef} onThuLai={onThuLai} />
        </div>
      </section>
    ) : null;
  }
  if (!tienDo.concepts.length) return null;
  return (
    <section className="dash-section" aria-labelledby="dash-weak">
      <h2 id="dash-weak" className="dash-h2">Cần củng cố</h2>
      <ul className="dash-list">
        {tienDo.concepts.slice(0, 4).map((c) => (
          <li key={c.concept_name}>
            <span className="dash-list__name">{c.concept_name}</span>
            <span className="dash-list__meta">
              {MASTERY_LABEL[c.status] || c.status}
              {c.attempt_count > 1 ? `, qua ${c.attempt_count} lần làm` : ""}
            </span>
          </li>
        ))}
      </ul>
      <div className="dash-actions">
        <Link to="/app/study/quiz/new" className="btn-secondary text-small">Luyện tập</Link>
        <Link to="/app/study/progress" className="dash-link">Xem tất cả khái niệm</Link>
      </div>
    </section>
  );
}

function BaiGanNhat({ khungRef, attempts, onThuLai }) {
  return (
    <section className="dash-section" aria-labelledby="dash-attempts">
      <h2 id="dash-attempts" className="dash-h2">Bài làm gần nhất</h2>
      {attempts === null ? (
        <div className="dash-note dash-note--error" role="alert">
          <span>Chưa tải được danh sách bài làm.</span>
          <NutThuLai khungRef={khungRef} onThuLai={onThuLai} />
        </div>
      ) : (
        <>
          <p className="dash-def">Tối đa {SO_BAI_GAN_NHAT} bài mới nhất, không phải toàn bộ lịch sử.</p>
          <ul className="dash-list">
            {attempts.map((a) => {
              const b = baiLam(a);
              const noiDung = (
                <>
                  <span className="dash-list__name">{a.quiz_title}</span>
                  <span className="dash-list__meta">
                    {b.loai}, {b.ketQua}
                    {a.submitted_at ? `, ${new Date(a.submitted_at).toLocaleDateString("vi-VN")}` : ""}
                  </span>
                </>
              );
              return (
                <li key={a.attempt_id}>
                  {b.den
                    ? <Link className="dash-list__row" to={b.den}>{noiDung}</Link>
                    : <div className="dash-list__row">{noiDung}</div>}
                </li>
              );
            })}
          </ul>
        </>
      )}
    </section>
  );
}

// Library-dependent blocks only (hero, today, stats, continue). The rhythm and practice blocks
// keep their real headings and draw their own placeholders.
function TopSkeleton() {
  return (
    <div aria-hidden="true">
      <div className="dash-top mb-6">
        <div className="dash-card p-6 sm:p-8 sm:min-h-[300px] flex items-center gap-6">
          <div className="flex-1 min-w-0 flex flex-col gap-3">
            <SkeletonBar width={160} height={13} />
            <SkeletonBar width="74%" height={28} />
            <SkeletonBar width="90%" height={15} className="mt-1" />
            <SkeletonBar width="64%" height={15} />
            <SkeletonBar width={180} height={44} radius={8} className="mt-3" />
          </div>
          <SkeletonCircle size={170} className="hidden sm:block" />
        </div>

        <div className="dash-card">
          <div className="dash-card__head">
            <div className="flex-1 flex flex-col gap-2">
              <SkeletonBar width={150} height={18} />
              <SkeletonBar width={190} height={14} />
            </div>
            <SkeletonBar width={44} height={24} radius={6} />
          </div>
          <div className="dash-today__list flex flex-col gap-1">
            {[0, 1, 2].map((i) => (
              <div key={i} className="dash-today__row">
                <SkeletonBar width={36} height={36} radius={8} className="shrink-0" />
                <div className="flex-1 min-w-0 flex flex-col gap-2">
                  <SkeletonBar width={`${60 + i * 10}%`} height={15} />
                  <SkeletonBar width="48%" height={13} />
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      <SkeletonStatRow count={4} />

      <div className="dash-block">
        <div className="dash-block__head">
          <SkeletonBar width={160} height={22} />
          <SkeletonBar width={90} height={18} />
        </div>
        <div className="dash-docs">
          {[0, 1].map((i) => (
            <div key={i} className="dash-card dash-doc">
              <SkeletonBar width={52} height={68} radius={8} className="shrink-0" />
              <div className="dash-doc__body flex flex-col gap-2.5">
                <SkeletonBar width="72%" height={16} />
                <SkeletonBar width="48%" height={13} />
                <SkeletonBar width="100%" height={4} radius={999} className="mt-2" />
              </div>
            </div>
          ))}
        </div>
      </div>

    </div>
  );
}

function RecentSkeleton() {
  return (
    <div aria-hidden="true">
      {[0, 1, 2].map((i) => (
        <div key={i} className="dash-activity__row border-t first:border-t-0" style={{ borderColor: "var(--border-color)" }}>
          <SkeletonBar width={36} height={36} radius={8} className="shrink-0" />
          <div className="flex-1 flex flex-col gap-2">
            <SkeletonBar width={`${56 + i * 12}%`} height={14} />
            <SkeletonBar width="42%" height={13} />
          </div>
        </div>
      ))}
    </div>
  );
}

function WeekSkeleton() {
  return (
    <div aria-hidden="true" className="grid grid-cols-7 gap-2.5 items-end h-[140px] px-6 pt-6 pb-4">
      {[42, 68, 54, 88, 60, 76, 48].map((h, i) => (
        <SkeletonBar key={i} width={24} height={h} radius="4px 4px 2px 2px" className="mx-auto" />
      ))}
    </div>
  );
}
