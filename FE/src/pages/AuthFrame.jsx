import { Link } from "react-router-dom";
import BrandMark from "../components/ui/BrandMark";
import "./auth.css";

export default function AuthFrame({
  kicker = "Tài khoản StudyMap",
  title,
  lede,
  children,
  footer,
}) {
  return (
    <div className="auth-page h-screen overflow-y-auto overflow-x-hidden" tabIndex={-1}>
      <a href="#auth-main" className="skip-link">
        Bỏ qua điều hướng
      </a>

      <aside className="auth-intro lp-ink" aria-label="Giới thiệu StudyMap">
        <Link to="/" className="auth-brand">
          <BrandMark size={30} />
          <span className="lp-wordmark font-display">
            Study<span className="text-seal">Map</span>
          </span>
        </Link>

        <div className="auth-intro__body">
          <p className="auth-intro__kicker">Hiểu sâu, học có nguồn</p>
          <p className="auth-intro__title">
            Kiến thức không còn{" "}
            <span className="auth-intro__accent">là những trang rời rạc.</span>
          </p>
          <p className="auth-intro__lede">
            Một không gian để đọc tài liệu, hỏi đáp gắn dẫn chứng, dựng sơ đồ tư duy và ghi nhớ điều đang học.
          </p>

          <div className="knowledge-map" aria-hidden="true">
            <svg viewBox="0 0 380 172">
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
        </div>

        <p className="auth-intro__foot">StudyMap · Một hành trình học rõ ràng hơn.</p>
      </aside>

      <main id="auth-main" tabIndex={-1} className="auth-form">
        <div className="auth-form__inner">
          <Link to="/" className="auth-form__mobile-brand">
            <BrandMark size={28} />
            <span className="lp-wordmark font-display">
              Study<span className="text-seal">Map</span>
            </span>
          </Link>

          <p className="auth-form__kicker">{kicker}</p>
          <h1 className="auth-form__title">{title}</h1>
          {lede && <p className="auth-form__lede">{lede}</p>}

          {children}

          {footer && <div className="auth-foot">{footer}</div>}
        </div>
      </main>
    </div>
  );
}

export function AuthError({ error }) {
  if (!error) return null;
  return (
    <p id="auth-error" role="alert" className="auth-error">
      {error}
    </p>
  );
}
