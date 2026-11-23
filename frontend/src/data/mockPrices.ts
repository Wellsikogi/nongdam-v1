import type { PriceItem, PricePoint } from '../types';
import { PRODUCE_CATALOG } from '../lib/produceCatalog';
import { findAccuracy } from './mockForecastAccuracy';
import { confidenceOf } from '../lib/accuracyTier';
import { dateFromToday, addDays, describeForecast, diffPct } from '../lib/priceSeries';

/**
 * 서비스 품목 36종의 mock 가격 데이터 (원/kg · 상등급)
 * TODO: 백엔드 연동 시 제거하고 실제 API 응답을 사용한다.
 *
 * 규칙
 *  - 목록은 품목 사전(PRODUCE_CATALOG)을 그대로 순회해서 만든다. 사전에 없는 품목은
 *    애초에 들어올 수 없고, 사전에 있는데 시드가 빠지면 조용히 제외된다 —
 *    "서비스 품목 = 36종" 이 데이터 구조로 강제된다.
 *  - 날짜는 "오늘"을 기준으로 만든다. 고정 날짜를 박아두면 며칠만 지나도 그래프
 *    X축이 과거를 가리킨다.
 *  - changePct·signal·forecastPrice 는 손으로 적지 않고 시계열에서 계산한다.
 *    실제 API(api/prices.ts)도 같은 방식으로 유도하므로, 목업만 다른 값을 갖고
 *    있으면 같은 화면에서 두 숫자가 어긋난다(레시피 재료비 합계 등).
 *  - 시계열은 시드(현재가 · 전일 대비 · 7일 전망 · 변동성)에서 만들어낸다. 36종 ×
 *    14개 값을 손으로 적으면 오타가 섞이고, 위의 "계산으로 유도한다" 규칙도 지키기 어렵다.
 *  - 예측 신뢰도(confidence)는 정확도 보드(mockForecastAccuracy)의 등급을 따른다.
 *    같은 품목을 한 화면에서는 "신뢰도 높음", 다른 화면에서는 "낮음"으로 말하지 않도록.
 */

interface MockSeed {
  /** 오늘 가격 (원/kg) */
  price: number;
  /** 전일 대비 변동률(%) */
  changePct: number;
  /** 향후 7일 누적 전망(%) — 음수면 싸질 것으로 본다 */
  forecastPct: number;
  /** 하루치 흔들림 폭 (0.01 = ±1%) — 잎채소처럼 변동이 큰 품목은 크게 준다 */
  wiggle: number;
  views: number;
  reason: string;
}

