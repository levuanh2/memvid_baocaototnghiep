import { useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowDown,
  ArrowRight,
  BookOpen,
  CheckCircle2,
  CheckSquare,
  FileText,
  GitBranch,
  Layers,
  MessageSquareQuote,
  Moon,
  Network,
  NotebookPen,
  Quote,
  ShieldCheck,
  Sparkles,
  Sun,
  Target,
  Upload,
} from "lucide-react";
import { useAuth } from "../auth/useAuth";
import BrandMark from "../components/ui/BrandMark";
import { useTheme } from "../hooks/useTheme";
import "./landing.css";

const HERO_MODES = [
  { id: "map", label: "Sơ đồ kiến thức", Icon: Network },
  { id: "chat", label: "Hỏi có dẫn chứng", Icon: MessageSquareQuote },
  { id: "quiz", label: "Luyện tập", Icon: CheckSquare },
];

const HERO_STRIP = [
  { Icon: FileText, label: "PDF, DOCX và văn bản" },
  { Icon: Quote, label: "Câu trả lời gắn nguồn" },
  { Icon: Network, label: "Sơ đồ tư duy có cấu trúc" },
  { Icon: CheckSquare, label: "Tự kiểm tra & ôn tập" },
];

const STUDY_STEPS = [
  {
    num: "01",
    Icon: Upload,
    title: "Mang tài liệu vào",
    body: "Tải tài liệu lên Thư viện học tập (PDF, DOCX, TXT) hoặc dán nội dung bài giảng để sắp xếp theo môn học.",
  },
  {
    num: "02",
    Icon: MessageSquareQuote,
    title: "Hỏi để hiểu sâu",
    body: "Trao đổi với Gia sư AI bằng tiếng Việt; khi tìm được đoạn liên quan, câu trả lời gắn thẻ trích dẫn để bạn đối chiếu.",
  },
  {
    num: "03",
    Icon: GitBranch,
    title: "Kết nối điều đã học",
    body: "Dựng Sơ đồ tư duy (bản đồ kiến thức) và bản Tóm tắt theo chương để nhìn rõ mối liên hệ thay vì đọc rời rạc.",
  },
  {
    num: "04",
    Icon: Target,
    title: "Nhớ bằng thực hành",
    body: "Luyện tập bằng Quiz sinh từ tài liệu, xem lại các câu chưa đúng và giữ mạch ôn cho lần học kế tiếp.",
  },
];

const STORY_TABS = [
  {
    id: "quiz",
    label: "Tự kiểm tra",
    Icon: CheckSquare,
    heading: "Kiểm tra ngay điều bạn vừa đọc.",
    body: "Chọn tài liệu hoặc nhánh kiến thức muốn ôn, làm Quiz trắc nghiệm hay tự luận ngắn, rồi tập trung vào các câu chưa đúng.",
    meta: "Chấm điểm theo tiêu chí và gợi ý phần cần đọc lại trong nguồn gốc.",
  },
  {
    id: "summary",
    label: "Tóm tắt ý chính",
    Icon: Layers,
    heading: "Cô đọng tài liệu dài thành khung ý rõ ràng.",
    body: "Tạo bản Tóm tắt theo chương, làm nổi bật khái niệm cốt lõi và điểm dễ nhầm lẫn trước khi bước vào luyện tập.",
    meta: "Dùng như tấm bản đồ nhanh trước giờ ôn thi hoặc khi mở lại tài liệu cũ.",
  },
  {
    id: "map",
    label: "Sơ đồ tư duy",
    Icon: Network,
    heading: "Thấy toàn cảnh nhánh kiến thức trên một khung hình.",
    body: "Biến mục lục và khái niệm trọng tâm trong tài liệu thành Sơ đồ tư duy phân nhánh rõ ràng để dễ nhớ cấu trúc bài.",
    meta: "Bấm vào từng nút để mở nhanh phần giải thích hoặc tạo bài tự kiểm tra theo nhánh.",
  },
];

