import type { ReactNode } from 'react';
import { cn } from '../../lib/cn';

const TONES = {
  default: 'border-line bg-surface',
  caution: 'border-amber-500/30 bg-caution-soft',
} as const;

interface CardProps {
  children: ReactNode;
  className?: string;
  /** 링크 안에 넣어 호버 시 살짝 떠오르게 한다 (부모에 group 필요) */
  interactive?: boolean;
  /**
   * caution: 주의 신호 카드를 은은한 앰버 톤으로.
   * 유틸리티 클래스를 밖에서 덮어씌우면 순서 문제로 무시될 수 있어 tone 으로 뺐다.
   */
  tone?: keyof typeof TONES;
}

export default function Card({
  children,
  className,
  interactive,
  tone = 'default',
}: CardProps) {
  return (
    <div
      className={cn(
        'rounded-xl border p-[18px] shadow-card transition-all',
        TONES[tone],
        interactive &&
          'group-hover:-translate-y-0.5 group-hover:border-brand group-hover:shadow-lift',
        className,
      )}
    >
      {children}
    </div>
  );
}

/** 카드가 늘어서는 반응형 그리드 */
export function CardGrid({
  children,
  className,
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        'grid grid-cols-[repeat(auto-fill,minmax(210px,1fr))] gap-4',
        className,
      )}
    >
      {children}
    </div>
  );
}
