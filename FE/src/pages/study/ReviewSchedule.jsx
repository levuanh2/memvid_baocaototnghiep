import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import StudyShell from "../../components/study/StudyShell";
import { SkeletonBar, SkeletonCircle } from "../../components/study/StudySkeleton";
import { Icon } from "../../components/ui/Icon";
import { toast } from "../../components/ui/Toaster";
import { getReviewCalendar, getReviewQueue, localDate, markReviewed, rescheduleReview } from "../../utils/v7Api";
import { moTaLoi } from "../../utils/studyApi";
import { REVIEW_CHANGED } from "../../study/useReviewQueueCount";
import "./dashboard.css";
import "./reviewSchedule.css";

// V7 Ôn tập (owner, 2026-12-07): the review queue due now and this month's review calendar,
// from /api/review/{queue,calendar}. Marking an item reviewed schedules its next review
// (+1, +3, +7, +14, +30 days, server side).

const NHAN_TRANG_THAI = {
  critical_gap: "Ưu tiên",
  review_needed: "Đến hạn",
  light_review: "Ôn nhẹ",
};
const THU = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"];

export default function ReviewSchedule() {
  const [hangDoi, setHangDoi] = useState({ dangTai: true, loi: null, items: [] });
  const [thang, setThang] = useState(() => { const d = new Date(); return { y: d.getFullYear(), m: d.getMonth() }; });
  const [lich, setLich] = useState({ dangTai: true, loi: null, days: [] });
  const [dangLuu, setDangLuu] = useState(null);
  // Flip-card session: index into the queue, null when closed. "Đã ôn" removes the item, so
  // the same index then points at the next one; "Để sau" moves the index on.
  const [phien, setPhien] = useState(null);
  const [doiLich, setDoiLich] = useState(null); // { id, ngay } while the date picker is open
  const luot = useRef(0);
  // One Idempotency-Key per item until the server confirms it: a retry after a lost response
  // (even past midnight) reuses it, so one review never advances the spacing twice.
  const khoaOn = useRef(new Map());

  const taiHangDoi = useCallback(async () => {
    setHangDoi((h) => ({ ...h, dangTai: true, loi: null }));
    try {
      setHangDoi({ dangTai: false, loi: null, items: await getReviewQueue() });
    } catch (e) {
      setHangDoi({ dangTai: false, loi: moTaLoi(e, "Không tải được hàng đợi ôn tập."), items: [] });
    }
  }, []);

  const taiLich = useCallback(async (y, m) => {
    const l = ++luot.current;
    setLich((c) => ({ ...c, dangTai: true, loi: null }));
    try {
      const days = await getReviewCalendar(y, m);
      if (l === luot.current) setLich({ dangTai: false, loi: null, days });
    } catch (e) {
      if (l === luot.current) setLich({ dangTai: false, loi: moTaLoi(e, "Không tải được lịch ôn."), days: [] });
    }
  }, []);

  useEffect(() => { taiHangDoi(); }, [taiHangDoi]);
  useEffect(() => { taiLich(thang.y, thang.m); }, [taiLich, thang]);

  const daOn = async (item) => {
    setDangLuu(item.id);
    try {
      if (!khoaOn.current.has(item.id)) khoaOn.current.set(item.id, `review-${item.id}-${localDate(new Date())}-${Date.now()}`);
      await markReviewed(item.id, khoaOn.current.get(item.id));
      khoaOn.current.delete(item.id);
      setHangDoi((h) => ({ ...h, items: h.items.filter((i) => i.id !== item.id) }));
      window.dispatchEvent(new Event(REVIEW_CHANGED));
      taiLich(thang.y, thang.m);
      toast(`Đã ôn “${item.topic}”. Lần ôn tiếp theo đã được xếp lịch.`, { type: "success" });
    } catch (e) {
      toast(moTaLoi(e, "Chưa lưu được lần ôn này. Thử lại."), { type: "error" });
    } finally {
      setDangLuu(null);
    }
  };

  const luuLich = async () => {
    const { id, ngay } = doiLich;
    const item = hangDoi.items.find((i) => i.id === id);
    setDangLuu(id);
    try {
      await rescheduleReview(id, ngay);
      setDoiLich(null);
      setHangDoi((h) => ({ ...h, items: h.items.filter((i) => i.id !== id) }));
      window.dispatchEvent(new Event(REVIEW_CHANGED));
      taiLich(thang.y, thang.m);
      const [y, m, d] = ngay.split("-");
      toast(`Đã dời “${item?.topic || "mục ôn"}” sang ${d}/${m}/${y}.`, { type: "success" });
    } catch (e) {
      toast(moTaLoi(e, "Chưa đổi được lịch ôn. Thử lại."), { type: "error" });
    } finally {
      setDangLuu(null);
    }
  };

  const items = hangDoi.items;
  const phut = items.reduce((s, i) => s + (Number(i.est_minutes) || 0), 0);
  const ngayMai = (() => { const d = new Date(); d.setDate(d.getDate() + 1); return localDate(d); })();
  const ngayToiDa = (() => { const d = new Date(); d.setDate(d.getDate() + 365); return localDate(d); })();

  return (
    <StudyShell
      eyebrow="Gặp lại kiến thức đúng lúc"
      title="Ôn một chút, nhớ lâu hơn"
      crumb="Ôn tập"
      subtitle="Không cần ôn tất cả. Bắt đầu từ phần đang cần củng cố."
      backTo="/app/study/dashboard"
      backLabel="Tổng quan"
      loading={hangDoi.dangTai}
      skeleton={<ReviewScheduleSkeleton />}
      error={hangDoi.loi}
      onRetry={taiHangDoi}
    >
      <div className="rv-layout">
        <div className="rv-main">
          <section className="rv-hero" aria-labelledby="rv-hero-title">
            <div className="flex-1 min-w-0">
              <p className="rv-eyebrow">Phiên ôn hôm nay</p>
              <h2 id="rv-hero-title" className="rv-hero__title">
                {items.length
                  ? <>{phut ? `${phut} phút cho` : "Ôn"} {items.length} khái niệm cần củng cố.</>
                  : "Hôm nay không có mục nào đến hạn."}
              </h2>
              <p className="rv-hero__body">
                {items.length
                  ? "Tự trả lời trước, rồi mở lại đoạn nguồn để kiểm tra cách hiểu."
                  : "Làm một bài quiz để StudyMap biết khái niệm nào cần ôn và xếp lịch cho bạn."}
              </p>
              {items.length > 0 ? (
                <button type="button" className="btn-seal rv-hero__cta" onClick={() => setPhien(0)}
                  aria-controls="rv-session" aria-expanded={phien != null}>
                  <Icon name="Play" size={16} aria-hidden="true" /> Bắt đầu phiên ôn
                </button>
              ) : (
                <Link to="/app/study/quiz/new" className="btn-seal rv-hero__cta">
                  <Icon name="ClipboardCheck" size={16} aria-hidden="true" /> Làm một bài quiz
                </Link>
              )}
            </div>
            <span className="rv-hero__badge" aria-hidden="true"><Icon name="Repeat" size={30} /></span>
          </section>

          {phien != null && (
            <PhienLatThe items={items} viTri={phien} dangLuu={dangLuu}
              onDaOn={daOn} onDeSau={() => setPhien((p) => p + 1)} onDong={() => setPhien(null)} />
          )}

          <section id="rv-queue" className="rv-card" aria-labelledby="rv-queue-title">
            <div className="rv-card__head">
              <h2 id="rv-queue-title" className="rv-card__title">Hàng đợi ôn tập</h2>
              <span className="rv-chip">{items.length} mục</span>
            </div>
            {!items.length ? (
              <p className="rv-empty">Không có mục nào đến hạn. Các mục mới xuất hiện ở đây khi tới ngày ôn.</p>
            ) : (
              <ul className="rv-queue">
                {items.map((it) => (
                  <li key={it.id}>
                    <span className="rv-queue__icon"><Icon name="Repeat" size={16} aria-hidden="true" /></span>
                    <span className="rv-queue__text">
                      {/* The review guide lives under the attempt that produced the plan. */}
                      {it.attempt_id
                        ? <Link to={`/app/study/review/${encodeURIComponent(it.attempt_id)}`} className="rv-queue__topic">{it.topic}</Link>
                        : <span className="rv-queue__topic">{it.topic}</span>}
                      <span className="rv-queue__doc">{it.document_title}</span>
                    </span>
                    <span className="rv-queue__meta">
                      {it.est_minutes ? <span>{it.est_minutes} phút</span> : null}
                      <span className="rv-tag" data-status={it.status}>{NHAN_TRANG_THAI[it.status] || "Đến hạn"}</span>
                    </span>
                    <span className="rv-queue__actions">
                      <button type="button" className="btn-secondary rv-queue__done" disabled={dangLuu === it.id}
                        onClick={() => daOn(it)}>
                        <Icon name="Check" size={14} aria-hidden="true" />
                        {dangLuu === it.id ? "Đang lưu…" : "Đã ôn"}
                        <span className="sr-only"> {it.topic}</span>
                      </button>
                      <button type="button" className="btn-secondary rv-queue__move"
                        aria-expanded={doiLich?.id === it.id} aria-controls={`rv-move-${it.id}`}
                        onClick={() => setDoiLich(doiLich?.id === it.id ? null : { id: it.id, ngay: ngayMai })}>
                        <Icon name="Calendar" size={14} aria-hidden="true" /> Điều chỉnh lịch
                        <span className="sr-only"> {it.topic}</span>
                      </button>
                    </span>
                    {doiLich?.id === it.id && (
                      <form id={`rv-move-${it.id}`} className="rv-move"
                        onSubmit={(e) => { e.preventDefault(); luuLich(); }}>
                        <label htmlFor={`rv-move-date-${it.id}`}>Ôn lại vào ngày</label>
                        <input id={`rv-move-date-${it.id}`} type="date" required min={ngayMai} max={ngayToiDa}
                          value={doiLich.ngay} onChange={(e) => setDoiLich({ id: it.id, ngay: e.target.value })} />
                        <button type="submit" className="btn-seal" disabled={dangLuu === it.id}>
                          {dangLuu === it.id ? "Đang lưu…" : "Lưu lịch"}
                        </button>
                        <button type="button" className="btn-secondary" onClick={() => setDoiLich(null)}>Hủy</button>
                      </form>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>

        <aside className="rv-side">
          <LichThang thang={thang} setThang={setThang} lich={lich} onThuLai={() => taiLich(thang.y, thang.m)} />
          <section className="rv-card rv-why" aria-labelledby="rv-why-title">
            <h2 id="rv-why-title" className="rv-why__title">
              <Icon name="Lightbulb" size={18} aria-hidden="true" /> Vì sao tự trả lời trước?
            </h2>
            <p>
              Cố gắng nhớ lại giúp bạn nhận ra phần còn vướng. Đọc đáp án sau để kiểm tra cách hiểu,
              rồi bấm “Đã ôn” để StudyMap giãn lần ôn tiếp theo.
            </p>
          </section>
        </aside>
      </div>
    </StudyShell>
  );
}

function ReviewScheduleSkeleton() {
  return (
    <div className="rv-layout" aria-hidden="true">
      <div className="rv-main">
        <div className="rv-card p-6 sm:p-8 flex items-center gap-6">
          <div className="flex-1 min-w-0 flex flex-col gap-3">
            <SkeletonBar width={130} height={12} />
            <SkeletonBar width="78%" height={26} />
            <SkeletonBar width="86%" height={15} />
            <SkeletonBar width={176} height={44} radius={8} className="mt-2" />
          </div>
          <SkeletonCircle size={84} className="hidden sm:block" />
        </div>
        <div className="rv-card">
          <div className="rv-card__head">
            <SkeletonBar width={160} height={18} />
            <SkeletonBar width={52} height={24} radius={6} />
          </div>
          {[0, 1, 2].map((i) => (
            <div key={i} className="flex flex-wrap items-center gap-3.5 px-4 sm:px-6 py-4 border-t first:border-t-0"
              style={{ borderColor: "var(--border-color)" }}>
              <SkeletonBar width={40} height={40} radius={8} className="shrink-0" />
              <div className="flex-1 min-w-[160px] flex flex-col gap-2">
                <SkeletonBar width={`${54 + i * 11}%`} height={15} />
                <SkeletonBar width="40%" height={13} />
              </div>
              <div className="flex gap-2">
                <SkeletonBar width={82} height={40} radius={8} />
                <SkeletonBar width={118} height={40} radius={8} />
              </div>
            </div>
          ))}
        </div>
      </div>
      <div className="rv-side">
        <div className="rv-card rv-cal pb-4 flex flex-col gap-3">
          <SkeletonBar width={120} height={17} />
          <SkeletonBar width="100%" height={32} />
          <SkeletonBar width="100%" height={220} radius={8} />
          <SkeletonBar width="85%" height={14} className="mt-2" />
        </div>
        <div className="rv-card rv-why flex flex-col gap-3">
          <SkeletonBar width={180} height={16} />
          <SkeletonBar width="100%" height={14} />
          <SkeletonBar width="90%" height={14} />
          <SkeletonBar width="65%" height={14} />
        </div>
      </div>
    </div>
  );
}

function LichThang({ thang, setThang, lich, onThuLai }) {
  const { y, m } = thang;
  const homNay = localDate(new Date());
  const theoNgay = useMemo(() => new Map(lich.days.map((d) => [d.date, d.count])), [lich.days]);
  const soNgay = new Date(y, m + 1, 0).getDate();
  const lech = (new Date(y, m, 1).getDay() + 6) % 7; // Monday first
  const o = [...Array(lech).fill(null), ...Array.from({ length: soNgay }, (_, i) => i + 1)];
  const doi = (delta) => setThang(({ y: yy, m: mm }) => {
    const d = new Date(yy, mm + delta, 1);
    return { y: d.getFullYear(), m: d.getMonth() };
  });
  const tenThang = `Tháng ${m + 1}, ${y}`;
  const tong = lich.days.reduce((s, d) => s + d.count, 0);
  return (
    <section className="rv-card rv-cal" aria-labelledby="rv-cal-title">
      <h2 id="rv-cal-title" className="rv-card__title">Lịch ôn</h2>
      <div className="rv-cal__nav">
        <button type="button" className="icon-btn" onClick={() => doi(-1)} aria-label="Tháng trước">
          <Icon name="ChevronLeft" size={16} aria-hidden="true" />
        </button>
        <span className="rv-cal__month" aria-live="polite">{tenThang}</span>
        <button type="button" className="icon-btn" onClick={() => doi(1)} aria-label="Tháng sau">
          <Icon name="ChevronRight" size={16} aria-hidden="true" />
        </button>
      </div>
      {lich.loi ? (
        <div className="rv-empty" role="alert">
          {lich.loi} <button type="button" className="dash-link" onClick={onThuLai}>Thử lại</button>
        </div>
      ) : (
        <table className="rv-cal__grid" aria-label={`Lịch ôn ${tenThang}`} aria-busy={lich.dangTai || undefined}>
          <thead><tr>{THU.map((t) => <th key={t} scope="col">{t}</th>)}</tr></thead>
          <tbody>
            {Array.from({ length: Math.ceil(o.length / 7) }, (_, r) => (
              <tr key={r}>
                {Array.from({ length: 7 }, (_, c) => {
                  const ngay = o[r * 7 + c];
                  if (!ngay) return <td key={c} />;
                  const key = `${y}-${String(m + 1).padStart(2, "0")}-${String(ngay).padStart(2, "0")}`;
                  const so = theoNgay.get(key) || 0;
                  return (
                    <td key={c} data-today={key === homNay ? "true" : undefined} data-has={so ? "true" : undefined}>
                      <span className="rv-cal__day">{ngay}</span>
                      {so > 0 && <span className="rv-cal__dot" aria-hidden="true" />}
                      {so > 0 && <span className="sr-only">: {so} mục ôn</span>}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <div className="rv-cal__foot">
        <span>{new Date().toLocaleDateString("vi-VN")}</span>
        <span>{lich.dangTai ? "Đang tải…" : `${tong} lượt ôn trong tháng`}</span>
      </div>
    </section>
  );
}

// One due item at a time: recall first (front), then flip to the reason and the review tasks
// the plan stored (back). Older queue responses without reason/review_tasks still flip, to a
// link to the full review guide.
function PhienLatThe({ items, viTri, dangLuu, onDaOn, onDeSau, onDong }) {
  const [lat, setLat] = useState(false);
  const it = items[viTri];
  const tieuDe = useRef(null);
  const matSau = useRef(null);
  useEffect(() => { setLat(false); tieuDe.current?.focus(); }, [it?.id]);
  // "Lật thẻ" disappears when pressed; move focus to the back so keyboard and screen-reader
  // users land on what was revealed (Codex review P2).
  const latThe = () => { setLat(true); requestAnimationFrame(() => matSau.current?.focus()); };

  if (!it) {
    return (
      <section id="rv-session" className="rv-card rv-session" aria-labelledby="rv-session-title">
        <h2 id="rv-session-title" ref={tieuDe} tabIndex={-1} className="rv-card__title">
          {items.length ? "Đã xem hết thẻ trong phiên này." : "Xong phiên ôn hôm nay."}
        </h2>
        <p className="rv-session__hint">
          {items.length ? `Còn ${items.length} mục để sau trong hàng đợi bên dưới.` : "Lần ôn tiếp theo đã được xếp lịch."}
        </p>
        <button type="button" className="btn-secondary" onClick={onDong}>Đóng phiên ôn</button>
      </section>
    );
  }
  const tasks = Array.isArray(it.review_tasks) ? it.review_tasks : [];
  return (
    <section id="rv-session" className="rv-card rv-session" aria-labelledby="rv-session-title">
      <div className="rv-card__head">
        <p className="rv-eyebrow">Thẻ {viTri + 1}/{items.length}</p>
        <button type="button" className="icon-btn" onClick={onDong} aria-label="Đóng phiên ôn">
          <Icon name="X" size={16} aria-hidden="true" />
        </button>
      </div>
      <div className="rv-flip" data-flipped={lat ? "true" : undefined}>
        <div className="rv-flip__face rv-flip__front" aria-hidden={lat || undefined}>
          <h2 id="rv-session-title" ref={tieuDe} tabIndex={-1} className="rv-flip__topic">{it.topic}</h2>
          <p className="rv-session__doc">{it.document_title}</p>
          <p className="rv-session__hint">Tự nhớ lại trước: khái niệm này nói gì, dùng khi nào? Rồi lật thẻ để kiểm tra.</p>
        </div>
        <div ref={matSau} tabIndex={-1} role="group" aria-label={`Mặt sau: ${it.topic}`}
          className="rv-flip__face rv-flip__back" aria-hidden={!lat || undefined}>
          {it.reason && <p className="rv-session__reason">{it.reason}</p>}
          {tasks.length > 0 && (
            <ul className="rv-session__tasks">{tasks.map((t, i) => <li key={i}>{t}</li>)}</ul>
          )}
          {it.attempt_id && (
            <Link to={`/app/study/review/${encodeURIComponent(it.attempt_id)}`} className="dash-link" tabIndex={lat ? 0 : -1}>
              Mở hướng dẫn ôn đầy đủ
            </Link>
          )}
        </div>
      </div>
      <div className="rv-session__actions">
        {!lat ? (
          <button type="button" className="btn-seal" onClick={latThe}>
            <Icon name="RotateCcw" size={16} aria-hidden="true" /> Lật thẻ
          </button>
        ) : (
          <button type="button" className="btn-seal" disabled={dangLuu === it.id} onClick={() => onDaOn(it)}>
            <Icon name="Check" size={16} aria-hidden="true" /> {dangLuu === it.id ? "Đang lưu…" : "Đã ôn"}
          </button>
        )}
        <button type="button" className="btn-secondary" onClick={onDeSau}>Để sau</button>
      </div>
    </section>
  );
}
