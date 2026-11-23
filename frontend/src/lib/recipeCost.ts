import type { PriceItem, PricePoint, Recipe, RecipeIngredient } from '../types';
import { diffPct, toSeries } from './priceSeries';

/**
 * 레시피 재료비 계산.
 *
 * "추천 레시피"는 우리가 가격을 추적하는 품목들을 레시피 정량대로 합했을 때
 * 재료비가 가장 많이 내린 레시피다. 그래서 개별 품목 등락률이 아니라 정량을
 * 곱한 합계(= 실제로 지불하는 금액)를 기준으로 삼는다.
 *
 * 가격 데이터가 아직 없는 재료는 계산에서 빠지고(pricedCount/totalCount 로 몇 개
 * 기준인지 화면에 밝힌다), 가격을 아는 재료가 하나도 없는 레시피는 순위에서
 * 제외한다 — 0원을 "가장 싼 레시피"로 올려버리면 안 된다.
 */
export interface PricedIngredient {
  ingredient: RecipeIngredient;
  item: PriceItem;
  /** 계산에 실제로 쓴 kg 수량 — ingredient.quantityKg 에서 null 을 걸러낸 값 */
  quantityKg: number;
  /**
   * 정량까지 반영한 이 재료의 현재 비용(원). 표시할 때만 반올림한다 —
   * 재료별로 먼저 반올림해서 더하면 합계 변동률이 재료 변동률과 어긋난다.
   */
  cost: number;
  /** 전일 대비 변동률(%) */
  changePct: number;
}

export interface RecipeCost {
  recipe: Recipe;
  priced: PricedIngredient[];
  /** 시세를 아는 재료 수 / 시세 예측 품목인 재료 수 */
  pricedCount: number;
  totalCount: number;
  /**
   * 고정가로 잡힌 조미료 등의 합(원). 공산품은 시세가 움직이지 않으므로 지금·어제·예측
   * 어디에나 같은 값이 더해진다 — 그래프가 그만큼 위로 올라가고 변동률은 그만큼 완만해진다.
   */
  fixedTotal: number;
  /** 고정가가 잡힌 재료 수 */
  fixedCount: number;
  /** 원문에 분량이 없어 기본 분량으로 추정해 계산에 넣은 36종 재료 수 */
  estimatedCount: number;
  /** 지금 재료비 합계(원) */
  totalNow: number;
  /** 전일 재료비 합계(원) */
  totalPrev: number;
  /** 재료비 전일 대비 변동률(%) — 음수면 어제보다 싸졌다는 뜻 */
  changePct: number;
  /** 재료비 합산 시계열 (실제 + 예측). 품목 추이 그래프가 그대로 받아 그린다. */
  series: PricePoint[];
  /** 예측 구간에서 재료비가 가장 싼 시점 */
  cheapest: { date: string; price: number; changePct: number } | null;
}

/**
 * 재료별 시계열을 정량으로 곱해 합산한다.
 * 날짜를 키로 맞추고, 모든 재료에 값이 있는 날짜만 남긴다 — 한 재료라도 빠진
 * 날짜를 그대로 더하면 그 날만 재료비가 푹 꺼진 것처럼 보인다.
 */
function sumSeries(priced: PricedIngredient[], fixedTotal: number): PricePoint[] {
  if (priced.length === 0) return [];

  const perItem = priced.map(({ item, quantityKg }) => {
    const byDate = new Map<string, PricePoint>();
    for (const point of toSeries(item)) {
      byDate.set(point.date, point);
    }
    return { byDate, quantityKg };
  });

  const [first, ...rest] = perItem;
  if (!first) return [];

  const dates = [...first.byDate.keys()]
    .filter((date) => rest.every((entry) => entry.byDate.has(date)))
    .sort();

  return dates.map((date) => {
    // 고정가 재료는 날짜와 무관하게 같은 값이 얹힌다
    let price = fixedTotal;
    let forecast = false;
    for (const entry of perItem) {
      const point = entry.byDate.get(date);
      if (!point) continue;
      price += point.price * entry.quantityKg;
      // 재료 하나라도 예측값이면 합계도 예측값으로 본다.
      forecast = forecast || point.forecast;
    }
    return { date, price: Math.round(price), forecast };
  });
}

function findCheapest(series: PricePoint[], totalNow: number) {
  const forecastPoints = series.filter((point) => point.forecast);
  const cheapest = forecastPoints.reduce<PricePoint | null>(
    (best, point) => (best === null || point.price < best.price ? point : best),
    null,
  );
  if (!cheapest) return null;
  return {
    date: cheapest.date,
    price: cheapest.price,
    changePct: diffPct(totalNow, cheapest.price),
  };
}

export function computeRecipeCost(recipe: Recipe, prices: PriceItem[]): RecipeCost | null {
  const priceByItemId = new Map(prices.map((price) => [price.itemId, price]));

  const priced: PricedIngredient[] = [];
  for (const ingredient of recipe.ingredients) {
    // 조미료 등 가격 추적 품목이 아닌 재료(itemId 없음)는 재료비 대상이 아니다.
    const item = ingredient.itemId ? priceByItemId.get(ingredient.itemId) : undefined;
    const quantityKg = ingredient.quantityKg;
    // 분량이 적혀 있지 않은 재료(고명 등)는 가격을 모르는 재료와 똑같이 계산에서 뺀다.
    // 0 으로 넣어 버리면 "재료 n/m개 기준" 표시가 그 재료를 계산에 넣은 것처럼 세고,
    // null 을 그대로 곱하면 합계가 NaN 이 된다.
    if (!item || quantityKg == null) continue;
    priced.push({
      ingredient,
      item,
      quantityKg,
      cost: item.price * quantityKg,
      changePct: item.changePct,
    });
  }
  // 고정가 재료(조미료 등) — 관리자가 단가를 넣은 것만 값이 있다
  const fixed = recipe.ingredients.filter(
    (ingredient) => !ingredient.itemId && ingredient.fixedCost != null,
  );
  const fixedTotal = fixed.reduce((sum, ingredient) => sum + (ingredient.fixedCost ?? 0), 0);
  // 시세 재료도 고정가 재료도 하나 없으면 재료비를 말할 수 없다
  if (priced.length === 0 && fixed.length === 0) return null;

  const totalNow = priced.reduce((sum, entry) => sum + entry.cost, fixedTotal);
  const totalPrev = priced.reduce((sum, entry) => {
    const prevPrice = entry.item.history.at(-2) ?? entry.item.price;
    return sum + prevPrice * entry.quantityKg;
  }, fixedTotal);
  const series = sumSeries(priced, fixedTotal);
  return {
    recipe,
    priced,
    pricedCount: priced.length,
    // "재료 n개 중 k개 가격 기준"의 n — 시세 예측 품목인 재료만 센다. 조미료는 고정가라
    // 따로(fixedCount) 밝힌다.
    totalCount: recipe.ingredients.filter((ingredient) => ingredient.itemId).length,
    fixedTotal,
    fixedCount: fixed.length,
    estimatedCount: priced.filter((entry) => entry.ingredient.estimated).length,
    totalNow,
    totalPrev,
    changePct: diffPct(totalPrev, totalNow),
    series,
    cheapest: findCheapest(series, totalNow),
  };
}

/** 재료비가 많이 내린 순 — 첫 번째가 "추천 레시피"다 */
export function rankByIngredientDrop(recipes: Recipe[], prices: PriceItem[]): RecipeCost[] {
  return recipes
    .map((recipe) => computeRecipeCost(recipe, prices))
    .filter((cost): cost is RecipeCost => cost !== null)
    .sort((a, b) => a.changePct - b.changePct);
}
