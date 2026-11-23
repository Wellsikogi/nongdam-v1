import { useEffect, useRef, useState } from 'react';
import { CaretDown, Check } from '@phosphor-icons/react';
import { cn } from '../../lib/cn';

interface Option<T extends string> {
  value: T;
  label: string;
}

/**
 * 값 선택용 드롭다운(카테고리 필터, 정렬 기준 등)에 공통으로 쓰는 컴포넌트.
 * 바깥 클릭·Esc 로 닫히는 로직을 여기 한 곳에만 둔다 — 페이지마다 여러 개
 * (카테고리 1개 + 신호별 정렬 4개) 떠 있어도 로직을 중복하지 않는다.
 */
export default function SelectDropdown<T extends string>({
  value,
  options,
  onChange,
  size = 'md',
  className,
}: {
  value: T;
  options: Option<T>[];
  onChange: (value: T) => void;
  size?: 'sm' | 'md';
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const current = options.find((opt) => opt.value === value);

  useEffect(() => {
    if (!open) return;

    const handlePointerDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };

    document.addEventListener('mousedown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [open]);

  return (
    <div ref={ref} className={cn('relative inline-block shrink-0', className)}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="listbox"
        aria-expanded={open}
        className={cn(
          'flex w-full cursor-pointer items-center justify-between gap-2 rounded-full border font-semibold whitespace-nowrap transition-colors',
          size === 'sm' ? 'px-3.5 py-[7px] text-[13px]' : 'px-4 py-2.5 text-[13.5px]',
          open
            ? 'border-brand bg-brand-soft text-brand'
            : 'border-line-strong bg-surface text-ink-2 hover:border-brand hover:text-brand',
        )}
      >
        {current?.label}
        <CaretDown
          size={13}
          weight="bold"
          className={cn('shrink-0 transition-transform', open && 'rotate-180')}
        />
      </button>

      {open && (
        <div
          role="listbox"
          className="absolute top-[calc(100%+6px)] left-0 z-20 min-w-[136px] overflow-hidden rounded-xl border border-line bg-surface py-1 shadow-lift"
        >
          {options.map((opt) => (
            <button
              key={opt.value}
              type="button"
              role="option"
              aria-selected={opt.value === value}
              onClick={() => {
                onChange(opt.value);
                setOpen(false);
              }}
              className={cn(
                'flex w-full cursor-pointer items-center justify-between gap-2 px-3.5 py-2 text-left text-[13.5px] whitespace-nowrap transition-colors hover:bg-surface-2',
                opt.value === value ? 'font-bold text-brand' : 'text-ink-2',
              )}
            >
              {opt.label}
              {opt.value === value && <Check size={14} weight="bold" />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
