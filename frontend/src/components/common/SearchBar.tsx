import { useEffect, useId, useMemo, useRef, useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { MagnifyingGlass } from '@phosphor-icons/react';
import type { PriceItem } from '../../types';
import { searchProduce, type ProduceSearchResult } from '../../lib/produceSearch';
import { SEARCH_MAX_LENGTH } from '../../lib/search';
import { SIGNAL_META, formatChange } from '../../lib/signal';
import { formatPricePerKg } from '../../lib/priceUnit';
import { cn } from '../../lib/cn';
import ProduceIcon from './ProduceIcon';
import FavoriteButton from './FavoriteButton';

/**
 * 홈 상단의 큰 검색창.
 *
 * 입력하는 동안 아래에 후보를 펼쳐서, 상세페이지로 들어가기 전에 필요한 값을
 * 바로 확인할 수 있게 한다 — 현재가 · 전일 대비 · 향후 전망 · 관심 등록 여부.
 * 검색 범위와 매칭 규칙(품목명 + 품종명)은 lib/produceSearch 에 모아뒀다.
 * 제출하면 기존대로 /prices?q= 로 이동해 전체 결과를 본다.
 */
export default function SearchBar({ prices }: { prices: PriceItem[] }) {
  const [value, setValue] = useState('');
  const [open, setOpen] = useState(false);
  const wrapRef = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();
  const listId = useId();

  const results = useMemo(() => searchProduce(value, prices), [value, prices]);
  const query = value.trim();

  // 바깥을 클릭하면 결과창을 닫는다.
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (!wrapRef.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, [open]);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    setOpen(false);
    navigate(query ? `/prices?q=${encodeURIComponent(query)}` : '/prices');
  };

  return (
    <div ref={wrapRef} className="relative w-full">
      <form onSubmit={handleSubmit} role="search" className="relative w-full">
        <MagnifyingGlass
          size={22}
          weight="bold"
          className="pointer-events-none absolute top-1/2 left-5 -translate-y-1/2 text-ink-decor"
        />
        <input
          type="search"
          maxLength={SEARCH_MAX_LENGTH}
          value={value}
          onChange={(e) => {
            setValue(e.target.value);
            setOpen(true);
          }}
          onFocus={() => setOpen(true)}
          onKeyDown={(e) => e.key === 'Escape' && setOpen(false)}
          placeholder="배추, 알배추처럼 품목명·품종명으로 검색해보세요"
          aria-label="농산물 검색"
          aria-expanded={open && query.length > 0}
          aria-controls={listId}
          autoComplete="off"
          className="w-full rounded-full border border-line-strong bg-surface py-4 pr-32 pl-13 text-[15px] text-ink outline-none transition placeholder:text-ink-decor focus:border-brand focus:ring-3 focus:ring-brand-soft sm:text-base"
        />
        <button
          type="submit"
          className="absolute top-1/2 right-2 -translate-y-1/2 cursor-pointer rounded-full bg-brand px-5 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-brand-hover"
        >
          검색
        </button>
      </form>

      {open && query.length > 0 && (
        <div
          id={listId}
          className="absolute top-[calc(100%+8px)] right-0 left-0 z-30 overflow-hidden rounded-2xl border border-line bg-surface text-left shadow-lift"
        >
          {results.length === 0 ? (
            <p className="px-5 py-6 text-center text-[13.5px] text-ink-3">
              "{query}"와 일치하는 농산물이 없어요. 품목명이나 품종명으로 검색해보세요.
            </p>
          ) : (
            <ul>
              {results.map((result) => (
                <li key={result.itemId} className="border-b border-line last:border-0">
                  <SearchResultRow result={result} onNavigate={() => setOpen(false)} />
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

/**
 * 결과 한 줄. 가격 데이터가 있으면 현재가·전일 대비·전망까지 펼치고,
 * 아직 수집 전인 품목은 같은 줄에 "가격 데이터 준비 중"으로 솔직하게 알린다
 * (검색은 되는데 클릭하면 빈 화면이 나오는 상황을 만들지 않기 위해서다).
 */
function SearchResultRow({
  result,
  onNavigate,
}: {
  result: ProduceSearchResult;
  onNavigate: () => void;
}) {
  const { item } = result;

  const body = (
    <>
      <ProduceIcon itemId={result.itemId} size={34} />
      <div className="min-w-0 flex-1">
        <div className="flex items-baseline gap-1.5">
          <span className="font-display text-[15px] font-bold">{result.name}</span>
        </div>
        {item ? (
          <div className="mt-0.5 truncate text-[12px] text-ink-3">{item.forecast}</div>
        ) : (
          <div className="mt-0.5 text-[12px] text-ink-decor">가격 데이터 준비 중</div>
        )}
      </div>
      {item && (
        <div className="text-right">
          <div className="tnum font-display text-[15px] font-bold">
            {formatPricePerKg(item.price)}
          </div>
          <div className={cn('tnum text-[12px] font-semibold', SIGNAL_META[item.signal].text)}>
            전일 대비 {formatChange(item.changePct)}
          </div>
        </div>
      )}
    </>
  );

  if (!item) {
    return (
      <div className="flex items-center gap-3 px-4 py-3 opacity-70">
        {body}
        <span className="rounded-full bg-surface-2 px-2 py-1 text-[11px] font-semibold text-ink-3">
          준비 중
        </span>
      </div>
    );
  }

  return (
    <div className="flex items-center gap-3 px-4 py-3 transition-colors hover:bg-surface-2">
      <Link
        to={`/prices/${item.itemId}`}
        onClick={onNavigate}
        className="flex min-w-0 flex-1 items-center gap-3"
      >
        {body}
      </Link>
      {/* 관심 등록 여부 — 하트가 채워져 있으면 이미 등록된 품목이다 */}
      <FavoriteButton itemId={item.itemId} name={item.name} size={18} />
    </div>
  );
}