const SAMPLE_QUIZ_OPTIONS = [
  {
    id: "a",
    key: "A",
    text: "Chỉ lưu tên tệp thực thi đang cài trên ổ đĩa",
    correct: false,
    why: "Tên tệp trên đĩa là thông tin tĩnh; khi chuyển ngữ cảnh CPU, hệ điều hành cần trạng thái động của tiến trình đang chạy.",
  },
  {
    id: "b",
    key: "B",
    text: "Lưu bộ đếm chương trình, thanh ghi và trạng thái để tiếp tục đúng chỗ",
    correct: true,
    why: "Chính xác — Process Control Block (PCB) giữ ngữ cảnh CPU và trạng thái thực thi để hệ điều hành khôi phục tiến trình sau khi nhường CPU.",
  },
  {
    id: "c",
    key: "C",
    text: "Chỉ ghi nhận thời điểm người dùng mở ứng dụng",
    correct: false,
    why: "Thông tin định thời chỉ là một phần nhỏ; yếu tố quyết định việc chạy tiếp trơn tru là bộ đếm chương trình và tập thanh ghi.",
  },
];

const PRINCIPLES = [
  {
    Icon: BookOpen,
    title: "Thứ tự đọc rõ ràng",
    body: "Tài liệu nguồn, sơ đồ tư duy và khung hỏi đáp chia vùng mạch lạc; có Chế độ Tập trung khi cần ẩn thanh bên.",
  },
  {
    Icon: ShieldCheck,
    title: "Trung thực với tài liệu",
    body: "Câu trả lời gắn trích dẫn khi tìm thấy đoạn phù hợp. Nếu tài liệu không nhắc tới, Gia sư AI báo rõ thay vì suy đoán.",
  },
  {
    Icon: Layers,
    title: "Không gian riêng theo tài khoản",
    body: "Tài liệu tải lên, sơ đồ kiến thức và kết quả luyện tập gắn với tài khoản StudyMap hoặc NKS của bạn.",
  },
];

const FAQ_ITEMS = [
  {
    q: "StudyMap hỗ trợ những định dạng tài liệu nào?",
    a: "Bạn có thể đưa PDF, DOCX, văn bản thuần hoặc dán nội dung bài giảng trực tiếp vào Thư viện học tập.",
  },
  {
    q: "Câu trả lời của Gia sư AI hoạt động ra sao với tài liệu của tôi?",
    a: "Hệ thống tìm kiếm trong phạm vi tài liệu bạn chọn. Khi tìm được đoạn liên quan, câu trả lời gắn thẻ trích dẫn để bạn bấm xem lại đoạn gốc; khi tài liệu chưa có thông tin đó, hệ thống sẽ báo rõ.",
  },
  {
    q: "Tôi dùng tài khoản nào để đăng nhập?",
    a: "Bạn có thể đăng ký mới bằng email ngay trên StudyMap hoặc đăng nhập qua tài khoản nhà trường (NKS).",
  },
  {
    q: "Ngoài hỏi đáp, tôi có thể ôn tập trên cùng tài liệu bằng cách nào?",
    a: "Từ cùng một bộ tài liệu, bạn có thể dựng Sơ đồ tư duy, tạo Tóm tắt và làm bài tự kiểm tra (Quiz) để rà lại những câu chưa đúng.",
  },
];

