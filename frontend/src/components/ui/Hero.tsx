import type { ReactNode } from 'react';
import { cn } from '../../lib/cn';
import { LogoMark } from '../Logo';

interface HeroProps {
  /** 상단 앰버 라벨 */
  eyebrow?: string;
  children: ReactNode;
  /** 하단 지표 행 */
  stats?: HeroStat[];
  /** 우하단 심볼 워터마크 (dark 톤에서만 의미가 있다) */
  watermark?: boolean;
  /** dark(기본) — 딥그린 면 + on-dark 텍스트. light — 아이보리 배경 + 브랜드색 테두리 + 잉크 텍스트. */
  tone?: 'dark' | 'light';
  /** true 면 기본 하단 여백(mb-10)을 빼고 렌더링한다 — 다른 패널과 나란히 flex 로 둘 때 씀. */
  bare?: boolean;
  /** true 면 안쪽 패딩을 줄인 컴팩트 버전으로 렌더링한다. */
  compact?: boolean;
  className?: string;
}

export interface HeroStat {
  label: string;
  value: string;
  /** 수확 앰버로 강조 */
  accent?: boolean;
}

/**
 * 딥그린 히어로 패널.
 * 딥그린 면 + 수확 앰버 글로우로 브랜드색을 화면에 크게 노출한다.
 * 면 위 글자는 on-dark 계열, 강조는 accent-on-dark(5.7:1) 를 쓴다.
 */
export default function Hero({
  eyebrow,
  children,
  stats,
  watermark = false,
  tone = 'dark',
  bare = false,
  compact = false,
  className,
}: HeroProps) {
  const isLight = tone === 'light';

  return (
    <section
      className={cn(
        'relative overflow-hidden rounded-[18px]',
        compact ? 'px-5 py-5 sm:px-7 sm:py-6' : 'px-6 py-7 sm:px-10 sm:py-9',
        !bare && 'mb-10',
        isLight
          ? 'border-2 border-brand bg-beige-50 text-ink shadow-card'
          : 'bg-linear-to-br from-green-700 to-green-900 text-on-dark shadow-hero',
        className,
      )}
    >
      {/* 수확 앰버 글로우 — 딥그린 면에서만 쓴다 */}
      {!isLight && (
        <div className="amber-glow pointer-events-none absolute -top-28 -right-24 size-[340px] rounded-full" />
      )}

      <div className="relative z-1 max-w-[620px]">
        {eyebrow && (
          <p
            className={cn(
              'mb-3 text-[11.5px] font-semibold tracking-[0.14em] uppercase',
              isLight ? 'text-accent-ink' : 'text-accent-on-dark',
            )}
          >
            {eyebrow}
          </p>
        )}
        {children}
      </div>

      {stats && stats.length > 0 && (
        <dl
          className={cn(
            'relative z-1 mt-7 flex flex-wrap gap-3 border-t pt-5.5',
            isLight ? 'border-line' : 'border-hairline',
          )}
        >
          {stats.map((stat) => (
            <div key={stat.label} className="flex-1 basis-[150px]">
              <dt className={cn('text-xs', isLight ? 'text-ink-3' : 'text-on-dark-3')}>
                {stat.label}
              </dt>
              <dd
                className={cn(
                  'tnum font-mono text-[22px] font-medium',
                  stat.accent
                    ? isLight
                      ? 'text-accent-ink'
                      : 'text-accent-on-dark'
                    : isLight
                      ? 'text-ink'
                      : 'text-on-dark',
                )}
              >
                {stat.value}
              </dd>
            </div>
          ))}
        </dl>
      )}

      {watermark && !isLight && (
        <LogoMark
          size={190}
          tone="onDark"
          className="pointer-events-none absolute -bottom-7 right-7 hidden opacity-14 sm:block"
        />
      )}
    </section>
  );
}
