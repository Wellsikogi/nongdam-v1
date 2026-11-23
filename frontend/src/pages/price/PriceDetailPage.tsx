import { useEffect, useMemo, useState } from 'react';
import { useParams, Link } from 'react-router-dom';
import { Bell, Heart } from '@phosphor-icons/react';
import type { PriceItem, Recipe } from '../../types';
import { fetchPriceDetail, fetchPrices } from '../../api/prices';
import { fetchRecipesByItem } from '../../api/recipes';
import { rankByIngredientDrop } from '../../lib/recipeCost';
import { SIGNAL_META, formatChange } from '../../lib/signal';
import { diffPct, findCheapestForecast, formatKoreanDate, formatWon, toSeries } from '../../lib/priceSeries';
import {
  LOW_ACCURACY_NOTE,
  PENDING_ACCURACY_NOTE,
  TIER_META,
  TIER_RANGE_TEXT,
  tierOf,
} from '../../lib/accuracyTier';
import {
  FORECAST_WINDOW_NOTE,
  PRICE_BASIS_NOTE,
  formatPieceEstimate,
  formatPricePerKg,
  pieceEstimate,
} from '../../lib/priceUnit';
import { useFavoriteAction } from '../../lib/useFavoriteAction';
import { useToast } from '../../context/ToastContext';
import { useAuth } from '../../context/AuthContext';
import PriceBadge from '../../components/common/PriceBadge';
import ProduceIcon from '../../components/common/ProduceIcon';
import LineChart from '../../components/common/LineChart';
import Button from '../../components/ui/Button';
import { Chip } from '../../components/ui/Chip';
import Hero from '../../components/ui/Hero';
import Section, { Placeholder } from '../../components/ui/Section';
import RecipeCard from '../../components/recipe/RecipeCard';
import ForecastReasonPanel from '../../components/price/ForecastReasonPanel';

/**
 * 가격정보 상세 — 기획서 ② 가격정보
 * TODO(예정):
 *  - 가격 알림 실제 등록 연동
 */
/** 히어로(왼쪽) 카드의 자연 높이(약 277px) — 위 카드 줄(히어로·차트)을 이 높이로 맞춘다.
 * 히어로는 내용에 따른 자연 높이이므로 그대로 두고, 차트 카드만 이 값에 맞춰 늘린다. */
