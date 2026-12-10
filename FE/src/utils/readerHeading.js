// Reader (Đọc nguồn): the section heading is drawn by the reader, and the extracted text of the
// section's first chunk often starts with the same heading again ("Phân loại" then "## Phân loại").
// Drop that first line only when it says exactly the same thing; a different line stays.

const chuan = (s) => String(s || "")
  .normalize("NFC")
  .replace(/^\s{0,3}#{1,6}\s+/, "") // markdown heading marks
  .trim()
  .replace(/^([*_`]+)(.*?)\1$/, "$2") // emphasis wrapping the whole line (**x**, _x_, `x`) only
  .replace(/\s+/g, " ")
  .replace(/[\s:.\-–—]+$/, "") // trailing punctuation
  .trim()
  .toLocaleLowerCase("vi");

/** `text` without its first non-empty line when that line repeats `title`. */
export function boTieuDeTrung(text, title) {
  const t = chuan(title);
  if (!t || typeof text !== "string") return text;
  const m = text.match(/^(\s*)([^\n]*)(\n|$)/);
  if (!m || chuan(m[2]) !== t) return text;
  return text.slice(m[0].length).replace(/^\s*\n/, "");
}
