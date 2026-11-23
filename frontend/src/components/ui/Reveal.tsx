import type { ReactNode } from 'react';
import { useInView } from '../../lib/useInView';
import { cn } from '../../lib/cn';

interface RevealProps {
  children: ReactNode;
  /** 같은 섹션 안에서 순서대로 지연시킬 때 (0, 1, 2 …) */
  index?: number;
  className?: string;
}

/**
 * 뷰포트에 들어오면 위로 살짝 스며들며 나타난다.
 * MOTION_INTENSITY 4 — transform/opacity 만 사용, prefers-reduced-motion 이면 즉시 표시.
 * 각 애니메이션은 "이 콘텐츠가 지금 등장했다"는 위계 신호로만 쓰인다.
 */
export default function Reveal({ children, index = 0, className }: RevealProps) {
  const { ref, inView } = useInView<HTMLDivElement>();

  return (
    <div
      ref={ref}
      className={cn(
        'transition-[opacity,transform] duration-700 ease-[cubic-bezier(0.16,1,0.3,1)]',
        inView ? 'translate-y-0 opacity-100' : 'translate-y-4 opacity-0',
        className,
      )}
      style={{ transitionDelay: inView ? `${index * 70}ms` : '0ms' }}
    >
      {children}
    </div>
  );
}