const UNIFIED_BOX_H = 277;
/** 연계 레시피가 없을 때 자리표시 높이 — 위 카드 줄의 2/3. 변동 원인 섹션은 내용만큼 늘어난다. */
const LOWER_BOX_H = Math.round((UNIFIED_BOX_H * 2) / 3);
export default function PriceDetailPage() {
  const { itemId } = useParams<{ itemId: string }>();
  const [item, setItem] = useState<PriceItem | null>(null);
  const [error, setError] = useState('');
  const { active, handleToggle, loading: favoritesLoading } = useFavoriteAction(
    item?.itemId ?? '',
    item?.name ?? '',
  );
  const [alertOn, setAlertOn] = useState(false);
  const { showToast } = useToast();
  const { user } = useAuth();

  const handleAlertToggle = () => {
    if (!item) return;
    if (!user) {
      showToast({
        icon: <Bell size={26} weight="bold" className="text-yellow-500" />,
        message: '가격 알림은 로그인 후 신청할 수 있습니다.',
        actionLabel: '로그인하기',
        actionTo: '/login',
      });
      return;
    }
    const next = !alertOn;
    setAlertOn(next);
    showToast({
      icon: <img src="/icons/bell.svg" alt="" className="size-[26px] shrink-0 object-contain" />,
      message: `${item.name} 가격 알림을 ${next ? '받습니다' : '받지 않습니다'}.`,
      actionLabel: '알림 설정 보기',
      actionTo: '/mypage',
    });
  };

  useEffect(() => {
    if (!itemId) return;
    fetchPriceDetail(itemId)
      .then(setItem)
      .catch((err: unknown) =>
        setError(err instanceof Error ? err.message : '조회에 실패했습니다.'),
      );
  }, [itemId]);

  if (error) {
    return (
      <Placeholder title={error}>
        <Link to="/prices" className="font-semibold text-brand">
          가격정보 목록으로 돌아가기 →
        </Link>
      </Placeholder>
    );
  }
  if (!item) return null;

  return (
    <div className="lg:mx-auto lg:w-4/5">
      <Link to="/prices" className="text-[15.5px] text-brand">
        ← 가격정보 목록
      </Link>

      {/* 상단 카드 줄 — 왼쪽 히어로는 내용만큼만 차지해 크기가 고정되고, 남는 폭은
          전부 오른쪽 차트 카드(flex-1)가 가져가 넓어진다. items-start 로 둬서 히어로는
          자기 내용만큼의 자연 높이를 유지하고, 차트 카드만 UNIFIED_BOX_H 로 낮춘다
          (히어로 자연 높이보다 낮아 items-stretch 를 쓰면 히어로 쪽이 다시 늘어나 버린다). */}
      <div className="mt-3.5 mb-10 flex flex-col gap-5 lg:flex-row lg:items-start">
        <Hero eyebrow="가격 전망" tone="light" bare compact>
          <div className="flex flex-wrap items-center gap-2.5">
            <ProduceIcon itemId={item.itemId} size={30} />
            <h1 className="text-[22px] font-extrabold">{item.name}</h1>
            <PriceBadge signal={item.signal} />
          </div>
          {/* 가격 기준(1kg · 등급)을 먼저 밝힌다. 예전엔 KAMIS 조사 단위(1포기 · 10개)를 여기
              적어 kg 값이 포기 값으로 읽혔다(lib/priceUnit). */}
          <p className="mt-1 text-[12px] text-ink-3" title={PRICE_BASIS_NOTE}>
            {item.unit} · KAMIS 소매가 환산
          </p>
          <div className="tnum font-display mt-2.5 mb-1 text-[28px] font-medium tracking-[-0.02em]">
            {formatWon(item.price)}
            <span className="ml-0.5 text-[15px] font-semibold text-ink-3">원/kg</span>
          </div>
          <PieceEstimateLine item={item} />
          <p className="mb-3.5 text-[13px] text-ink-2">
            전일 대비 {formatChange(item.changePct)} · {item.forecast}
          </p>
          {/* mt-1.5 로 버튼 줄을 살짝 아래로 내려서 카드 하단 여백을 줄인다. */}
          <div className="mt-1.5 flex flex-wrap items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              aria-pressed={active}
              onClick={handleToggle}
              disabled={favoritesLoading}
            >
              <Heart
                size={14}
                weight={active ? 'fill' : 'regular'}
                className={active ? 'text-up-ink' : undefined}
              />
              {active ? '관심 농산물 해제' : '관심 농산물 등록'}
            </Button>
            <Button variant="outline" size="sm" aria-pressed={alertOn} onClick={handleAlertToggle}>
              <Bell size={14} weight={alertOn ? 'fill' : 'bold'} className="text-yellow-500" />
              {alertOn ? '가격 알림 해제' : '가격 알림 받기'}
            </Button>
          </div>
        </Hero>

        {/* 가격 추이 · 예측 — 히어로 옆에 나란히 두는 차트 패널. 왼쪽은 고정, 이 카드만
            flex-1 로 넓어진 폭을 그대로 받고, 높이는 UNIFIED_BOX_H 로 낮춘다. */}
        <div
          className="flex w-full flex-1 flex-col rounded-[18px] border-2 border-brand bg-beige-50 px-5 py-5 shadow-card sm:px-6"
          style={{ minHeight: UNIFIED_BOX_H }}
        >
          <h2 className="font-display text-[14.5px] font-bold text-ink">가격 추이 · 예측</h2>
          <p className="mt-1 text-[12px] text-ink-3">
            실선은 실제가, 점선은 예상가예요(원/kg). 가로 점선은 앞으로 7일 중 가장 싼 예상 가격이고,
            그래프에 마우스를 올리면 날짜별 가격을 볼 수 있어요. {FORECAST_WINDOW_NOTE}
          </p>
          <div className={`mt-3.5 flex flex-1 items-center justify-center ${SIGNAL_META[item.signal].text}`}>
            <LineChart points={toSeries(item)} width={450} height={96} unit="원/kg" className="w-full" />
          </div>
          <ForecastSummary item={item} />
        </div>
      </div>

      {/* 아래 섹션들도 위 카드 줄과 같은 폭을 그대로 쓴다. */}
      <Section
        title="가격 변동 원인"
        desc="모델이 앞으로 7일을 두 구간으로 나눠 어떻게 봤는지, 무엇을 근거로 봤는지예요."
        tone="accent"
        aside={<ConfidenceChip item={item} />}
      >
        <ForecastReasonPanel item={item} />
        <AccuracyBasis item={item} />
      </Section>

      <Section
        title="이 농산물을 활용한 레시피"
        aside={
          <Link to="/recipes" className="text-[15.5px] whitespace-nowrap text-brand">
            레시피 마당 보기 →
          </Link>
        }
      >
        <RelatedRecipes item={item} />
      </Section>
    </div>
  );
}

