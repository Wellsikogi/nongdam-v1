import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { Link, useLocation } from 'react-router-dom';
import type { PriceItem, Recipe } from '../../types';
import { fetchPrices } from '../../api/prices';
import { fetchRecipes } from '../../api/recipes';
import { rankByIngredientDrop, type RecipeCost } from '../../lib/recipeCost';
import { SIGNAL_META, formatChange } from '../../lib/signal';
import { findCheapestForecast, formatKoreanDate, toSeries } from '../../lib/priceSeries';
import { useFavorites } from '../../context/FavoritesContext';
import { useRecipeLikes } from '../../context/RecipeLikesContext';
import { cn } from '../../lib/cn';
import { scrollToId } from '../../lib/lenisInstance';
import { PRODUCE_CATALOG } from '../../lib/produceCatalog';
import {
  FORECAST_WINDOW_NOTE,
  PRICE_BASIS_NOTE,
  formatPieceEstimate,
  formatPricePerKg,
  pieceEstimate,
} from '../../lib/priceUnit';
import PriceBadge from '../../components/common/PriceBadge';
import ProduceIcon from '../../components/common/ProduceIcon';
import RotatingText from '../../components/common/RotatingText';
import FavoriteButton from '../../components/common/FavoriteButton';
import SearchBar from '../../components/common/SearchBar';
import LineChart from '../../components/common/LineChart';
import RecipeCard from '../../components/recipe/RecipeCard';

/**
 * 메인페이지 구성
 * 1 검색            — 품목명·품종명으로 찾고, 결과에서 바로 현재가/전일 대비/전망/관심 등록
 * 2 오늘의 장보기    — 전일 대비 저렴해진 / 비싸진 품목
 * 3 미래의 장보기    — 예측 구간에서 가장 싸질 품목 (언제 · 얼마 · 지금 대비)
 * 4 이번 주 가격 전망 — 관심 품목을 앞쪽에 놓고, 날짜축과 호버 툴팁이 있는 그래프로
 * 5 레시피           — 재료비가 내린 추천 레시피와 좋아요 순 인기 레시피, 레시피 마당 연결
 */
const LIST_LIMIT = 4;
/**
 * 가격 전망 카드 노출 개수. 품목이 36종이라 전부 깔면 그래프 36장이 세로로 이어져
 * 메인페이지가 4천 px 넘게 길어진다. 관심 품목이 앞으로 정렬되므로, 사용자가 보고
 * 싶은 것은 이 안에 들어오고 나머지는 가격정보 페이지에서 본다.
 */
const FORECAST_LIMIT = 6;
/** 메인페이지 아래 추천/인기 레시피를 각각 몇 개씩 보여줄지 */
const RECIPE_LIMIT = 2;

interface FuturePick {
  item: PriceItem;
  cheapest: { date: string; price: number; changePct: number };
}

