import type { PriceSignal } from '../../types';
import { SIGNAL_META } from '../../lib/signal';
import { cn } from '../../lib/cn';

/**
 * 가격 신호 배지 — 색만으로 전달하지 않는다(화살표 + 텍스트 필수).
 * 컬러 시스템 문서 04. 가격 신호 4색 참고.
 */
export default function PriceBadge({
  signal,
  className,
}: {
  signal: PriceSignal;
  className?: string;
}) {
  const meta = SIGNAL_META[signal];
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[12.5px] font-semibold whitespace-nowrap',
        meta.badge,
        className,
      )}
    >
      {meta.icon} {meta.label}
    </span>
  );
}