/**
 * 그래프 아래 예측 요약 세 칸 — 지금 · 7일 후 · 가장 쌀 때.
 * 품목을 눌러 들어왔을 때 "그래서 오르나 내리나, 언제 사야 하나"가 숫자 세 개로 바로 읽히게 한다
 * (QA: 품목 아이콘 클릭 후 예측 정보가 명확히 읽히도록). 예전에는 "지금 / 예상" 두 값만 있었다.
 */
function ForecastSummary({ item }: { item: PriceItem }) {
  const hasForecast = item.forecastPoints.length > 0;
  const cheapest = findCheapestForecast(item);
  const lastDate = item.forecastPoints.at(-1)?.date;
  const weekChange = diffPct(item.price, item.forecastPrice);
  const weekTone = weekChange > 0 ? 'text-up-ink' : weekChange < 0 ? 'text-down-ink' : 'text-ink-2';

  return (
    <dl className="mt-3 grid grid-cols-3 gap-2 border-t border-line pt-2.5">
      <div>
        <dt className="text-[11px] text-ink-3">지금</dt>
        <dd className="tnum text-[13px] font-semibold text-ink">{formatPricePerKg(item.price)}</dd>
      </div>
      <div>
        <dt className="text-[11px] text-ink-3">
          {hasForecast && lastDate ? `${formatKoreanDate(lastDate)} 예상` : '7일 후 예상'}
        </dt>
        <dd className="tnum text-[13px] font-semibold text-ink">
          {hasForecast ? (
            <>
              {formatPricePerKg(item.forecastPrice)}
              <span className={`ml-1 text-[11.5px] ${weekTone}`}>({formatChange(weekChange)})</span>
            </>
          ) : (
            <span className="text-ink-3">준비 중</span>
          )}
        </dd>
      </div>
      <div>
        <dt className="text-[11px] text-ink-3">가장 쌀 때</dt>
        <dd className="tnum text-[13px] font-semibold text-ink">
          {cheapest ? (
            <>
              {formatKoreanDate(cheapest.date)}{' '}
              {formatPricePerKg(cheapest.price)}
              {cheapest.changePct < 0 && (
                <span className="ml-1 text-[11.5px] text-down-ink">({formatChange(cheapest.changePct)})</span>
              )}
            </>
          ) : (
            <span className="text-ink-3">준비 중</span>
          )}
        </dd>
      </div>
    </dl>
  );
}

/**
 * 포기·개 단위로 사는 품목의 1단위 값 + 환산 근거.
 * 상세에서는 목록과 달리 자리가 있으니 "왜 이 무게인지"까지 한 줄로 적는다(QA: 환산 기준 정의).
 */
function PieceEstimateLine({ item }: { item: PriceItem }) {
  const estimate = pieceEstimate(item.itemId, item.price);
  if (!estimate) return null;
  return (
    <p className="tnum text-[13px] text-ink-2">
      {formatPieceEstimate(estimate)}
      <span className="ml-1.5 text-[11.5px] text-ink-decor">{estimate.basis}</span>
    </p>
  );
}

/**
 * 예측 정확도 배지 — 가격정보 페이지 하단의 정확도 순위 보드와 같은 등급·같은 색을 쓴다
 * (초록=높음 / 올리브=보통 / 앰버=낮음). 색만으로 전달하지 않도록 등급 이름과 수치를 함께 적는다.
 *
 * 값은 AI 가 품목별로 낸 `100 - 검증 WAPE`(catboost_price_forecaster/output.md)다. 통계적
 * 신뢰확률이 아니므로 "신뢰도" 가 아니라 "예측 정확도" 라고 부른다. 재학습 전 모델처럼 값이
 * 없으면 임의로 채우지 않고 "산정 중" 으로 둔다.
 */
function ConfidenceChip({ item }: { item: PriceItem }) {
  if (!item.accuracy) {
    return <Chip tone="muted">예측 정확도 산정 중</Chip>;
  }

  const meta = TIER_META[tierOf(item.accuracy.percent)];
  return (
    <Chip tone={meta.chipTone}>
      예측 정확도 {meta.short}
      <span className="tnum font-normal opacity-80">{item.accuracy.percent.toFixed(1)}%</span>
    </Chip>
  );
}

