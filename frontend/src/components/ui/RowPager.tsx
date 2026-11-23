import { CaretLeft, CaretRight } from '@phosphor-icons/react';
import { cn } from '../../lib/cn';

/**
 * 줄(섹션) 헤더 오른쪽에 놓는 좌·우 넘기기 버튼.
 * 페이지 번호 대신 "현재 / 전체" 만 적어 헤더에 들어갈 만큼 작게 유지한다.
 * 넘길 것이 없으면(1페이지) 아무것도 렌더링하지 않는다.
 */
export default function RowPager({
  page,
  totalPages,
  onChange,
  label,
  className,
}: {
  page: number;
  totalPages: number;
  onChange: (page: number) => void;
  /** 스크린리더용 — 어느 줄의 버튼인지 알려준다 (상승 / 하락 / 추천 레시피 …) */
  label: string;
  className?: string;
}) {
  if (totalPages <= 1) return null;

  const buttonClass =
    'flex size-7 cursor-pointer items-center justify-center rounded-full border border-line bg-surface text-ink-2 transition-colors hover:border-brand hover:text-brand disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:border-line disabled:hover:text-ink-2';

  return (
    <div className={cn('flex items-center gap-1.5', className)}>
      <button
        type="button"
        aria-label={`${label} 이전 보기`}
        disabled={page === 1}
        onClick={() => onChange(page - 1)}
        className={buttonClass}
      >
        <CaretLeft size={14} weight="bold" />
      </button>
      <span className="tnum min-w-[34px] text-center text-[12.5px] text-ink-3">
        {page} / {totalPages}
      </span>
      <button
        type="button"
        aria-label={`${label} 다음 보기`}
        disabled={page === totalPages}
        onClick={() => onChange(page + 1)}
        className={buttonClass}
      >
        <CaretRight size={14} weight="bold" />
      </button>
    </div>
  );
}