function HeroPreview({ mode, onModeChange }) {
  return (
    <figure className="lp-preview-stage" aria-labelledby="hero-preview-caption">
      <div className="lp-preview">
        <div className="lp-preview__bar">
          <div className="lp-preview__dots" aria-hidden="true">
            <span />
            <span />
            <span />
          </div>
          <span className="lp-preview__title">StudyMap / Không gian học</span>
          <span className="lp-preview__badge">Minh họa</span>
        </div>

        <div className="lp-preview__body">
          <aside className="lp-preview__side" aria-label="Tài liệu mẫu">
            <div>
              <p className="lp-preview__side-kicker">Tài liệu</p>
              <div className="lp-preview__doc lp-preview__doc--active">
                <FileText size={14} aria-hidden="true" />
                <span>Giáo trình HĐH</span>
              </div>
              <div className="lp-preview__doc">
                <FileText size={14} aria-hidden="true" />
                <span>Slide bài 5</span>
              </div>
              <div className="lp-preview__doc">
                <BookOpen size={14} aria-hidden="true" />
                <span>Mạng máy tính</span>
              </div>
            </div>
            <div className="lp-preview__source-chip">
              <CheckCircle2 size={13} aria-hidden="true" />
              <span>Đối chiếu nguồn</span>
            </div>
          </aside>

          <div className="lp-preview__main">
            {mode === "map" && (
              <>
                <div>
                  <p className="lp-preview__eyebrow">Chương 3 · Sơ đồ tư duy</p>
                  <p className="lp-preview__heading">Nhìn thấy cách kiến thức kết nối.</p>
                </div>
                <div className="lp-map-canvas">
                  <svg
                    viewBox="0 0 380 172"
                    className="lp-map-svg"
                    role="img"
                    aria-label="Sơ đồ minh họa nút trung tâm Quản lý tiến trình nối tới PCB, Lập lịch CPU, Trạng thái và Đồng bộ"
                  >
                    <g fill="none" stroke="rgba(244,209,120,0.52)" strokeWidth="2">
                      <path d="M 190 86 C 148 86, 148 30, 132 30" />
                      <path d="M 190 86 C 232 86, 232 30, 248 30" />
                      <path d="M 190 86 C 148 86, 148 142, 132 142" />
                      <path d="M 190 86 C 232 86, 232 142, 248 142" />
                    </g>
                    <g>
                      <rect x="10" y="14" width="122" height="32" rx="9" fill="#21261A" stroke="#4D5542" />
                      <text x="71" y="34" textAnchor="middle" fill="#F2F4EA" fontSize="11.5" fontWeight="600">PCB &amp; Ngữ cảnh</text>

                      <rect x="248" y="14" width="122" height="32" rx="9" fill="#21261A" stroke="#4D5542" />
                      <text x="309" y="34" textAnchor="middle" fill="#F2F4EA" fontSize="11.5" fontWeight="600">Lập lịch CPU</text>

                      <rect x="10" y="126" width="122" height="32" rx="9" fill="#21261A" stroke="#4D5542" />
                      <text x="71" y="146" textAnchor="middle" fill="#F2F4EA" fontSize="11.5" fontWeight="600">Trạng thái chạy</text>

                      <rect x="248" y="126" width="122" height="32" rx="9" fill="#21261A" stroke="#4D5542" />
                      <text x="309" y="146" textAnchor="middle" fill="#F2F4EA" fontSize="11.5" fontWeight="600">Đa luồng &amp; Khóa</text>

                      <rect x="114" y="65" width="152" height="42" rx="12" fill="#F4C44E" />
                      <text x="190" y="90" textAnchor="middle" fill="#1A180D" fontSize="12.5" fontWeight="700">Quản lý tiến trình</text>
                    </g>
                  </svg>
                </div>
              </>
            )}

            {mode === "chat" && (
              <>
                <div>
                  <p className="lp-preview__eyebrow">Gia sư AI · Dẫn chứng</p>
                  <p className="lp-preview__heading">Đối chiếu trực tiếp đoạn nguồn.</p>
                </div>
                <div className="lp-mini-chat">
                  <div className="lp-mini-q">PCB lưu những thông tin cốt lõi nào khi chuyển ngữ cảnh?</div>
                  <div className="lp-mini-a">
                    Khối kiểm soát tiến trình lưu trạng thái hiện tại, bộ đếm chương trình (PC) và các thanh ghi CPU để hệ điều hành khôi phục tiến trình đúng vị trí đã tạm dừng.
                    <span className="lp-mini-a__cite">[1] Tr. 86</span>
                  </div>
                </div>
              </>
            )}

            {mode === "quiz" && (
              <>
                <div>
                  <p className="lp-preview__eyebrow">Luyện tập · Tự kiểm tra</p>
                  <p className="lp-preview__heading">Rà lại ý vừa học bằng câu hỏi.</p>
                </div>
                <div className="lp-mini-quiz">
                  <p className="lp-mini-quiz__q">Vì sao chuyển ngữ cảnh tốn thời gian xử lý?</p>
                  <div className="lp-mini-quiz__opt">A. CPU phải xóa toàn bộ tệp tạm của tiến trình</div>
                  <div className="lp-mini-quiz__opt lp-mini-quiz__opt--right">
                    B. Hệ điều hành phải lưu và nạp lại trạng thái trong PCB
                  </div>
                </div>
              </>
            )}

            <div className="lp-preview__float">
              <Quote size={15} aria-hidden="true" />
              <span>
                <strong>Một ý tưởng, có căn cứ.</strong> Đối chiếu nhanh với đoạn văn trong tài liệu gốc.
              </span>
            </div>
          </div>
        </div>
      </div>

      <div className="lp-preview__modes" role="group" aria-label="Xem trước công cụ StudyMap">
        {HERO_MODES.map((item) => {
          const ModeIcon = item.Icon;
          return (
            <button
              key={item.id}
              type="button"
              className="lp-mode-btn"
              aria-pressed={mode === item.id}
              onClick={() => onModeChange(item.id)}
            >
              <ModeIcon size={15} aria-hidden="true" />
              <span>{item.label}</span>
            </button>
          );
        })}
      </div>

      <figcaption id="hero-preview-caption" className="lp-preview__figcaption">
        Ví dụ minh họa — dữ liệu mẫu về Hệ điều hành; nội dung thật được tạo từ chính tài liệu bạn tải lên.
      </figcaption>
    </figure>
  );
}