/**
 * 정확도 배지 아래 붙는 근거 안내 (QA: "정확도의 근거를 알려주자 — 낮으면 왜 낮은지").
 *
 * 세 가지를 순서대로 밝힌다.
 *  1. 이 숫자가 어떻게 나온 값이고 무슨 뜻인지 — "100 − 평균 오차율", 그리고 그 오차율을
 *     사용자 말로 풀어쓴 문장. 신뢰확률로 읽히면 안 되는 수치다.
 *  2. 등급 경계 — "보통"이 몇 %부터인지 모르면 등급 이름만으로는 판단할 수 없다.
 *  3. 낮음 등급이면 어떻게 받아들여야 하는지 한 줄.
 */
function AccuracyBasis({ item }: { item: PriceItem }) {
  const accuracy = item.accuracy;
  if (!accuracy) {
    return <p className="mt-2 text-[12px] text-ink-decor">{PENDING_ACCURACY_NOTE}</p>;
  }

  const wape = accuracy.wapePercent;
  const meaning =
    wape != null
      ? `예측 정확도 ${accuracy.percent.toFixed(1)}% = 100 − 평균 오차율 ${wape.toFixed(1)}%. 학습 때 검증에서 예상가가 실제가와 평균 ${wape.toFixed(1)}% 차이 났다는 뜻이에요.`
      : `예측 정확도 ${accuracy.percent.toFixed(1)}% — 학습 때 검증한 평균 오차율을 100에서 뺀 값이에요.`;
  const basis = [
    TIER_RANGE_TEXT,
    accuracy.trainingDataEndDate
      ? `학습 데이터 ${accuracy.trainingDataEndDate.replaceAll('-', '.')}까지`
      : null,
  ]
    .filter(Boolean)
    .join(' · ');

  return (
    <div className="mt-2 space-y-1">
      <p className="text-[12px] text-ink-decor">{meaning}</p>
      <p className="text-[12px] text-ink-decor">{basis}</p>
      {tierOf(accuracy.percent) === 'low' && (
        <p className="text-[12px] text-accent-ink">{LOW_ACCURACY_NOTE}</p>
      )}
    </div>
  );
}

/** 연계 레시피 카드 수 — 한 줄(4열)만 보여주고, 더 보려면 레시피 마당으로 간다 */
const RELATED_RECIPE_LIMIT = 4;
const RELATED_GRID = 'grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4';

/**
 * 이 품목이 들어간 레시피 — 기획서 IA 2.3.5 연계 레시피.
 * 서버가 좋아요 → 원 글 최신 순으로 걸러 준 것을 앞의 네 개만 놓는다.
 * 재료비는 이 품목 하나가 아니라 레시피의 모든 재료 가격이 필요해서 가격 전체를 함께 받는다
 * (레시피 마당과 같은 계산 — lib/recipeCost).
 */
function RelatedRecipes({ item }: { item: PriceItem }) {
  const [recipes, setRecipes] = useState<Recipe[]>([]);
  const [prices, setPrices] = useState<PriceItem[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    Promise.all([fetchRecipesByItem(item.itemId, RELATED_RECIPE_LIMIT), fetchPrices()])
      .then(([recipeList, priceList]) => {
        setRecipes(recipeList);
        setPrices(priceList);
      })
      .finally(() => setLoading(false));
  }, [item.itemId]);

  const costById = useMemo(
    () => new Map(rankByIngredientDrop(recipes, prices).map((cost) => [cost.recipe.id, cost])),
    [recipes, prices],
  );

  if (loading) {
    return (
      <div className={RELATED_GRID}>
        {Array.from({ length: RELATED_RECIPE_LIMIT }).map((_, i) => (
          <div key={i} className="h-[330px] animate-pulse rounded-xl bg-surface-2" />
        ))}
      </div>
    );
  }
  if (recipes.length === 0) {
    return (
      <Placeholder
        title={`${item.name}가 들어간 레시피가 아직 없어요`}
        className="flex flex-col items-center justify-center"
        style={{ minHeight: LOWER_BOX_H }}
      >
        레시피가 등록되면 여기에 보입니다.
      </Placeholder>
    );
  }
  return (
    <div className={RELATED_GRID}>
      {recipes.map((recipe) => (
        <RecipeCard
          key={recipe.id}
          recipe={recipe}
          cost={costById.get(recipe.id) ?? null}
          from={`/prices/${item.itemId}`}
          showThumbnail
        />
      ))}
    </div>
  );
}
