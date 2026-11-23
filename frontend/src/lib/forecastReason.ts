import type { PriceItem } from '../types';
import { SHORT_TERM_DAYS, forecastHorizonAverages } from './priceSeries';

/**
 * 서버가 내려주는 `가격 변동 원인` 문장을 화면이 그릴 수 있는 구조로 되돌린다.
 *
 * 문장은 catboost_price_forecaster/src/agri_forecast/explanations.py 의 `_period_summary` 가
 * 단기(D+1~3) · 중기(D+4~7) 두 문장을 이어 붙인 것이고 틀이 고정돼 있다.
 *
 *   단기적으로 최근 소매·도매 가격 흐름(상승), 출하량과 주산지 비중(하락) 등의 요인이 반영되어
 *   평균 2,883원/kg(기준가격 대비 +1.88%)의 상승 흐름으로 예측됩니다. 중기적으로 …
 *
 *   단기적으로 기준가격 대비 예상 변동 폭이 1% 이내로 작아 뚜렷한 상승·하락 신호가 없습니다.
 *   평균 4,646원/kg(기준가격 대비 +0.11%)의 보합 흐름으로 예측됩니다. 중기적으로 …
 *
 * QA 는 이 문장을 "텍스트 나열 대신 시각화하고 톤을 덜 딱딱하게" 해 달라고 했다. 문장 자체는
 * 파이프라인이 만들고 DB 에 저장되므로 프론트가 고칠 수 없다(고치려면 재학습 · 재적재가 필요하다).
 * 대신 틀이 고정된 점을 이용해 여기서 조각(기간 · 평균가 · 변동률 · 방향 · 요인)으로 되돌리고,
 * 화면이 그 조각으로 카드와 칩을 그린다. 틀이 바뀌어 못 읽으면 null 을 돌려주고 화면은 원문을 그대로 보여준다.
 */
export type ReasonDirection = 'up' | 'down' | 'flat';

export interface ReasonFactor {
  /** 서버 원문 라벨 ("최근 소매·도매 가격 흐름") */
  label: string;
  /** 사용자 말로 바꾼 라벨 ("최근 가격 흐름") */
  friendly: string;
  /** 이 요인이 가격을 올리는 쪽인지 내리는 쪽인지 */
  direction: 'up' | 'down';
}

export interface ReasonPeriod {
  key: 'short' | 'mid';
  /** "앞으로 1~3일" */
  label: string;
  /** 예측 구간 날짜 — 없으면 빈 배열 */
  dates: string[];
  /** 구간 평균 예상가(원/kg) — 문장의 값 */
  averagePrice: number;
  /** 기준가(현재가) 대비 변동률(%) */
  changePct: number;
  direction: ReasonDirection;
  factors: ReasonFactor[];
  /** 문장 원문 */
  raw: string;
}

/** 모델 요인 이름 → 소비자 말. 원문 라벨은 explanations.py CATEGORY_LABELS 와 같다. */
const FRIENDLY_FACTOR: Record<string, string> = {
  '최근 소매·도매 가격 흐름': '최근 가격 흐름',
  '주요 산지 강수 예보': '산지 비 예보',
  '최근 주요 산지 강수 이력': '최근 산지에 내린 비',
  '주요 산지 기온': '산지 기온',
  '출하량과 주산지 비중': '출하량',
  '계절과 예측 시점': '계절 요인',
  '기준가격의 최신성': '최근 시세 반영 정도',
  '품목의 과거 날짜별 가격 변화 패턴': '이맘때 가격 패턴',
};

const PERIOD_LABEL: Record<'short' | 'mid', string> = {
  short: `앞으로 1~${SHORT_TERM_DAYS}일`,
  mid: `앞으로 ${SHORT_TERM_DAYS + 1}~7일`,
};

const SUMMARY_RE = /평균\s*([\d,]+)원\/kg\(기준가격 대비\s*([+-]?[\d.]+)%\)의\s*(상승|하락|보합)\s*흐름/;
const FACTOR_RE = /([^,()]+?)\((상승|하락)\)/g;

