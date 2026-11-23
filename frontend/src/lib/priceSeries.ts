import type { PriceItem, PricePoint } from '../types';

/* ============================================================
   가격 시계열 유틸 — 실제가(history) + 예측가(forecastPoints) 를 한 줄로
   다루기 위한 공통 함수들. 그래프(LineChart)·미래의 장보기·검색 결과가
   모두 여기를 거쳐서 같은 날짜/포맷 규칙을 쓰게 한다.
   ============================================================ */

/** Date → 'yyyy-MM-dd' (로컬 기준. toISOString 은 UTC 로 밀려 하루 어긋날 수 있다) */
/**
 * 원 단위 가격 표기.
 *
 * 파이프라인이 넣는 가격은 도시별 가중평균이라 2,936.06 처럼 소수점이 붙어 있다.
 * 원 아래는 살 수도 팔 수도 없는 값이므로 화면에서는 반올림해 정수로 보여준다.
 * 계산에는 원본 값을 그대로 쓰고, 표기할 때만 이 함수를 쓴다.
 */
export function formatWon(value: number): string {
  return Math.round(value).toLocaleString();
}

export type ForecastDirection = 'up' | 'down' | 'flat';

export interface ForecastOutlook {
  /** "7일 후 4,473원" — 방향 단어 앞까지 */
  lead: string;
  direction: ForecastDirection;
}

export const FORECAST_DIRECTION_LABEL: Record<Exclude<ForecastDirection, 'flat'>, string> = {
  up: '상승',
  down: '하락',
};

/**
 * 예측 한 줄의 재료 — 카드는 방향 단어에만 색을 칠해야 해서 문장을 조각으로 받는다.
 * 방향은 표기 단위(원)로 반올림한 뒤 비교한다. 4,473.2 → 4,472.8 처럼 화면에서
 * 같은 값으로 보이는 차이를 상승·하락이라 말하지 않기 위해서다.
 */
export function forecastOutlook(days: number, current: number, forecast: number): ForecastOutlook {
  const now = Math.round(current);
  const later = Math.round(forecast);
  return {
    lead: `${days}일 후 ${later.toLocaleString()}원`,
    direction: later > now ? 'up' : later < now ? 'down' : 'flat',
  };
}

/**
 * 예측 시계열을 단기·중기 평균으로 접는다.
 * 경계(3일)는 모델의 forecast_type 과 같다 — horizon ≤ 3 이 SHORT_TERM, 나머지가 MID_TERM
 * (catboost_price_forecaster/src/agri_forecast/features.py). 예측 근거 문장의 "단기 평균
 * 4,507원 / 중기 평균 4,487원" 이 바로 이 값이라, 카드와 상세의 숫자가 어긋나지 않는다.
 */
export const SHORT_TERM_DAYS = 3;

export function forecastHorizonAverages(points: PricePoint[]): { short: number | null; mid: number | null } {
  const mean = (values: PricePoint[]) =>
    values.length ? values.reduce((sum, point) => sum + point.price, 0) / values.length : null;
  return {
    short: mean(points.slice(0, SHORT_TERM_DAYS)),
    mid: mean(points.slice(SHORT_TERM_DAYS)),
  };
}

/** 검색 결과·상세처럼 한 색으로 쓰는 곳의 문장 — "7일 후 4,473원으로 하락 예상" */
export function describeForecast(days: number, current: number, forecast: number): string {
  const { lead, direction } = forecastOutlook(days, current, forecast);
  if (direction === 'flat') return `${lead} 예상`;
  return `${lead}으로 ${FORECAST_DIRECTION_LABEL[direction]} 예상`;
}

export function toISODate(date: Date): string {
  const y = date.getFullYear();
  const m = `${date.getMonth() + 1}`.padStart(2, '0');
  const d = `${date.getDate()}`.padStart(2, '0');
  return `${y}-${m}-${d}`;
}

/** 'yyyy-MM-dd' 에서 days 만큼 이동한 날짜 문자열 */
export function addDays(isoDate: string, days: number): string {
  const parsed = new Date(`${isoDate}T00:00:00`);
  parsed.setDate(parsed.getDate() + days);
  return toISODate(parsed);
}

/** 오늘부터 offset 일 떨어진 날짜 (offset 이 음수면 과거) */
export function dateFromToday(offset: number): string {
  const today = new Date();
  today.setDate(today.getDate() + offset);
  return toISODate(today);
}

/** '2026-09-10' → '9/10' (그래프 X축·툴팁 헤더용) */
export function formatShortDate(isoDate: string): string {
  const [, month, day] = isoDate.split('-');
  if (!month || !day) return isoDate;
  return `${Number(month)}/${Number(day)}`;
}

/** '2026-09-10' → '9월 10일' (문장 안에서 읽히는 자리용) */
export function formatKoreanDate(isoDate: string): string {
  const [, month, day] = isoDate.split('-');
  if (!month || !day) return isoDate;
  return `${Number(month)}월 ${Number(day)}일`;
}

/** 실제가 + 예측가를 시간순 한 배열로 (그래프가 그대로 받아 그린다) */
export function toSeries(item: PriceItem): PricePoint[] {
  const actual: PricePoint[] = item.history.map((price, i) => ({
    // 날짜가 모자라면(구버전 데이터) 오늘을 기준으로 역산해 채운다.
    date: item.historyDates[i] ?? dateFromToday(i - (item.history.length - 1)),
    price,
    forecast: false,
  }));
  return [...actual, ...item.forecastPoints];
}

/** 두 가격의 변동률(%) — 소수 첫째 자리까지 */
export function diffPct(from: number, to: number): number {
  if (from === 0) return 0;
  return Number((((to - from) / from) * 100).toFixed(1));
}

/** 예측 구간에서 가장 싼 시점 — "미래의 장보기" 카드가 쓰는 값 */
export interface CheapestForecast {
  date: string;
  price: number;
  /** 현재가 대비 변동률(%) — 음수면 지금보다 싸진다는 뜻 */
  changePct: number;
}

export function findCheapestForecast(item: PriceItem): CheapestForecast | null {
  const cheapest = item.forecastPoints.reduce<PricePoint | null>(
    (best, point) => (best === null || point.price < best.price ? point : best),
    null,
  );
  if (!cheapest) return null;
  return {
    date: cheapest.date,
    price: cheapest.price,
    changePct: diffPct(item.price, cheapest.price),
  };
}

/*
 * 예전에 있던 deriveForecastPoints 는 걷어냈다.
 *
 * 최근 가격의 기울기를 완만하게 연장해 "예측"이라 부르던 임시값인데, 그 함수의
 * TODO 가 말한 대로 AI 예측 API(`/v1/products/{id}/forecast`)가 붙은 지금은
 * 필요 없다. api/prices.ts 가 실제 예측을 그대로 쓴다. 되살리지 말 것 —
 * 되살리면 CatBoost 예측이 DB 까지 와도 화면에는 닿지 않는다.
 */
