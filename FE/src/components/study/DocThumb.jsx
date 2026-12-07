import { tenHienThi } from "../../utils/thuVienTaiLieu";

/** Two to four letters naming the document: the initials of its first words ("Giáo trình Hệ
 * điều hành" -> "GTH"), or the file type when the title gives nothing. */
export function maTaiLieu(doc) {
  const words = tenHienThi(doc).normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/đ/gi, "d")
    .split(/[^A-Za-z0-9]+/).filter(Boolean);
  const code = words.slice(0, 3).map((w) => w[0]).join("").toUpperCase();
  return code || String(doc?.file_type || "DOC").toUpperCase().slice(0, 4);
}

/** V7 document thumbnail (reference design): a small page with the document's code and a gold
 * arc. Decorative: the title next to it names the document. */
export default function DocThumb({ doc, size = "md" }) {
  return (
    <span className={`doc-thumb doc-thumb--${size}`} aria-hidden="true">
      <span className="doc-thumb__code">{maTaiLieu(doc)}</span>
      <span className="doc-thumb__arc" />
      <span className="doc-thumb__mark">StudyMap</span>
    </span>
  );
}
