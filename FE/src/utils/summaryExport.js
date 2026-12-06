// V93-F1 (N6): a summary as plain text, for copy, save-to-note and a TXT download.
// Client-side only: nothing is sent to the server.

const LENGTH_LABELS = { short: "Ngắn", medium: "Vừa", detailed: "Chi tiết" };

const STUDY_BLOCKS = [
  ["key_concepts", "Khái niệm then chốt"],
  ["definitions", "Định nghĩa"],
  ["formulas", "Công thức"],
  ["examples", "Ví dụ"],
  ["common_mistakes", "Lỗi thường gặp"],
];

const list = (items) => (Array.isArray(items) ? items : []).map((it) => `- ${String(it)}`);

/** Plain text of a normalized summary record (normalizeSummaryRecord), in the order it is shown. */
export function summaryToText(rec) {
  if (!rec) return "";
  const lines = [rec.title || "Tóm tắt tài liệu"];
  const meta = [
    rec.sources?.length ? `Nguồn: ${rec.sources.join(", ")}` : null,
    LENGTH_LABELS[rec.lengthMode] ? `Độ dài: ${LENGTH_LABELS[rec.lengthMode]}` : null,
  ].filter(Boolean);
  if (meta.length) lines.push(meta.join(" · "));

  if (!rec.sections?.length) return `${lines.join("\n")}\n\n${rec.legacyMd || "Không có tóm tắt."}\n`;

  if (rec.overview) lines.push("", "Tổng quan", rec.overview);
  for (const s of rec.sections) {
    lines.push("", s.title || "Mục");
    if (s.sourceStems?.length) lines.push(`Nguồn: ${s.sourceStems.join(", ")}`);
    lines.push(s.summary || "(Mục này chưa tóm tắt được.)");
    lines.push(...list(s.key_points));
  }
  if (rec.entities?.length) lines.push("", `Khái niệm then chốt: ${rec.entities.join(", ")}`);

  const study = rec.mode === "study" ? rec.study : null;
  if (study) {
    lines.push("", "Ôn tập");
    for (const [key, title] of STUDY_BLOCKS) {
      if (Array.isArray(study[key]) && study[key].length) lines.push("", title, ...list(study[key]));
    }
    if (Array.isArray(study.self_check) && study.self_check.length) {
      lines.push("", "Tự kiểm tra");
      study.self_check.forEach((q, i) => {
        const text = typeof q === "string" ? q : q?.q;
        lines.push(`${i + 1}. ${text}${q?.a_hint ? ` (gợi ý: ${q.a_hint})` : ""}`);
      });
    }
    if (Array.isArray(study.recommended_review) && study.recommended_review.length) {
      lines.push("", "Nên ôn lại");
      for (const r of study.recommended_review) {
        lines.push(`- ${r?.title || r?.section_title || "Mục"}${r?.page != null ? ` · trang ${r.page}` : ""}${r?.reason ? ` — ${r.reason}` : ""}`);
      }
    }
  }
  return `${lines.join("\n")}\n`;
}

/** "Tóm tắt - <title>.txt": Vietnamese letters kept, characters Windows/macOS refuse replaced. */
export function summaryFileName(rec) {
  const title = [...String(rec?.title || "")]
    .map((c) => (c.charCodeAt(0) < 32 ? "-" : c))
    .join("")
    .replace(/[\\/:*?"<>|]/g, "-")
    .replace(/\s+/g, " ")
    .replace(/^[\s.-]+|[\s.-]+$/g, "")
    .slice(0, 80)
    .trim();
  return title ? `Tóm tắt - ${title}.txt` : "Tóm tắt.txt";
}

/** UTF-8 with a byte-order mark: Notepad and Excel then read Vietnamese text correctly. */
export function summaryTxtBlob(text) {
  return new Blob(["﻿", text], { type: "text/plain;charset=utf-8" });
}

export function downloadSummaryTxt(rec) {
  const url = URL.createObjectURL(summaryTxtBlob(summaryToText(rec)));
  const a = document.createElement("a");
  a.href = url;
  a.download = summaryFileName(rec);
  document.body.appendChild(a);
  try {
    a.click();
  } finally {
    a.remove();
    URL.revokeObjectURL(url);
  }
}
