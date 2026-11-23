import type { CSSProperties, ReactNode } from 'react';
import { cn } from '../../lib/cn';

interface SectionProps {
  title: string;
  /** 제목 아래 한 줄 설명 — 목록의 정렬 기준처럼 "왜 이 순서인지"를 밝힐 때 쓴다 */
  desc?: ReactNode;
  /** 제목 앞 막대 색 — 기본 딥그린, accent 는 수확 앰버 */
  tone?: 'brand' | 'accent';
  /** 제목 오른쪽 영역 (링크·칩 등) */
  aside?: ReactNode;
  children: ReactNode;
  className?: string;
}

export default function Section({
  title,
  desc,
  tone = 'brand',
  aside,
  children,
  className,
}: SectionProps) {
  return (
    <section className={cn('mb-11', className)}>
      {/* items-baseline — 설명이 붙어 왼쪽 블록이 길어져도 aside 는 제목 줄에 맞춘다 */}
      <div className="mb-4 flex items-baseline justify-between gap-4">
        <div>
          <h2 className="flex items-center gap-2.5 text-[21px] font-bold">
            <span
              aria-hidden="true"
              className={cn(
                'h-5 w-[5px] shrink-0 rounded-sm',
                tone === 'accent' ? 'bg-accent' : 'bg-brand',
              )}
            />
            {title}
          </h2>
          {desc && <p className="mt-1 pl-3.5 text-[13.5px] text-ink-3">{desc}</p>}
        </div>
        {aside}
      </div>
      {children}
    </section>
  );
}

/** 브랜드 그린을 옅게 깐 강조 블록 */
export function Band({
  children,
  tone = 'brand',
  className,
  style,
}: {
  children: ReactNode;
  tone?: 'brand' | 'accent';
  className?: string;
  style?: CSSProperties;
}) {
  return (
    <div
      className={cn(
        'rounded-2xl border p-[22px]',
        tone === 'accent'
          ? 'border-amber-500 bg-caution-soft'
          : 'border-green-200 bg-brand-soft',
        className,
      )}
      style={style}
    >
      {children}
    </div>
  );
}

/** 아직 구현되지 않은 영역 표시 */
export function Placeholder({
  title,
  children,
  className,
  style,
}: {
  title: string;
  children?: ReactNode;
  className?: string;
  style?: CSSProperties;
}) {
  return (
    <div
      className={cn(
        'rounded-xl border-[1.5px] border-dashed border-line-strong border-l-4 border-l-accent bg-surface px-6 py-8 text-center text-sm text-ink-3',
        className,
      )}
      style={style}
    >
      <strong className="mb-1.5 block font-display text-[15px] font-bold text-brand">
        {title}
      </strong>
      {children}
    </div>
  );
}

/** 페이지 제목 — 왼쪽에 딥그린 세로선 */
export function PageHead({
  title,
  desc,
  aside,
}: {
  title: string;
  desc?: ReactNode;
  /** 제목과 같은 줄, 오른쪽 끝에 놓을 요소 (뒤로가기 버튼 등) */
  aside?: ReactNode;
}) {
  return (
    <div className="mb-6 border-l-4 border-brand pl-4">
      <div className="flex items-center justify-between gap-4">
        <h1 className="mb-1.5 text-[26px] font-extrabold">{title}</h1>
        {aside}
      </div>
      {desc && <p className="text-[15px] text-ink-2">{desc}</p>}
    </div>
  );
}
