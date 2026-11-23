import { useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import type { PriceItem, PriceSignal, ProduceCategory } from '../../types';
import { fetchPrices } from '../../api/prices';
import { SIGNAL_META } from '../../lib/signal';
import { CATEGORY_LABEL } from '../../lib/produceCategory';
import { FORECAST_WINDOW_NOTE, PRICE_BASIS_NOTE } from '../../lib/priceUnit';
import { cn } from '../../lib/cn';
import PriceCard from '../../components/common/PriceCard';
import InlineSearch from '../../components/common/InlineSearch';
import LoadingSplash from '../../components/common/LoadingSplash';
import ForecastAccuracyBoard from '../../components/price/ForecastAccuracyBoard';
import SelectDropdown from '../../components/ui/Dropdown';
import { PageHead } from '../../components/ui/Section';
import RowPager from '../../components/ui/RowPager';

/**
 * 가격정보 목록 — 기획서 ② 가격정보 (핵심 기능)
 * MVP 대상 5개 품목: 배추, 양파, 사과, 딸기, 쌀
 *
 * 태그 필터 대신, 가격 신호(상승/하락)별로 한 줄씩 가로로 늘어놓는다.
 * 한 줄은 항상 4x2(8개)만 보여주고, 그보다 많은 품목은 줄 오른쪽의 좌·우 버튼으로
 * 8개씩 넘겨서 본다 (펼치기·페이지 번호 없이 높이가 고정된다). 줄마다 정렬 기준
 * (조회수/변동순/이름순/가격순)을 따로 고를 수 있고, 위쪽 카테고리 드롭다운
 * (전체/과일/채소/곡물)과 검색어가 모든 줄에 공통으로 적용된다.
 */
type SortKey = 'views' | 'change' | 'name' | 'priceAsc' | 'priceDesc';
type CategoryFilter = 'all' | ProduceCategory;

const SIGNAL_ORDER: readonly PriceSignal[] = ['up', 'down'];
const PAGE_SIZE = 8; // 4 x 2 — 줄마다 항상 이 개수만 보여준다

const CATEGORY_OPTIONS: { value: CategoryFilter; label: string }[] = [
  { value: 'all', label: '전체' },
  { value: 'fruit', label: CATEGORY_LABEL.fruit },
  { value: 'vegetable', label: CATEGORY_LABEL.vegetable },
  { value: 'grain', label: CATEGORY_LABEL.grain },
];

/**
 * "변동순"은 **전일 대비** 등락 폭(절댓값)이 큰 순서다 — 예측값이 아니다.
 * 상승·하락 탭도 같은 전일 대비 기준으로 가르므로(api/prices.ts toSignal) 탭과 정렬의
 * 기준이 일치한다. 한때 탭은 AI 예측 방향으로, 정렬은 전일 대비로 갈려 있어 "변동순인데
 * 예측 기준 아니냐"는 QA 지적이 있었다. 라벨에 기준을 적어 두 번 묻지 않게 한다.
 */
const SORT_OPTIONS: { value: SortKey; label: string }[] = [
  { value: 'views', label: '조회수' },
  { value: 'change', label: '전일 대비 변동순' },
  { value: 'name', label: '이름순' },
  { value: 'priceAsc', label: '가격 낮은 순' },
  { value: 'priceDesc', label: '가격 높은 순' },
];

function sortItems(items: PriceItem[], key: SortKey): PriceItem[] {
  const sorted = [...items];
  switch (key) {
    case 'views':
      return sorted.sort((a, b) => b.views - a.views);
    case 'change':
      return sorted.sort((a, b) => Math.abs(b.changePct) - Math.abs(a.changePct));
    case 'name':
      return sorted.sort((a, b) => a.name.localeCompare(b.name, 'ko'));
    case 'priceAsc':
      return sorted.sort((a, b) => a.price - b.price);
    case 'priceDesc':
      return sorted.sort((a, b) => b.price - a.price);
  }
}

export default function PricePage() {
  const [prices, setPrices] = useState<PriceItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [category, setCategory] = useState<CategoryFilter>('all');
  const [sortBySignal, setSortBySignal] = useState<Record<PriceSignal, SortKey>>({
    up: 'views',
    down: 'views',
  });
  const [pageBySignal, setPageBySignal] = useState<Partial<Record<PriceSignal, number>>>({});
  const [searchParams, setSearchParams] = useSearchParams();
  const query = searchParams.get('q')?.trim() ?? '';

  useEffect(() => {
    fetchPrices()
      .then(setPrices)
      .catch(console.error)
      .finally(() => setLoading(false));
  }, []);

  const filtered = useMemo(() => {
    let result = prices;
    if (category !== 'all') {
      result = result.filter((p) => p.category === category);
    }
    if (query) {
      result = result.filter((p) => p.name.includes(query));
    }
    return result;
  }, [prices, category, query]);

  // 필터가 바뀌면 이전 페이지 번호가 더 이상 유효하지 않을 수 있어 전부 1페이지로 되돌린다.
  useEffect(() => {
    setPageBySignal({});
  }, [filtered]);

  const rows = useMemo(
    () =>
      SIGNAL_ORDER.map((signal) => ({
        signal,
        items: sortItems(
          filtered.filter((p) => p.signal === signal),
          sortBySignal[signal],
        ),
      })).filter((row) => row.items.length > 0),
    [filtered, sortBySignal],
  );

  return (
    <>
      <PageHead
        title="가격 정보"
        desc={
          query ? (
            `"${query}" 검색 결과입니다.`
          ) : (
            <>
              현재 가격과 단기 예상 가격, 변동 원인을 한눈에 확인하세요.
              <span className="mt-1 block text-[13px] text-ink-3">
                {PRICE_BASIS_NOTE} {FORECAST_WINDOW_NOTE}
              </span>
            </>
          )
        }
      />

      <div className="mb-9 flex flex-col gap-3 sm:flex-row sm:items-center">
        <SelectDropdown value={category} options={CATEGORY_OPTIONS} onChange={setCategory} />
        <InlineSearch
          size="lg"
          placeholder="배추, 양파, 사과처럼 궁금한 농산물을 검색해보세요"
          defaultValue={query}
          onSearch={(q) => setSearchParams(q ? { q } : {})}
          className="flex-1"
        />
      </div>

      {loading ? (
        <LoadingSplash />
      ) : rows.length === 0 ? (
        <p className="rounded-xl border border-dashed border-line-strong bg-surface px-5 py-6 text-center text-[13.5px] text-ink-3">
          해당하는 품목이 없어요.
        </p>
      ) : (
        <div className="space-y-10">
          {rows.map(({ signal, items }) => {
            const meta = SIGNAL_META[signal];
            const totalPages = Math.max(1, Math.ceil(items.length / PAGE_SIZE));
            // 필터가 바뀌어 품목 수가 줄면 이전 페이지 번호가 범위를 넘을 수 있다.
            const page = Math.min(pageBySignal[signal] ?? 1, totalPages);
            const visibleItems = items.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);
            const goToPage = (next: number) =>
              setPageBySignal((prev) => ({
                ...prev,
                [signal]: Math.min(totalPages, Math.max(1, next)),
              }));

            return (
              <section key={signal}>
                <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-3">
                    <span
                      className={cn(
                        'inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[13px] font-semibold',
                        meta.badge,
                      )}
                    >
                      {meta.icon} {meta.label}
                    </span>
                    <span className="text-[13px] text-ink-3">{items.length}개</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <RowPager
                      page={page}
                      totalPages={totalPages}
                      onChange={goToPage}
                      label={meta.label}
                    />
                    <SelectDropdown
                      size="sm"
                      value={sortBySignal[signal]}
                      options={SORT_OPTIONS}
                      onChange={(value) => {
                        setSortBySignal((prev) => ({ ...prev, [signal]: value }));
                        setPageBySignal((prev) => ({ ...prev, [signal]: 1 }));
                      }}
                    />
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
                  {/* 항상 4x2(8개). 나머지는 줄 오른쪽 좌·우 버튼으로 넘긴다. */}
                  {visibleItems.map((item) => (
                    <Link key={item.itemId} to={`/prices/${item.itemId}`} className="group block">
                      <PriceCard item={item} />
                    </Link>
                  ))}
                </div>
              </section>
            );
          })}
        </div>
      )}

      {!loading && <ForecastAccuracyBoard items={prices} />}
    </>
  );
}