function parsePeriod(key: 'short' | 'mid', sentence: string, dates: string[]): ReasonPeriod | null {
  const summary = SUMMARY_RE.exec(sentence);
  if (!summary) return null;
  const averagePrice = Number(summary[1]?.replace(/,/g, ''));
  const changePct = Number(summary[2]);
  if (!Number.isFinite(averagePrice) || !Number.isFinite(changePct)) return null;
  const flow = summary[3];
  const direction: ReasonDirection = flow === '상승' ? 'up' : flow === '하락' ? 'down' : 'flat';

  const factors: ReasonFactor[] = [];
  // 요인은 "… 등의 요인이 반영되어" 앞에만 나온다. 뒤쪽 괄호(기준가격 대비 …)를 요인으로 잘못 읽지 않게
  // 자르고, 앞의 기간 말("단기적으로 ")도 떼어낸다 — 안 떼면 첫 요인 이름에 붙어 나온다.
  const factorPart = (sentence.split('등의 요인이')[0] ?? '').replace(/^\s*(단기적으로|중기적으로)\s*/, '');
  for (const match of factorPart.matchAll(FACTOR_RE)) {
    const label = match[1]?.trim() ?? '';
    if (!label) continue;
    factors.push({
      label,
      friendly: FRIENDLY_FACTOR[label] ?? label,
      direction: match[2] === '상승' ? 'up' : 'down',
    });
  }

  return {
    key,
    label: PERIOD_LABEL[key],
    dates,
    averagePrice,
    changePct,
    direction,
    factors,
    raw: sentence.trim(),
  };
}

export function parseForecastReason(item: PriceItem): ReasonPeriod[] | null {
  const text = item.reason?.trim();
  if (!text) return null;
  const midIndex = text.indexOf('중기적으로');
  const shortIndex = text.indexOf('단기적으로');
  if (shortIndex !== 0 || midIndex <= shortIndex) return null;

  const dates = item.forecastPoints.map((point) => point.date);
  const short = parsePeriod('short', text.slice(0, midIndex), dates.slice(0, SHORT_TERM_DAYS));
  const mid = parsePeriod('mid', text.slice(midIndex), dates.slice(SHORT_TERM_DAYS));
  if (!short || !mid) return null;
  return [short, mid];
}

/**
 * 변동률을 소비자 말로 — 방향과 폭을 함께. "살짝" 은 1~3%, 그냥 "오를" 은 3~7%, "많이" 는 7% 이상.
 * 경계는 보합 판정(1%)이 모델과 같고, 그 위로는 화면용 구간이라 모델 값은 아니다.
 */
export function describeChange(changePct: number, direction: ReasonDirection): string {
  const size = Math.abs(changePct);
  if (direction === 'flat' || size < 1) return '지금과 비슷할 것 같아요';
  const verb = direction === 'up' ? '오를' : '내릴';
  if (size < 3) return `살짝 ${verb} 것 같아요`;
  if (size < 7) return `${verb} 것 같아요`;
  return `많이 ${verb} 것 같아요`;
}

/** 요인 칩 옆 한마디 — 방향만 안다(기여도는 서버가 문장에 넣지 않는다) */
export function describeFactor(factor: ReasonFactor): string {
  return factor.direction === 'up' ? '가격을 올리는 쪽' : '가격을 내리는 쪽';
}

/** 문장을 못 읽었을 때 예측 시계열만으로 만드는 최소 정보 — 평균가만 있고 요인은 없다 */
export function fallbackPeriods(item: PriceItem): ReasonPeriod[] {
  const { short, mid } = forecastHorizonAverages(item.forecastPoints);
  const dates = item.forecastPoints.map((point) => point.date);
  const build = (key: 'short' | 'mid', average: number | null, slice: string[]): ReasonPeriod | null => {
    if (average == null || item.price === 0) return null;
    const changePct = Number((((average - item.price) / item.price) * 100).toFixed(2));
    return {
      key,
      label: PERIOD_LABEL[key],
      dates: slice,
      averagePrice: average,
      changePct,
      direction: Math.abs(changePct) < 1 ? 'flat' : changePct > 0 ? 'up' : 'down',
      factors: [],
      raw: '',
    };
  };
  return [
    build('short', short, dates.slice(0, SHORT_TERM_DAYS)),
    build('mid', mid, dates.slice(SHORT_TERM_DAYS)),
  ].filter((period): period is ReasonPeriod => period !== null);
}