export default function Landing() {
  const { user, loading } = useAuth();
  const { isDark, toggleTheme } = useTheme();
  const [heroMode, setHeroMode] = useState("map");
  const [citeExpanded, setCiteExpanded] = useState(false);
  const [storyTab, setStoryTab] = useState("quiz");
  const [selectedChoice, setSelectedChoice] = useState("b");

  const signedIn = !loading && Boolean(user);
  const activeTab = STORY_TABS.find((t) => t.id === storyTab) || STORY_TABS[0];
  const activeOption = SAMPLE_QUIZ_OPTIONS.find((o) => o.id === selectedChoice) || SAMPLE_QUIZ_OPTIONS[1];

  return (
    <div className="lp h-screen overflow-y-auto overflow-x-hidden" tabIndex={-1}>
      <a href="#lp-main" className="skip-link">
        Bỏ qua điều hướng
      </a>

      <header className="lp-head lp-ink">
        <div className="lp-wrap lp-head__inner">
          <Link to="/" className="lp-brand">
            <BrandMark size={30} />
            <span className="lp-wordmark font-display">
              Study<span className="text-seal">Map</span>
            </span>
          </Link>

          <nav className="lp-nav" aria-label="Điều hướng giới thiệu">
            <a href="#quytrinh">Cách học mới</a>
            <a href="#tinhnang">Khám phá sản phẩm</a>
            <a href="#hoidap">Hỏi đáp</a>
          </nav>

          <div className="lp-head__actions">
            <button
              type="button"
              onClick={toggleTheme}
              className="lp-theme-btn"
              aria-label="Đổi giao diện sáng/tối"
            >
              {isDark ? <Sun size={18} aria-hidden="true" /> : <Moon size={18} aria-hidden="true" />}
            </button>

            {signedIn ? (
              <Link to="/app/study/dashboard" className="btn-seal lp-head__cta">
                Vào không gian học
              </Link>
            ) : (
              <>
                <Link to="/login" className="lp-head__login">
                  Đăng nhập
                </Link>
                <Link to="/register" className="btn-seal lp-head__cta">
                  Bắt đầu
                </Link>
              </>
            )}
          </div>
        </div>
      </header>

      <main id="lp-main" tabIndex={-1}>
        <section className="lp-hero lp-ink">
          <div className="lp-wrap">
            <div className="lp-hero__grid">
              <div>
                <span className="lp-hero__pill">
                  <Sparkles size={14} aria-hidden="true" />
                  <span>Không gian học từ chính tài liệu của bạn</span>
                </span>

                <h1 className="lp-hero__title">
                  Đọc có nguồn.{" "}
                  <span className="lp-hero__title-accent">Hiểu đến gốc.</span>
                </h1>

                <p className="lp-hero__lede">
                  Biến những trang giáo trình rời rạc thành kiến thức có cấu trúc. Hỏi đáp gắn trích dẫn khi tìm được đoạn liên quan, nhìn qua sơ đồ tư duy và ghi nhớ bằng tự kiểm tra.
                </p>

                <div className="lp-hero__actions">
                  {signedIn ? (
                    <Link to="/app/study/dashboard" className="btn-seal lp-cta">
                      <span>Vào không gian học</span>
                      <ArrowRight size={17} aria-hidden="true" />
                    </Link>
                  ) : (
                    <Link to="/register" className="btn-seal lp-cta">
                      <span>Bắt đầu học</span>
                      <ArrowRight size={17} aria-hidden="true" />
                    </Link>
                  )}

                  <a href="#quytrinh" className="lp-btn-ghost">
                    <span>Xem cách học</span>
                    <ArrowDown size={16} aria-hidden="true" />
                  </a>
                </div>

                <p className="lp-hero__note">
                  {signedIn
                    ? "Bạn đã đăng nhập — mở trực tiếp Thư viện học tập và không gian làm việc."
                    : "Tạo tài khoản StudyMap miễn phí hoặc đăng nhập bằng tài khoản nhà trường (NKS)."}
                </p>
              </div>

              <HeroPreview mode={heroMode} onModeChange={setHeroMode} />
            </div>

            <div className="lp-strip" role="list" aria-label="Điểm chính của StudyMap">
              {HERO_STRIP.map((item) => {
                const StripIcon = item.Icon;
                return (
                  <div key={item.label} className="lp-strip__item" role="listitem">
                    <span className="lp-strip__icon" aria-hidden="true">
                      <StripIcon size={17} />
                    </span>
                    <span>{item.label}</span>
                  </div>
                );
              })}
            </div>
          </div>
        </section>

        <section id="quytrinh" className="lp-band">
          <div className="lp-wrap">
            <div className="lp-band__head">
              <p className="lp-kicker">Một mạch học liền mạch</p>
              <h2 className="lp-h2">Từ “đã đọc” đến “thật sự hiểu”.</h2>
              <p className="lp-sub">
                Bốn bước giúp bạn đi từ tệp bài giảng thô tới khung kiến thức mạch lạc và thói quen tự kiểm tra định kỳ.
              </p>
            </div>

            <ol className="lp-steps">
              {STUDY_STEPS.map((step) => {
                const StepIcon = step.Icon;
                return (
                  <li key={step.num} className="lp-step-card">
                    <div className="lp-step-card__top">
                      <span className="lp-step-card__icon" aria-hidden="true">
                        <StepIcon size={20} />
                      </span>
                      <span className="lp-step-card__num">{step.num}</span>
                    </div>
                    <h3>{step.title}</h3>
                    <p>{step.body}</p>
                  </li>
                );
              })}
            </ol>
          </div>
        </section>

        <section id="tinhnang" className="lp-band lp-band--alt">
          <div className="lp-wrap lp-evidence-grid">
            <div>
              <p className="lp-kicker">Học với dẫn chứng</p>
              <h2 className="lp-h2">Một câu trả lời tốt cần một nơi để kiểm chứng.</h2>
              <p className="lp-sub">
                Khi tìm thấy đoạn phù hợp trong tài liệu bạn chọn, StudyMap gắn thẻ trích dẫn ngay bên câu trả lời để bạn đối chiếu nguyên văn — và nói rõ khi tài liệu không đề cập.
              </p>

              <ul className="lp-check-list">
                <li>
                  <CheckCircle2 size={18} aria-hidden="true" />
                  <span>Bấm vào thẻ trích dẫn để mở đoạn tương ứng trong trình đọc</span>
                </li>
                <li>
                  <CheckCircle2 size={18} aria-hidden="true" />
                  <span>Chọn chính xác một hoặc nhiều tài liệu làm phạm vi hỏi đáp</span>
                </li>
                <li>
                  <CheckCircle2 size={18} aria-hidden="true" />
                  <span>Trả lời trung thực khi không đủ dữ liệu thay vì tự suy diễn</span>
                </li>
              </ul>
            </div>

            <figure className="lp-specimen" data-landing-specimen="">
              <div className="lp-specimen__head">
                <span>Gia sư AI · Phạm vi: Giáo trình HĐH</span>
                <span>Trích dẫn tương tác</span>
              </div>

              <div className="lp-specimen__q">
                Khi chuyển ngữ cảnh CPU, hệ điều hành lưu thông tin gì vào PCB?
              </div>

              <p className="lp-specimen__a">
                Hệ điều hành lưu bộ đếm chương trình (PC), tập thanh ghi CPU và trạng thái thực thi vào khối PCB để khôi phục đúng điểm dừng ở lần cấp CPU tiếp theo
                <button
                  type="button"
                  className="lp-cite-btn"
                  aria-expanded={citeExpanded}
                  aria-controls="lp-evidence-quote"
                  onClick={() => setCiteExpanded((v) => !v)}
                >
                  [1] Mục 3.2
                </button>
                .
              </p>

              <div
                id="lp-evidence-quote"
                className={`lp-specimen__passage ${citeExpanded ? "lp-specimen__passage--active" : ""}`}
              >
                <p className="lp-specimen__passage-title">
                  {citeExpanded ? "Đang đối chiếu trích đoạn [1]" : "Trích đoạn từ tài liệu mẫu"}
                </p>
                <p>
                  “Mỗi tiến trình được biểu diễn bởi một Process Control Block (PCB) chứa trạng thái tiến trình, bộ đếm chương trình, các thanh ghi CPU và thông tin lập lịch.”
                </p>
              </div>

              <figcaption className="lp-specimen__caption">
                Ví dụ minh họa — giao diện thật gắn thẻ trích dẫn khi tìm được đoạn liên quan trong tài liệu bạn chọn.
              </figcaption>
            </figure>
          </div>
        </section>

        <section className="lp-story-band lp-ink" aria-labelledby="story-heading">
          <div className="lp-wrap">
            <div className="lp-band__head">
              <p className="lp-kicker">Hơn một cửa sổ trò chuyện</p>
              <h2 id="story-heading" className="lp-h2">
                Một chương học. Nhiều cách để hiểu.
              </h2>
            </div>

            <div className="lp-tablist" role="tablist" aria-label="Các chế độ học tập">
              {STORY_TABS.map((tab) => {
                const TabIcon = tab.Icon;
                return (
                  <button
                    key={tab.id}
                    id={`story-tab-${tab.id}`}
                    type="button"
                    role="tab"
                    className="lp-tab"
                    aria-selected={storyTab === tab.id}
                    aria-controls={`story-panel-${tab.id}`}
                    onClick={() => setStoryTab(tab.id)}
                  >
                    <TabIcon size={16} aria-hidden="true" />
                    <span>{tab.label}</span>
                  </button>
                );
              })}
            </div>

            <div
              id={`story-panel-${activeTab.id}`}
              role="tabpanel"
              aria-labelledby={`story-tab-${activeTab.id}`}
              className="lp-story-panel"
            >
              <div className="lp-story-panel__copy">
                <h3>{activeTab.heading}</h3>
                <p>{activeTab.body}</p>
                <p className="lp-story-panel__meta">{activeTab.meta}</p>
              </div>

              <div>
                {storyTab === "quiz" && (
                  <figure className="lp-quiz-box">
                    <p className="lp-quiz__q">
                      Câu hỏi mẫu: Process Control Block (PCB) giữ vai trò gì khi chuyển ngữ cảnh?
                    </p>
                    <div className="lp-quiz__opts" role="group" aria-label="Chọn đáp án mẫu">
                      {SAMPLE_QUIZ_OPTIONS.map((opt) => (
                        <button
                          key={opt.id}
                          type="button"
                          className={`lp-quiz__opt ${opt.correct ? "lp-quiz__opt--correct" : ""}`}
                          aria-pressed={selectedChoice === opt.id}
                          onClick={() => setSelectedChoice(opt.id)}
                        >
                          <span className="lp-quiz__opt-key">{opt.key}</span>
                          <span>{opt.text}</span>
                        </button>
                      ))}
                    </div>
                    <p className="lp-quiz__why">{activeOption.why}</p>
                    <figcaption className="lp-specimen__caption">
                      Ví dụ minh họa — bấm chọn A, B hoặc C để xem phản hồi giải thích.
                    </figcaption>
                  </figure>
                )}

                {storyTab === "summary" && (
                  <figure className="lp-summary-sample">
                    <div className="lp-sample-block">
                      <strong>Ý chính · Chương 3: Tiến trình</strong>
                      <p>Phân biệt chương trình thụ động trên đĩa với tiến trình đang thực thi và chu kỳ 5 trạng thái.</p>
                    </div>
                    <div className="lp-sample-block">
                      <strong>Khái niệm trọng tâm</strong>
                      <p>PCB lưu bộ đếm chương trình, thanh ghi CPU và dữ liệu phục vụ lập lịch khi chuyển ngữ cảnh.</p>
                    </div>
                    <figcaption className="lp-specimen__caption">
                      Ví dụ minh họa — tóm tắt chia theo mục ý chính từ tài liệu đã chọn.
                    </figcaption>
                  </figure>
                )}

                {storyTab === "map" && (
                  <figure className="lp-notes-sample">
                    <div className="lp-sample-block">
                      <strong>Nhánh 1 · Process Control Block (PCB)</strong>
                      <p>Lưu bộ đếm chương trình, tập thanh ghi CPU và trạng thái thực thi của từng tiến trình.</p>
                    </div>
                    <div className="lp-sample-block">
                      <strong>Nhánh 2 · Lập lịch &amp; Hàng đợi</strong>
                      <p>Phân biệt hàng đợi sẵn sàng (Ready queue) với hàng đợi thiết bị vào/ra (I/O queue).</p>
                    </div>
                    <figcaption className="lp-specimen__caption">
                      Ví dụ minh họa — cấu trúc nhánh trong Sơ đồ tư duy gắn theo từng chương học.
                    </figcaption>
                  </figure>
                )}
              </div>
            </div>
          </div>
        </section>

        <section className="lp-band">
          <div className="lp-wrap">
            <div className="lp-band__head">
              <p className="lp-kicker">Ít xao nhãng, nhiều tập trung</p>
              <h2 className="lp-h2">Không gian được thiết kế quanh việc học.</h2>
            </div>

            <div className="lp-principles">
              {PRINCIPLES.map((item) => {
                const PrincipleIcon = item.Icon;
                return (
                  <article key={item.title} className="lp-principle">
                    <span className="lp-step-card__icon" aria-hidden="true">
                      <PrincipleIcon size={20} />
                    </span>
                    <h3>{item.title}</h3>
                    <p>{item.body}</p>
                  </article>
                );
              })}
            </div>
          </div>
        </section>

        <section id="hoidap" className="lp-band lp-band--alt">
          <div className="lp-wrap">
            <div className="lp-band__head">
              <p className="lp-kicker">Giải đáp thắc mắc</p>
              <h2 className="lp-h2">Vài câu hỏi trước khi bắt đầu.</h2>
            </div>

            <div className="lp-faq">
              {FAQ_ITEMS.map(({ q, a }) => (
                <details key={q}>
                  <summary>{q}</summary>
                  <p>{a}</p>
                </details>
              ))}
            </div>
          </div>
        </section>

        <section className="lp-band lp-closing">
          <div className="lp-wrap">
            <div className="lp-closing__card">
              <div className="lp-closing__copy">
                <p className="lp-kicker">Bắt đầu từ một điều muốn hiểu</p>
                <h2 className="lp-h2">Chương học tiếp theo, rõ ràng hơn một chút.</h2>
                <p className="lp-sub">
                  Đưa giáo trình đầu tiên vào Thư viện học tập và thử đặt câu hỏi cùng sơ đồ tư duy ngay hôm nay.
                </p>
              </div>

              <div className="lp-closing__actions">
                {signedIn ? (
                  <Link to="/app/study/dashboard" className="btn-seal lp-cta">
                    <span>Mở không gian học</span>
                    <ArrowRight size={17} aria-hidden="true" />
                  </Link>
                ) : (
                  <>
                    <Link to="/register" className="btn-seal lp-cta">
                      <span>Tạo tài khoản miễn phí</span>
                      <ArrowRight size={17} aria-hidden="true" />
                    </Link>
                    <Link to="/login" className="btn-secondary lp-cta">
                      Đăng nhập
                    </Link>
                  </>
                )}
              </div>
            </div>
          </div>
        </section>
      </main>

      <footer className="lp-foot lp-ink">
        <div className="lp-wrap lp-foot__inner">
          <div className="lp-foot__brand">
            <div className="lp-foot__row">
              <BrandMark size={26} />
              <span className="lp-footer-wordmark font-display">
                Study<span className="text-seal">Map</span>
              </span>
            </div>
            <p className="lp-foot__tagline">Không gian học từ chính tài liệu của bạn.</p>
          </div>

          <nav className="lp-foot__links" aria-label="Liên kết chân trang">
            <a href="#quytrinh">Cách học</a>
            <a href="#tinhnang">Khám phá</a>
            <a href="#hoidap">Hỏi đáp</a>
            {signedIn ? (
              <Link to="/app/study/dashboard">Không gian học</Link>
            ) : (
              <>
                <Link to="/login">Đăng nhập</Link>
                <Link to="/register">Đăng ký</Link>
              </>
            )}
          </nav>
        </div>
      </footer>
    </div>
  );
}
