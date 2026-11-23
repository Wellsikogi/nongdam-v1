import { useEffect, useRef, useState, type FormEvent } from 'react';
import { MagnifyingGlass } from '@phosphor-icons/react';
import { cn } from '../../lib/cn';

/**
 * 목록 페이지 안에서 바로 검색할 때 쓰는 검색창.
 * size="sm"(기본) — 필터 칩 줄 옆에 붙는 컴팩트 버전.
 * size="lg" — 홈 히어로의 SearchBar 와 같은 디자인(돋보기 + 인풋 + "검색" 버튼)을
 *   가져오되, 배경 패널 없이 가로로 넓게 쓰는 버전 (가격정보 페이지용). 세로 크기는
 *   옆에 나란히 두는 SelectDropdown(size="md")과 맞추려고 같은 py/text 크기를 쓴다.
 * live — 타이핑하는 대로(150ms 뒤) onSearch 를 부른다. 받아둔 목록을 화면에서 거르는 페이지용.
 *   서버에 묻는 페이지는 켜지 않는다 (Enter·버튼으로만). 기본 꺼짐.
 */
export default function InlineSearch({
  placeholder,
  defaultValue = '',
  onSearch,
  size = 'sm',
  live = false,
  maxLength,
  className,
}: {
  placeholder: string;
  defaultValue?: string;
  onSearch: (query: string) => void;
  size?: 'sm' | 'lg';
  live?: boolean;
  maxLength?: number;
  className?: string;
}) {
  const [value, setValue] = useState(defaultValue);

  // onSearch 가 렌더마다 새 함수여도 타이머를 다시 걸지 않도록 ref 로 잡아둔다
  const onSearchRef = useRef(onSearch);
  onSearchRef.current = onSearch;
  useEffect(() => {
    if (!live) return;
    const timer = window.setTimeout(() => onSearchRef.current(value.trim()), 150);
    return () => window.clearTimeout(timer);
  }, [live, value]);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    onSearch(value.trim());
  };

  if (size === 'lg') {
    return (
      <form onSubmit={handleSubmit} role="search" className={cn('relative w-full', className)}>
        <MagnifyingGlass
          size={18}
          weight="bold"
          className="pointer-events-none absolute top-1/2 left-4 -translate-y-1/2 text-ink-decor"
        />
        <input
          type="search"
          maxLength={maxLength}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          placeholder={placeholder}
          aria-label={placeholder}
          className="w-full rounded-full border border-line-strong bg-surface py-2.5 pr-[92px] pl-10 text-[13.5px] text-ink outline-none transition placeholder:text-ink-decor focus:border-brand focus:ring-2 focus:ring-brand-soft"
        />
        <button
          type="submit"
          className="absolute top-1/2 right-1.5 -translate-y-1/2 cursor-pointer rounded-full bg-brand px-4 py-[7px] text-[13px] font-semibold text-white transition-colors hover:bg-brand-hover"
        >
          검색
        </button>
      </form>
    );
  }

  return (
    <form onSubmit={handleSubmit} role="search" className={cn('relative w-full sm:w-[260px]', className)}>
      <MagnifyingGlass
        size={17}
        weight="bold"
        className="pointer-events-none absolute top-1/2 left-3.5 -translate-y-1/2 text-ink-decor"
      />
      <input
        type="search"
        maxLength={maxLength}
        value={value}
        onChange={(e) => setValue(e.target.value)}
        placeholder={placeholder}
        aria-label={placeholder}
        className="w-full rounded-full border border-line-strong bg-surface py-[7px] pr-4 pl-9.5 text-[13.5px] text-ink outline-none transition placeholder:text-ink-decor focus:border-brand focus:ring-2 focus:ring-brand-soft"
      />
    </form>
  );
}
