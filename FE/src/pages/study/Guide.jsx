import { Link } from "react-router-dom";
import StudyShell from "../../components/study/StudyShell";
import { Icon } from "../../components/ui/Icon";

// V7 gap F4: trang huong dan tinh (/app/guide) mo ta 5 buoc cua mot phien hoc that, khong goi API.
const STEPS = [
  {
    number: "01",
    icon: "Upload",
    title: "Tải tài liệu lên thư viện",
    body: "Đưa giáo trình, bài giảng PDF, DOCX, TXT hoặc ảnh vào Thư viện để StudyMap lập chỉ mục và phân loại theo bộ sưu tập.",
    to: "/app/study",
    cta: "Mở Thư viện",
  },
  {
    number: "02",
    icon: "MessageCircle",
    title: "Hỏi đáp gắn dẫn chứng",
    body: "Chọn tài liệu làm nguồn trong Không gian học, đặt câu hỏi và bấm vào số trích dẫn để xem lại đúng đoạn gốc.",
    to: "/app",
    cta: "Vào Không gian học",
  },
  {
    number: "03",
    icon: "Network",
    title: "Xem bản đồ kiến thức và tạo sơ đồ tư duy",
    body: "Theo dõi tóm tắt, Bản đồ kiến thức của từng tài liệu hoặc dựng Sơ đồ tư duy để nối các khái niệm với nhau.",
    to: "/app/study",
    cta: "Xem Thư viện",
  },
  {
    number: "04",
    icon: "ClipboardCheck",
    title: "Luyện tập để tự kiểm tra",
    body: "Tạo bài quiz từ chính tài liệu đang học, nộp bài để hệ thống chấm và giải thích những câu còn nhầm.",
    to: "/app/study/quiz/new",
    cta: "Tạo bài luyện tập",
  },
  {
    number: "05",
    icon: "Repeat",
    title: "Ôn tập theo lịch",
    body: "Xem danh sách mục đến hạn từ lỗ hổng kiến thức và đánh dấu đã ôn để tự động dời lịch theo nhịp 1, 3, 7, 14, 30 ngày.",
    to: "/app/study/review",
    cta: "Mở lịch ôn tập",
  },
];

export default function Guide() {
  return (
    <StudyShell
      eyebrow="Làm quen với StudyMap"
      title="Hướng dẫn bắt đầu"
      subtitle="Năm bước của một phiên học có dẫn chứng từ chính tài liệu của bạn."
      backTo="/app/study/dashboard"
      backLabel="Tổng quan"
      crumb="Hướng dẫn"
      width="max-w-[960px]"
    >
      <ol className="grid grid-cols-1 gap-4">
        {STEPS.map((step) => (
          <li
            key={step.number}
            className="surface-card flex flex-col sm:flex-row sm:items-center gap-4 p-5 sm:p-6"
          >
            <div className="flex items-center gap-3.5 sm:self-start shrink-0">
              <span
                className="font-mono text-small font-bold px-2.5 py-1 rounded-lg"
                style={{ background: "var(--brand-soft)", color: "var(--accent)" }}
              >
                {step.number}
              </span>
              <span
                className="inline-flex items-center justify-center w-10 h-10 rounded-lg"
                style={{ background: "var(--bg-elevated)", color: "var(--text-primary)" }}
              >
                <Icon name={step.icon} size={18} aria-hidden="true" />
              </span>
            </div>

            <div className="min-w-0 flex-1">
              <h2 className="font-display text-h4 font-semibold text-text-primary">
                {step.title}
              </h2>
              <p className="mt-1 text-small text-text-secondary leading-relaxed">
                {step.body}
              </p>
            </div>

            <div className="shrink-0">
              <Link
                to={step.to}
                className="btn-secondary min-h-[44px] inline-flex items-center gap-2 text-small w-full sm:w-auto justify-center"
              >
                <span>{step.cta}</span>
                <Icon name="ArrowRight" size={15} aria-hidden="true" />
              </Link>
            </div>
          </li>
        ))}
      </ol>
    </StudyShell>
  );
}
