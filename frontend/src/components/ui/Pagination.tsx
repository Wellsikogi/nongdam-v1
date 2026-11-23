import { CaretLeft, CaretRight } from '@phosphor-icons/react';
import { cn } from '../../lib/cn';

/** 목록 하단 페이지 번호 이동 — 페이지가 1개뿐이면 아무것도 렌더링하지 않는다. */
export default function Pagination({
  page,
  totalPages,
  onChange,
  className,
}: {
  page: number;
  totalPages: number;
  onChange: (page: number) => void;
  className?: string;
}) {
  if (totalPages <= 1) return null;

  const pages = Array.from({ length: totalPages }, (_, i) => i + 1);

  return (
    <div className={cn('mt-4 flex flex-wrap items-center justify-center gap-1.5', className)}>
      <button
        type="button"
        aria-label="이전 페이지"
        disabled={page === 1}
        onClick={() => onChange(page - 1)}
        className="flex size-8 items-center justify-center rounded-full text-ink-2 transition-colors hover:bg-surface-2 hover:text-brand disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-transparent"
      >
        <CaretLeft size={15} weight="bold" />
      </button>

      {pages.map((p) => (
        <button
          key={p}
          type="button"
          aria-current={p === page ? 'page' : undefined}
          onClick={() => onChange(p)}
          className={cn(
            'tnum flex size-8 items-center justify-center rounded-full text-[13.5px] font-semibold transition-colors',
            p === page
              ? 'bg-brand text-white'
              : 'text-ink-2 hover:bg-surface-2 hover:text-brand',
          )}
        >
          {p}
        </button>
      ))}

      <button
        type="button"
        aria-label="다음 페이지"
        disabled={page === totalPages}
        onClick={() => onChange(page + 1)}
        className="flex size-8 items-center justify-center rounded-full text-ink-2 transition-colors hover:bg-surface-2 hover:text-brand disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-transparent"
      >
        <CaretRight size={15} weight="bold" />
      </button>
    </div>
  );
}
