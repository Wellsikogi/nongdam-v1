import type { PriceSignal } from '../../types';
import { cn } from '../../lib/cn';

/**
 * 가격 신호를 신호등 은유로 보여준다.
 * up(상승) → 빨강, down(하락) → 초록.
 * (안정·주의 신호를 걷어내면서 가운데 노란불은 지금 쓰이지 않는다.)
 * 켜진 불만으로 판단하지 않도록 라벨 텍스트를 항상 옆에 같이 둔다(호출부 책임).
 */
const LIGHT_MAP: Record<PriceSignal, 0 | 1 | 2> = {
  up: 0,
  down: 2,
};

const COLORS = ['bg-up', 'bg-caution', 'bg-stable'] as const;

export default function TrafficLight({
  signal,
  className,
}: {
  signal: PriceSignal;
  className?: string;
}) {
  const activeIdx = LIGHT_MAP[signal];

  return (
    <div
      className={cn(
        'flex flex-col gap-1.5 rounded-full bg-ink/85 p-1.5',
        className,
      )}
      aria-hidden="true"
    >
      {COLORS.map((color, i) => (
        <span
          key={color}
          className={cn(
            'size-2.5 rounded-full transition-all',
            i === activeIdx ? cn(color, 'scale-110') : 'bg-white/20',
          )}
        />
      ))}
    </div>
  );
}
