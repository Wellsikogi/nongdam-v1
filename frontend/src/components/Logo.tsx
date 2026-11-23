import { Link } from 'react-router-dom';
import { cn } from '../lib/cn';

/**
 * 농담 로고 — 심볼(상승 그래프 획 + 잎 3장)은 일러스트 이미지, NONGDAM 워드마크는
 * 벡터로 그린다.
 *
 * 심볼을 <image> 로 SVG 안에 넣는 이유: 예전 벡터 심볼이 차지했던 자리에 그대로
 * 앉히면 호출부가 넘기는 size/height 의 의미와 렌더 크기가 바뀌지 않는다
 * (헤더 캡슐·로그인 패널 레이아웃을 건드리지 않고 아트워크만 교체된다).
 *
 * 색: 워드마크는 currentColor 를 따르므로 부모의 text 색만 바꾸면 된다. 심볼은
 * 일러스트라 색이 고정이어서 배경 밝기에 따라 **아트워크 자체를 바꿔 쓴다.**
 *  - tone="color"  : 획이 짙은 기본 마크 — 흰 카드·베이지 면 등 밝은 배경용
 *  - tone="onDark" : 획이 크림색인 반전 마크 — 딥그린 패널·푸터·워터마크용
 * 기본 마크를 딥그린 위에 올리면 짙은 획이 배경에 묻혀 잎만 둥둥 떠 보이기 때문에,
 * CSS 필터로 흉내내지 않고 전용 반전 아트워크를 쓴다.
 */
const MARK_SRC = {
  color: '/logo-mark.png',
  onDark: '/logo-mark-light.png',
} as const;

type MarkTone = keyof typeof MARK_SRC;

/** 심볼 마크만 (아이콘·워터마크용) */
export function LogoMark({
  size = 32,
  tone = 'color',
  className,
}: {
  size?: number;
  /** onDark: 딥그린 면 위 — 획이 크림색인 반전 마크로 렌더한다 */
  tone?: MarkTone;
  className?: string;
}) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 1024 1024"
      className={className}
      aria-hidden="true"
    >
      {/* 예전 벡터 심볼의 바운딩 박스(약 692x738, 중심 512/511)에 맞춘 자리 */}
      <image href={MARK_SRC[tone]} x="118" y="117" width="788" height="788" />
    </svg>
  );
}

/** 심볼 + NONGDAM 워드마크 (헤더·로그인 화면용) */
export function LogoWordmark({
  height = 28,
  tone = 'color',
  className,
}: {
  height?: number;
  /** onDark: 딥그린 면 위 — 심볼을 반전 마크로 렌더한다 */
  tone?: MarkTone;
  className?: string;
}) {
  return (
    <svg
      height={height}
      viewBox="0 0 1216 332"
      fill="none"
      className={cn('block w-auto', className)}
      role="img"
      aria-label="NONGDAM 농담"
    >
      {/* 예전 벡터 심볼이 있던 자리 (x 99~295, y 64~272) 중심에 맞춘다 */}
      <image href={MARK_SRC[tone]} x="90.5" y="61" width="214" height="214" />
      <g
        transform="translate(367.50,116.00)"
        fill="none"
        stroke="currentColor"
        strokeWidth="9.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <g>
          <path d="M4.8,4.8 L4.8,95.2" />
          <path d="M4.8,4.8 L83.2,95.2" />
          <path d="M83.2,4.8 L83.2,95.2" />
        </g>
        <g transform="translate(103.00,0)">
          <path d="M101.20,50.00 A49.20,49.20 0 0 1 27.40,92.61 A49.20,49.20 0 0 1 27.40,7.39 A49.20,49.20 0 0 1 101.20,50.00 Z" />
        </g>
        <g transform="translate(222.00,0)">
          <path d="M4.8,4.8 L4.8,95.2" />
          <path d="M4.8,4.8 L83.2,95.2" />
          <path d="M83.2,4.8 L83.2,95.2" />
        </g>
        <g transform="translate(325.00,0)">
          <path d="M101.20,50.00 A49.20,49.20 0 0 1 31.21,94.59 A49.20,49.20 0 0 1 20.37,12.31 A49.20,49.20 0 0 1 98.23,33.17" />
          <path d="M51.00,50.00 L101.20,50.00" />
        </g>
        <g transform="translate(445.00,0)">
          <path d="M4.8,4.8 L33.0,4.8 A50.20,45.20 0 0 1 33.0,95.2 L4.8,95.2 Z" />
        </g>
        <g transform="translate(541.00,0)">
          <path d="M4.8,95.2 L46.0,4.8 L87.2,95.2" />
          <path d="M17.51,71.0 L74.49,71.0" />
        </g>
        <g transform="translate(643.00,0)">
          <path d="M4.8,95.2 L4.8,4.8 L56.0,95.2 L107.2,4.8 L107.2,95.2" />
        </g>
      </g>
    </svg>
  );
}

/**
 * 링크가 걸린 로고 — 클릭 시 항상 메인(Home)으로 이동한다.
 * tone="light" 는 딥그린 배경 위에서 쓴다 (워드마크가 밝은 색으로 바뀐다).
 */
export default function Logo({
  height = 26,
  tone = 'ink',
  to = '/',
}: {
  height?: number;
  tone?: 'ink' | 'light';
  to?: string;
}) {
  return (
    <Link
      to={to}
      aria-label="농담 홈으로 이동"
      className={cn(
        'inline-flex items-center',
        tone === 'light' ? 'text-on-dark' : 'text-ink',
      )}
    >
      <LogoWordmark height={height} tone={tone === 'light' ? 'onDark' : 'color'} />
    </Link>
  );
}