/** itemId → 시드. 품목 사전과 같은 순서로 적어둔다. */
const SEEDS: Record<string, MockSeed> = {
  // ---- 곡물 · 두류 (저장 유통 → 변동 작음) ----
  beans: {
    price: 6500, changePct: 0.3, forecastPct: 0.8, wiggle: 0.006, views: 640,
    reason: '국산 저장 물량이 넉넉해 큰 변동 없이 유지되고 있습니다.',
  },
  redbean: {
    price: 9400, changePct: 0.6, forecastPct: 1.5, wiggle: 0.007, views: 380,
    reason: '작황 부진으로 국산 물량이 줄어 완만한 상승세입니다.',
  },
  peanut: {
    price: 12100, changePct: -0.2, forecastPct: -0.6, wiggle: 0.007, views: 350,
    reason: '수확기 국산 출하가 시작돼 가격이 안정적입니다.',
  },
  mungbean: {
    price: 11300, changePct: 0.5, forecastPct: 1.1, wiggle: 0.008, views: 290,
    reason: '재배 면적이 줄어 물량이 빠듯한 상황입니다.',
  },

  // ---- 과일 ----
  apple: {
    price: 6800, changePct: 0.6, forecastPct: 0.7, wiggle: 0.005, views: 2150,
    reason: '최근 출하량이 안정적으로 유지되고 있습니다.',
  },
  pear: {
    price: 5900, changePct: -1.4, forecastPct: -3.2, wiggle: 0.012, views: 1480,
    reason: '신고 출하가 본격화되며 물량이 늘고 있습니다.',
  },
  strawberry: {
    price: 15400, changePct: 3.2, forecastPct: 3.2, wiggle: 0.045, views: 3400,
    reason: '생산지 기상 변동으로 예측 신뢰도가 낮은 구간입니다.',
  },
  watermelon: {
    price: 3250, changePct: 2.4, forecastPct: 5.4, wiggle: 0.03, views: 1920,
    reason: '주산지 출하가 끝나가며 물량이 빠르게 줄고 있습니다.',
  },
  melon: {
    price: 6400, changePct: -2.1, forecastPct: -4.4, wiggle: 0.025, views: 870,
    reason: '시설 재배 물량이 늘어 하락세로 돌아섰습니다.',
  },

  // ---- 채소 · 버섯 ----
  cabbage: {
    price: 4200, changePct: 8.4, forecastPct: 9.5, wiggle: 0.02, views: 1240,
    reason: '주요 생산지역(전남·충남)의 출하량 감소가 예상됩니다.',
  },
  greencabbage: {
    price: 3200, changePct: 1.8, forecastPct: 3.6, wiggle: 0.018, views: 1120,
    reason: '고랭지 물량이 마무리 단계에 들어섰습니다.',
  },
  radish: {
    price: 1950, changePct: -3.6, forecastPct: -5.2, wiggle: 0.02, views: 980,
    reason: '가을무 출하가 시작돼 공급이 늘었습니다.',
  },
  carrot: {
    price: 3600, changePct: 0.8, forecastPct: 1.9, wiggle: 0.012, views: 760,
    reason: '국산 무세척 물량이 꾸준히 들어오고 있습니다.',
  },
  onion: {
    price: 1850, changePct: -12.1, forecastPct: -8.1, wiggle: 0.01, views: 1980,
    reason: '전남 지역 출하량이 크게 늘어 당분간 하락세가 이어집니다.',
  },
  garlic: {
    price: 12800, changePct: 0.4, forecastPct: 1.2, wiggle: 0.008, views: 1640,
    reason: '깐마늘 저장 물량이 안정적으로 공급되고 있습니다.',
  },
  greenonion: {
    price: 3400, changePct: 5.2, forecastPct: 7.8, wiggle: 0.028, views: 1380,
    reason: '잦은 비로 산지 작업이 지연되며 물량이 줄었습니다.',
  },
  chive: {
    price: 5200, changePct: 4.1, forecastPct: 5.6, wiggle: 0.032, views: 520,
    reason: '기온이 오르며 생육이 빨라졌지만 출하 물량은 아직 적습니다.',
  },
  potato: {
    price: 3900, changePct: -1.1, forecastPct: -2.8, wiggle: 0.012, views: 1460,
    reason: '수미 노지 물량이 늘어 완만한 하락세입니다.',
  },
  sweetpotato: {
    price: 4800, changePct: -2.4, forecastPct: -4.1, wiggle: 0.014, views: 1290,
    reason: '밤고구마 수확기에 들어 출하가 늘고 있습니다.',
  },
  ginger: {
    price: 8900, changePct: 1.2, forecastPct: 2.4, wiggle: 0.01, views: 480,
    reason: '국산 물량이 제한적이라 강보합이 이어집니다.',
  },
  cucumber: {
    price: 3300, changePct: 6.8, forecastPct: 8.9, wiggle: 0.035, views: 1180,
    reason: '일조량이 부족해 다다기 계통 수확량이 줄었습니다.',
  },
  pumpkin: {
    price: 3700, changePct: 7.4, forecastPct: 9.8, wiggle: 0.04, views: 1050,
    reason: '기상 악화로 애호박 수확이 지연되고 있습니다.',
  },
  zucchini: {
    price: 2900, changePct: 5.1, forecastPct: 6.7, wiggle: 0.038, views: 430,
    reason: '시설 물량이 줄어 당분간 오름세가 예상됩니다.',
  },
  tomato: {
    price: 4100, changePct: -1.8, forecastPct: -3.4, wiggle: 0.02, views: 1720,
    reason: '일반 토마토 출하가 늘며 가격이 내려가고 있습니다.',
  },
  cherrytomato: {
    price: 7600, changePct: 2.2, forecastPct: 3.1, wiggle: 0.022, views: 1560,
    reason: '대추방울토마토 수요가 늘어 강보합입니다.',
  },
  yellowpepper: {
    price: 5800, changePct: -2.6, forecastPct: -4.8, wiggle: 0.02, views: 940,
    reason: '수출 물량이 내수로 돌아 공급이 늘었습니다.',
  },
  redpepper: {
    price: 5100, changePct: 1.4, forecastPct: 2.6, wiggle: 0.02, views: 610,
    reason: '청피망 시설 물량이 예년 수준을 유지하고 있습니다.',
  },
  broccoli: {
    price: 4600, changePct: -1.2, forecastPct: -2.9, wiggle: 0.018, views: 830,
    reason: '국산 출하가 늘어 완만하게 내리고 있습니다.',
  },
  spinach: {
    price: 6200, changePct: 9.6, forecastPct: 11.4, wiggle: 0.05, views: 890,
    reason: '고온으로 생육이 부진해 출하량이 크게 줄었습니다.',
  },
  lettuce: {
    price: 7400, changePct: 11.2, forecastPct: 13.5, wiggle: 0.055, views: 1340,
    reason: '폭염 뒤 산지 작업이 늦어져 물량이 부족합니다.',
  },
  perilla: {
    price: 12500, changePct: 3.8, forecastPct: 5.2, wiggle: 0.03, views: 720,
    reason: '시설 재배 물량이 줄며 오름세를 보이고 있습니다.',
  },
  waterdropwort: {
    price: 5600, changePct: -4.2, forecastPct: -6.1, wiggle: 0.035, views: 390,
    reason: '산지 출하가 늘어 가격이 빠르게 내렸습니다.',
  },
  kingoystermushroom: {
    price: 6900, changePct: -0.8, forecastPct: -1.9, wiggle: 0.012, views: 560,
    reason: '재배사 물량이 꾸준해 큰 변동이 없습니다.',
  },
  oystermushroom: {
    price: 6100, changePct: 1.1, forecastPct: 2.2, wiggle: 0.014, views: 640,
    reason: '느타리 출하가 소폭 줄어 강보합입니다.',
  },
  enokimushroom: {
    price: 3100, changePct: -0.6, forecastPct: -1.4, wiggle: 0.01, views: 700,
    reason: '연중 생산 품목으로 공급이 안정적입니다.',
  },
};

