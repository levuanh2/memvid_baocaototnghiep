import "./statRow.css";

/**
 * V7 four-stat row (reference: dashboard and progress). Every value comes from a real API;
 * `null` means "not loaded or failed" and shows a dash with the reason, never a made-up zero.
 *
 * stats: from tinhSoLieu() in utils/tienDoHoc.js.
 */
export default function StatRow({ stats, loading = false }) {
  const o = [
    { id: "documents", nhan: "Tài liệu trong thư viện", gia: stats.documents, donVi: "" },
    { id: "week", nhan: "Thời gian làm bài tuần này", gia: stats.weekMinutes, donVi: " phút" },
    { id: "due", nhan: "Mục cần ôn hôm nay", gia: stats.dueToday, donVi: "" },
    {
      id: "mastery", nhan: "Điểm trung bình bài đã chấm",
      gia: stats.averagePercentage == null ? null : Math.round(stats.averagePercentage), donVi: "%",
      trong: stats.noGradedYet ? "Chưa có bài chấm xong" : null,
    },
  ];
  return (
    <dl className="stat-row" aria-busy={loading || undefined}>
      {o.map((s) => (
        <div key={s.id} className="stat-row__item" data-stat={s.id}>
          <dt className="stat-row__label">{s.nhan}</dt>
          <dd className="stat-row__value">
            {loading ? "…" : s.gia == null ? <span className="stat-row__none">{s.trong || "Chưa tải được"}</span>
              : `${s.gia}${s.donVi}`}
          </dd>
        </div>
      ))}
    </dl>
  );
}
