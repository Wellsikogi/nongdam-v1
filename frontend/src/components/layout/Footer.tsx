import { Link } from 'react-router-dom';
import { LogoWordmark } from '../Logo';
import { scrollToTop } from '../../lib/lenisInstance';

const LINKS = [
  { to: '/', label: '메인 페이지' },
  { to: '/about', label: '서비스 소개' },
  { to: '/prices', label: '가격 정보' },
  { to: '/recipes', label: '레시피 마당' },
  { to: '/community/free', label: '자유게시판' },
  { to: '/community/suggestions', label: '건의게시판' },
] as const;

/** 딥그린 푸터 — 페이지 하단을 브랜드색으로 닫아준다. */
export default function Footer() {
  return (
    <footer className="bg-linear-to-b from-green-800 to-green-900 py-9 text-[13px] text-on-dark-2">
      <div className="mx-auto max-w-[1120px] px-6">
        <div className="flex flex-wrap items-start justify-between gap-6">
          <div>
            <div className="inline-flex text-on-dark">
              <LogoWordmark height={38} tone="onDark" />
            </div>
            <p className="mt-2.5 text-[13px] text-on-dark-3">
              생산지 날씨부터 출하량까지, 데이터로 읽는 장보기 타이밍
            </p>
          </div>
          <nav className="flex flex-wrap gap-4.5 text-[13.5px]">
            {LINKS.map((link) => (
              <Link
                key={link.to}
                to={link.to}
                onClick={scrollToTop}
                className="hover:text-accent-on-dark"
              >
                {link.label}
              </Link>
            ))}
          </nav>
        </div>

        <p className="mt-5.5 border-t border-hairline pt-4.5 text-[12.5px] leading-relaxed text-on-dark-3">
          농담 — 농산물 단기 가격 예측 서비스 · SSAFY S15P21B108
          <br />
          가격 데이터: 한국농수산식품유통공사(KAMIS) · 기상 데이터: 기상청
        </p>
      </div>
    </footer>
  );
}