export default function HomePage() {
  const [prices, setPrices] = useState<PriceItem[]>([]);
  const [recipes, setRecipes] = useState<Recipe[]>([]);
  const [loading, setLoading] = useState(true);
  const { favoriteIds } = useFavorites();
  const { sortByLikes } = useRecipeLikes();
  const { hash } = useLocation();

  // 레시피 두 줄은 가격이 있어야 재료비 순서를 매길 수 있어서 둘을 같이 받는다.
  useEffect(() => {
    Promise.all([fetchPrices(), fetchRecipes()])
      .then(([priceList, recipeList]) => {
        setPrices(priceList);
        setRecipes(recipeList);
      })
      .finally(() => setLoading(false));
  }, []);

  // 관심 품목 토스트의 "관심 품목 보기" 로 다른 페이지에서 넘어온 경우
  useEffect(() => {
    if (hash === '#favorites' && !loading) {
      scrollToId('favorites');
    }
  }, [hash, loading]);

  const cheapest = useMemo(
    () => [...prices].filter((p) => p.changePct < 0).sort((a, b) => a.changePct - b.changePct),
    [prices],
  );
  const priciest = useMemo(
    () => [...prices].filter((p) => p.changePct > 0).sort((a, b) => b.changePct - a.changePct),
    [prices],
  );

  /** 미래의 장보기 — 예측 구간 안에서 지금보다 싸지는 품목을, 낙폭이 큰 순서로 */
  const futurePicks = useMemo<FuturePick[]>(
    () =>
      prices
        .map((item) => ({ item, cheapest: findCheapestForecast(item) }))
        .filter((pick): pick is FuturePick => pick.cheapest !== null && pick.cheapest.changePct < 0)
        .sort((a, b) => a.cheapest.changePct - b.cheapest.changePct),
    [prices],
  );

  /**
   * 가격 전망 카드 순서 — 관심 품목을 앞으로 당긴다.
   * 화면에 머무는 동안 하트를 눌렀다고 카드가 즉시 자리를 바꾸면 보고 있던 카드가
   * 튀어버리므로, 순서 기준이 되는 관심 목록은 데이터를 새로 받는 시점(= 새로고침·
   * 재접속으로 이 페이지를 다시 마운트할 때)에만 스냅샷으로 갱신한다.
   */
  const [pinnedIds, setPinnedIds] = useState<string[]>([]);
  useEffect(() => {
    if (prices.length === 0) return;
    setPinnedIds(favoriteIds);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [prices]);

  const forecastItems = useMemo(
    () =>
      // sort 는 안정 정렬이라 관심 품목이 아닌 것들끼리는 원래 순서가 그대로 유지된다.
      [...prices].sort(
        (a, b) => Number(pinnedIds.includes(b.itemId)) - Number(pinnedIds.includes(a.itemId)),
      ),
    [prices, pinnedIds],
  );

  /**
   * 아래 레시피 두 줄. 추천은 재료비가 어제보다 내린 레시피를 낙폭 순으로,
   * 인기는 좋아요 많은 순으로 각각 RECIPE_LIMIT 개만 보여준다.
   */
  const rankedRecipes = useMemo(
    () => rankByIngredientDrop(recipes, prices),
    [recipes, prices],
  );
  const recipeCostById = useMemo(
    () => new Map(rankedRecipes.map((cost) => [cost.recipe.id, cost])),
    [rankedRecipes],
  );
  // 인기 줄을 먼저 확정한다. 두 줄에 같은 카드를 겹쳐 놓지 않으려고 한쪽을 빼야 하는데,
  // 예전처럼 추천을 먼저 채우면 좋아요 1위가 추천 줄에 걸렸을 때 인기 줄에서 사라져
  // "인기 레시피가 좋아요 순이 아니다"로 보였다. 추천은 낙폭 순이라 다음 후보로 밀어도
  // 섹션의 뜻이 유지되지만, 인기 줄에서 1위가 빠지면 섹션 자체가 말이 안 된다.
  const popularRecipes = useMemo(
    () => sortByLikes(recipes).slice(0, RECIPE_LIMIT),
    [recipes, sortByLikes],
  );
  const recommendedRecipes = useMemo(() => {
    const shown = new Set(popularRecipes.map((recipe) => recipe.id));
    return rankedRecipes
      .filter((cost) => cost.changePct < 0 && !shown.has(cost.recipe.id))
      .slice(0, RECIPE_LIMIT)
      .map((cost) => cost.recipe);
  }, [rankedRecipes, popularRecipes]);

  return (
    <>
      {/* ---------- 1. 검색 ---------- */}
      <section className="mb-12 rounded-[24px] border border-green-200 bg-brand-soft px-6 py-10 text-center sm:px-10 sm:py-12">
        {/* 로테이팅 배지는 제목 밖에 둔다 — h1 안에 넣으면 heading 의 이름이
            2초마다 바뀌어 보조기기 쪽에서 제목을 특정할 수 없다. */}
        <div className="flex flex-wrap items-center justify-center gap-x-3.5 gap-y-2">
          <RotatingText
            texts={PRODUCE_CATALOG.map((produce) => produce.name)}
            leading={(index) => {
              const produce = PRODUCE_CATALOG[index];
              return produce ? <ProduceIcon itemId={produce.itemId} size={38} /> : null;
            }}
            /* 글자 크기는 옆 제목과 같은 clamp 를 쓴다 — 두 값이 갈리면 화면 폭에 따라
               한쪽만 커져 눈에 띄므로 반드시 같이 움직여야 한다. */
            mainClassName="rounded-[14px] bg-green-700 px-4 py-2.5 text-[clamp(24px,3.2vw,32px)] font-bold tracking-[-0.02em] text-on-dark shadow-card"
            rotationInterval={2000}
            staggerFrom="last"
            staggerDuration={0.025}
          />
          <h1 className="text-[clamp(24px,3.2vw,32px)] font-extrabold tracking-[-0.02em] text-green-900">
            오늘 살까, 기다릴까?
          </h1>
        </div>
        <p className="mt-2 mb-7 text-[15px] text-ink-2">
          궁금한 농산물을 검색하면 지금 가격과 7일 예측을 바로 보여드려요.
        </p>
        <div className="mx-auto max-w-[560px]">
          <SearchBar prices={prices} />
        </div>
      </section>

      {/* ---------- 2. 오늘의 장보기 ---------- */}
      <SectionHeading
        title="오늘의 장보기"
        desc={`오늘 저렴해진 품목과 비싸진 품목이에요. 옆의 변동률은 어제와 비교한 값이에요. ${PRICE_BASIS_NOTE}`}
      />
      <div className="mb-14 grid gap-6 sm:grid-cols-2">
        <ShoppingGroup
          heading="저렴해진 농산물"
          tone="down"
          items={cheapest}
          loading={loading}
          emptyText="오늘은 가격이 내린 품목이 없어요."
        />
        <ShoppingGroup
          heading="비싸진 농산물"
          tone="up"
          items={priciest}
          loading={loading}
          emptyText="오늘은 가격이 오른 품목이 없어요."
        />
      </div>

      {/* ---------- 3. 미래의 장보기 ---------- */}
      <SectionHeading
        title="미래의 장보기"
        desc={`앞으로 7일 예측 중 가장 싸지는 날과 그날의 예상 가격(원/kg)이에요. 옆의 변동률은 오늘 가격과 비교한 값이에요. 급하지 않다면 기다려보세요. ${FORECAST_WINDOW_NOTE}`}
      />
      <div className="mb-14">
        <FutureGroup items={futurePicks} loading={loading} />
      </div>

      {/* ---------- 4. 이번 주 가격 전망 ---------- */}
      <SectionHeading
        title="이번 주 가격 전망"
        desc={`실선은 실제가, 점선은 예상가예요(원/kg). 가로 점선은 앞으로 7일 중 가장 싼 예상 가격이고, 그래프에 마우스를 올리면 날짜별 가격을 볼 수 있어요. ${FORECAST_WINDOW_NOTE}`}
        aside={
          /* 인기 레시피 섹션의 링크와 같은 모양 — 면 없이 딥그린 글씨로만 */
          <Link
            to="/prices"
            className="shrink-0 text-[15.5px] whitespace-nowrap text-brand transition-colors hover:text-brand-hover"
          >
            가격 정보 보기 →
          </Link>
        }
      />
      <div
        id="favorites"
        className="mb-14 grid scroll-mt-24 grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3"
      >
        {loading
          ? Array.from({ length: 3 }).map((_, i) => (
              <div key={i} className="h-[210px] animate-pulse rounded-xl bg-surface-2" />
            ))
          : /* 다른 섹션과 같이 한 번에 그린다 — 스크롤에 맞춰 하나씩 스며들게 하면
               (Reveal) 카드가 뷰포트에 들어올 때까지 비어 있어 품목 아이콘이
               뒤늦게 나타나는 것처럼 보인다. */
            forecastItems
              .slice(0, FORECAST_LIMIT)
              .map((item) => (
                <ForecastCard
                  key={item.itemId}
                  item={item}
                  pinned={pinnedIds.includes(item.itemId)}
                />
              ))}
      </div>

      {/* ---------- 5. 레시피 ---------- */}
      <SectionHeading
        title="레시피"
        desc="재료비가 가장 많이 싸진 추천 요리와, 좋아요를 많이 받은 인기 요리예요."
        aside={
          /* 가격 상세페이지의 같은 링크와 동일한 모양 — 면 없이 딥그린 글씨로만 */
          <Link
            to="/recipes"
            className="shrink-0 text-[15.5px] whitespace-nowrap text-brand transition-colors hover:text-brand-hover"
          >
            레시피 마당 보기 →
          </Link>
        }
      />
      <div className="grid gap-6 sm:grid-cols-2">
        <RecipeGroup
          heading="추천 레시피"
          tone="down"
          recipes={recommendedRecipes}
          costById={recipeCostById}
          loading={loading}
          emptyText="어제보다 재료비가 내린 요리가 아직 없어요."
        />
        <RecipeGroup
          heading="인기 레시피"
          tone="brand"
          recipes={popularRecipes}
          costById={recipeCostById}
          loading={loading}
          emptyText="아직 좋아요를 받은 레시피가 없어요."
        />
      </div>
    </>
  );
}

function SectionHeading({
  title,
  desc,
  aside,
}: {
  title: string;
  desc?: string;
  aside?: ReactNode;
}) {
  return (
    <div className="mb-4 flex items-start justify-between gap-4">
      <div>
        <h2 className="flex items-center gap-2.5 text-[19px] font-bold">
          <span aria-hidden="true" className="h-5 w-[5px] shrink-0 rounded-sm bg-brand" />
          {title}
        </h2>
        {desc && <p className="mt-1 pl-3.5 text-[13.5px] text-ink-3">{desc}</p>}
      </div>
      {aside}
    </div>
  );
}

/**
 * 목록 줄의 가격 칸 — 위에 원/kg, 아래에 "1포기(약 3kg) 약 8,490원".
 * 포기·개 기준표에 없는 품목은 원/kg 한 줄만 나온다.
 */
function PriceCell({ price, itemId }: { price: number; itemId: string }) {
  const estimate = pieceEstimate(itemId, price);
  return (
    <span className="flex flex-col items-end">
      <span className="tnum font-display text-sm">{formatPricePerKg(price)}</span>
      {estimate && (
        <span className="tnum text-[11px] text-ink-3" title={estimate.basis}>
          {formatPieceEstimate(estimate)}
        </span>
      )}
    </span>
  );
}

/** 오늘의 장보기 — 저렴/비싸진 품목 리스트 (카드 대신 divide-y 로) */
function ShoppingGroup({
  heading,
  tone,
  items,
  loading,
  emptyText,
}: {
  heading: string;
  tone: 'up' | 'down';
  items: PriceItem[];
  loading: boolean;
  emptyText: string;
}) {
  const toneClass = tone === 'up' ? 'border-up/25 bg-up-soft' : 'border-down/25 bg-down-soft';
  const headingClass = tone === 'up' ? 'text-up-ink' : 'text-down-ink';

  return (
    <div className={cn('rounded-2xl border p-5', toneClass)}>
      <h3 className={cn('mb-1 font-display text-[15px] font-bold', headingClass)}>{heading}</h3>
      {loading ? (
        <div className="mt-3 space-y-2.5">
          {Array.from({ length: 2 }).map((_, i) => (
            <div key={i} className="h-12 animate-pulse rounded-lg bg-surface/60" />
          ))}
        </div>
      ) : items.length === 0 ? (
        <p className="mt-3 text-sm text-ink-3">{emptyText}</p>
      ) : (
        <ul className="mt-2">
          {items.slice(0, LIST_LIMIT).map((item) => (
            <li key={item.itemId} className="border-b border-current/10 py-2.5 last:border-0 last:pb-0">
              <Link to={`/prices/${item.itemId}`} className="flex items-center gap-3">
                <ProduceIcon itemId={item.itemId} size={32} />
                <span className="flex-1 font-display text-sm font-bold">{item.name}</span>
                {/* 가격은 원/kg 로 통일하고, 포기·개로 사는 품목은 1단위 값을 아래 줄에 덧붙인다
                    (lib/priceUnit). 두 목록이 나란히 놓이므로 아래 "미래의 장보기"와 규칙이 같다 */}
                <PriceCell price={item.price} itemId={item.itemId} />
                <span className={cn('tnum w-14 text-right text-xs font-semibold', headingClass)}>
                  {formatChange(item.changePct)}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/**
 * 미래의 장보기 — 오늘의 장보기와 같은 리스트 형식이지만, 값 대신 "언제 · 얼마 ·
 * 지금 대비"를 보여준다. 예측 하락 품목만 담기므로 하락 톤 패널 하나로 둔다.
 */
function FutureGroup({ items, loading }: { items: FuturePick[]; loading: boolean }) {
  if (loading) {
    return (
      <div className="rounded-2xl border border-down/25 bg-down-soft p-5">
        <div className="space-y-2.5">
          {Array.from({ length: 3 }).map((_, i) => (
            <div key={i} className="h-12 animate-pulse rounded-lg bg-surface/60" />
          ))}
        </div>
      </div>
    );
  }

  if (items.length === 0) {
    return (
      <div className="rounded-2xl border border-down/25 bg-down-soft p-5">
        <p className="text-sm text-ink-3">
          지금이 가장 싼 시점이에요. 더 내려갈 것으로 보이는 품목이 없어요.
        </p>
      </div>
    );
  }

  return (
    <div className="rounded-2xl border border-down/25 bg-down-soft p-5">
      <h3 className="mb-1 font-display text-[15px] font-bold text-down-ink">
        곧 싸질 농산물
      </h3>
      <ul className="mt-2">
        {items.slice(0, LIST_LIMIT + 1).map(({ item, cheapest }) => (
          <li
            key={item.itemId}
            className="border-b border-current/10 py-2.5 last:border-0 last:pb-0"
          >
            <Link to={`/prices/${item.itemId}`} className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <ProduceIcon itemId={item.itemId} size={32} />
              <span className="font-display text-sm font-bold">{item.name}</span>
              <span className="flex-1 text-xs whitespace-nowrap text-ink-3">
                {formatKoreanDate(cheapest.date)} 최저가 예상
              </span>
              <PriceCell price={cheapest.price} itemId={item.itemId} />
              <span className="tnum w-14 text-right text-xs font-semibold text-down-ink">
                {formatChange(cheapest.changePct)}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** 가격 전망 카드 — 날짜축과 호버 툴팁이 있는 그래프 */
function ForecastCard({ item, pinned }: { item: PriceItem; pinned: boolean }) {
  const meta = SIGNAL_META[item.signal];

  return (
    <div className="h-full rounded-2xl border border-line bg-surface p-4 shadow-card transition-shadow hover:shadow-lift">
      <div className="mb-1 flex items-center justify-between gap-2">
        <Link to={`/prices/${item.itemId}`} className="flex min-w-0 items-center gap-2">
          <ProduceIcon itemId={item.itemId} size={28} />
          <span className="font-display truncate text-sm font-bold">{item.name}</span>
          {pinned && (
            <span className="shrink-0 rounded-full bg-brand-soft px-1.5 py-0.5 text-[10.5px] font-semibold text-brand">
              관심
            </span>
          )}
        </Link>
        <div className="flex shrink-0 items-center gap-1.5">
          <FavoriteButton itemId={item.itemId} name={item.name} size={16} />
          <PriceBadge signal={item.signal} />
        </div>
      </div>
      {/* 그래프는 링크 밖에 둔다 — 툴팁을 보려고 올린 마우스가 클릭으로 이어지지 않게. */}
      <div className={cn('w-full', meta.text)}>
        <LineChart points={toSeries(item)} width={280} height={104} unit="원/kg" />
      </div>
      <div className="mt-1 flex items-center justify-between text-xs text-ink-3">
        <span>지금 {formatPricePerKg(item.price)}</span>
        <span>7일 후 예상 {formatPricePerKg(item.forecastPrice)}</span>
      </div>
    </div>
  );
}

/**
 * 메인페이지 아래 레시피 묶음 — 왼쪽 추천 / 오른쪽 인기.
 * 카드를 누르면 레시피 상세로 가고, 뒤로 오면 이 자리로 돌아온다
 * (state.from 을 넘겨 상세의 뒤로 링크를 "메인으로" 로 만든다).
 */
function RecipeGroup({
  heading,
  tone,
  recipes,
  costById,
  loading,
  emptyText,
}: {
  heading: string;
  tone: 'down' | 'brand';
  recipes: Recipe[];
  costById: Map<string, RecipeCost>;
  loading: boolean;
  emptyText: string;
}) {
  const toneClass =
    tone === 'down' ? 'border-down/25 bg-down-soft' : 'border-green-200 bg-brand-soft';
  const headingClass = tone === 'down' ? 'text-down-ink' : 'text-brand';

  return (
    <div className={cn('rounded-2xl border p-5', toneClass)}>
      <h3 className={cn('mb-3 font-display text-[15px] font-bold', headingClass)}>{heading}</h3>
      {loading ? (
        <div className="grid gap-3 sm:grid-cols-2">
          {Array.from({ length: RECIPE_LIMIT }).map((_, i) => (
            <div key={i} className="h-[330px] animate-pulse rounded-xl bg-surface/60" />
          ))}
        </div>
      ) : recipes.length === 0 ? (
        <p className="text-sm text-ink-3">{emptyText}</p>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          {/* 썸네일을 켠다(QA: 추천 레시피에 썸네일 노출). 한 묶음이 화면 절반 폭을
              2칸으로 나누므로 카드 폭이 레시피 마당의 4열 카드와 비슷해 16:9 이미지가
              카드를 과하게 늘리지 않는다. */}
          {recipes.map((recipe) => (
            <RecipeCard
              key={recipe.id}
              recipe={recipe}
              cost={costById.get(recipe.id) ?? null}
              from="/"
              showThumbnail
            />
          ))}
        </div>
      )}
    </div>
  );
}