/** 시드 문자열 → 32bit 정수 (같은 품목이면 항상 같은 시계열이 나오게) */
function hashSeed(text: string): number {
  let hash = 2166136261;
  for (let i = 0; i < text.length; i += 1) {
    hash ^= text.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  return hash >>> 0;
}

/** mulberry32 — 시드 하나로 재현 가능한 난수열 */
function makeRandom(seed: number): () => number {
  let state = seed;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let t = state;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** 원 단위가 아니라 10원 단위로 떨어지게 (실제 시세 표기와 비슷하게) */
function roundPrice(value: number): number {
  return Math.max(10, Math.round(value / 10) * 10);
}

/** 마지막 값이 오늘 가격인 7일치 실제가 */
function buildHistory(seed: MockSeed, random: () => number): number[] {
  // 전일 가격은 changePct 에서 역산한다 — 그래야 시계열에서 계산한 변동률이
  // 시드에 적어둔 값과 정확히 일치한다.
  const previous = seed.price / (1 + seed.changePct / 100);
  const past: number[] = [previous];
  let price = previous;
  for (let i = 0; i < 5; i += 1) {
    price *= 1 - (random() - 0.45) * seed.wiggle * 2;
    past.unshift(price);
  }
  return [...past.map(roundPrice), seed.price];
}

/** 오늘 다음날부터 7일치 예상가 (마지막 값이 forecastPct 를 정확히 반영) */
function buildForecast(seed: MockSeed, random: () => number): PricePoint[] {
  const today = dateFromToday(0);
  const target = seed.price * (1 + seed.forecastPct / 100);
  const points: PricePoint[] = [];
  for (let day = 1; day <= 7; day += 1) {
    const straight = seed.price + (target - seed.price) * (day / 7);
    // 마지막 날은 흔들림 없이 목표값에 맞춘다 (forecastPrice 가 예측 가능해야 한다).
    const noise = day === 7 ? 0 : (random() - 0.5) * seed.wiggle * seed.price;
    points.push({ date: addDays(today, day), price: roundPrice(straight + noise), forecast: true });
  }
  return points;
}


function toPriceItem(itemId: string, name: string, seed: MockSeed): PriceItem {
  const random = makeRandom(hashSeed(itemId));
  const history = buildHistory(seed, random);
  const forecastPoints = buildForecast(seed, random);
  const price = history.at(-1) ?? seed.price;
  const previous = history.at(-2) ?? price;
  const changePct = diffPct(previous, price);
  const forecastPrice = forecastPoints.at(-1)?.price ?? price;
  const mockAccuracy = findAccuracy(itemId)?.accuracy;

  return {
    itemId,
    name,
    unit: '1kg · 상품',
    price,
    changePct,
    signal: changePct >= 0 ? 'up' : 'down',
    category: PRODUCE_CATALOG.find((entry) => entry.itemId === itemId)?.category ?? 'vegetable',
    views: seed.views,
    forecast: describeForecast(7, price, forecastPrice),
    reason: seed.reason,
    confidence: confidenceOf(mockAccuracy),
    accuracy:
      mockAccuracy === undefined
        ? null
        : { percent: mockAccuracy, wapePercent: Number((100 - mockAccuracy).toFixed(1)), trainingDataEndDate: null, modelVersion: 'mock' },
    history,
    historyDates: Array.from({ length: history.length }, (_, i) =>
      dateFromToday(i - (history.length - 1)),
    ),
    forecastPrice,
    forecastPoints,
  };
}

export const MOCK_PRICES: PriceItem[] = PRODUCE_CATALOG.flatMap((entry) => {
  const seed = SEEDS[entry.itemId];
  return seed ? [toPriceItem(entry.itemId, entry.name, seed)] : [];
});
