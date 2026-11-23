import type { ReactNode } from 'react';
import { cn } from '../../lib/cn';

const TONES = {
  brand: 'bg-brand-soft text-stable-ink',
  accent: 'bg-caution-soft text-accent-ink',
  stable: 'bg-stable-soft text-stable-ink',
  up: 'bg-up-soft text-up-ink',
  /** 예측 정확도 "보통" — 높음(그린)과 낮음(앰버) 사이의 올리브 */
  moderate: 'bg-tier-mid-soft text-tier-mid-ink',
  down: 'bg-down-soft text-down-ink',
  /** 아직 처리 전 등 — 색을 부여하기 전 중립 상태 */
  muted: 'bg-surface-2 text-ink-3',
} as const;

export type ChipTone = keyof typeof TONES;

/** 정보 칩 — 섹션 보조 라벨용 */
export function Chip({
  tone = 'brand',
  children,
  className,
}: {
  tone?: keyof typeof TONES;
  children: ReactNode;
  className?: string;
}) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold',
        TONES[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

/** 필터 칩 — 클릭 가능 */
export function FilterChip({
  active = false,
  onClick,
  children,
}: {
  active?: boolean;
  onClick?: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={cn(
        'cursor-pointer rounded-full border px-4 py-[7px] text-[13.5px] font-semibold transition-colors',
        active
          ? 'border-brand bg-brand text-white'
          : 'border-line-strong bg-surface text-ink-2 hover:border-brand hover:text-brand',
      )}
    >
      {children}
    </button>
  );
}
