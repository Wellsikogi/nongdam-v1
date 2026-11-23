import { cn } from '../../lib/cn';
import { COMMENT_MAX_LENGTH } from '../../lib/comment';

/**
 * 댓글 박스 하단의 페이지 넘김 버튼 — `1 | 2 | 3` 형태.
 * 한 페이지를 넘길 만큼 댓글이 쌓이기 전에는 아무것도 그리지 않는다.
 */
export function CommentPagination({
  page,
  totalPages,
  onChange,
}: {
  page: number;
  totalPages: number;
  onChange: (page: number) => void;
}) {
  if (totalPages <= 1) return null;

  return (
    <nav
      aria-label="댓글 페이지"
      className="flex flex-wrap items-center justify-center border-t border-line px-[18px] py-2.5"
    >
      {Array.from({ length: totalPages }, (_, i) => i + 1).map((n) => (
        <div key={n} className="flex items-center">
          {n > 1 && (
            <span aria-hidden="true" className="select-none text-[12px] text-line-strong">
              |
            </span>
          )}
          <button
            type="button"
            aria-current={n === page ? 'page' : undefined}
            onClick={() => onChange(n)}
            className={cn(
              'tnum mx-1 min-w-7 cursor-pointer rounded-lg px-2 py-1 text-[13px] font-semibold transition-colors',
              n === page
                ? 'bg-brand-soft text-brand'
                : 'text-ink-3 hover:bg-surface-2 hover:text-brand',
            )}
          >
            {n}
          </button>
        </div>
      ))}
    </nav>
  );
}

/**
 * 입력한 글자 수 / 최대 글자 수.
 * 상한에 닿으면 상승 신호색으로 바꿔 "더 못 쓴다"는 걸 알린다 — maxLength 로 입력이
 * 막히기만 하면 왜 안 써지는지 알 수 없기 때문이다.
 */
export function CommentCounter({ length }: { length: number }) {
  return (
    <span
      className={cn(
        'tnum shrink-0 text-[12px] font-semibold',
        length >= COMMENT_MAX_LENGTH ? 'text-up-ink' : 'text-ink-3',
      )}
    >
      {length}/{COMMENT_MAX_LENGTH}
    </span>
  );
}
