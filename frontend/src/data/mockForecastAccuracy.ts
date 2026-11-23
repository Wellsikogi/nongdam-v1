import { PRODUCE_CATALOG } from '../lib/produceCatalog';
import { tierOf, type AccuracyTier } from '../lib/accuracyTier';

/**
 * 품목별 예측 정확도 목업 — 개발 모드 대체 데이터 전용.
 *
 * 실제 화면(가격 상세 배지·정확도 순위 보드)은 이제 백엔드 /forecast 의 confidence(품목별
 * `100 - 검증 WAPE`)를 쓴다. 이 파일은 백엔드가 죽었을 때 개발 모드에서만 쓰는 목업 가격
 * (mockPrices)의 정확도 값으로 남아 있다. 지금 값은 "저장성이 좋고 수입·기상 영향이 적은 품목이
 * 잘 맞고, 잎채소·시설 과채처럼 날씨에 민감한 품목이 어렵다"는 경향만 반영한
 * 목업이다. 화면에서도 목업임을 표시한다.
 *
 * 등급 기준 (docs/db/PRODUCT_SCOPE_DECISIONS.md 와 동일)
 *  - 95% 이상  : 신뢰도 높음   → 예측값 그대로 노출
 *  - 90~95%    : 보통          → 예측값 + 변동 가능 안내
 *  - 90% 미만  : 낮음          → 날씨·환율 보정을 적용해 노출
 */
export interface ForecastAccuracy {
  itemId: string;
  name: string;
  /** 예측 정확도(%) — 100 에 가까울수록 잘 맞은 품목 */
  accuracy: number;
  tier: AccuracyTier;
}

/** itemId → 정확도(%) */
const ACCURACY_BY_ITEM_ID: Record<string, number> = {
  // 저장·건조 유통이라 가격이 완만하게 움직이는 품목
  beans: 99.6,
  redbean: 98.3,
  peanut: 98.1,
  mungbean: 97.8,
  // 저장 출하 + 품종 통합으로 표본이 두꺼운 품목
  onion: 96.8,
  apple: 96.4,
  ginger: 96.2,
  pear: 96.1,
  potato: 95.8,
  garlic: 95.6,
  sweetpotato: 95.0,
  // 시설 재배가 많아 계절성은 뚜렷하지만 변동폭이 중간인 품목
  enokimushroom: 94.9,
  carrot: 94.7,
  oystermushroom: 94.4,
  kingoystermushroom: 94.1,
  cabbage: 93.8,
  tomato: 93.5,
  radish: 93.2,
  yellowpepper: 93.1,
  greencabbage: 92.9,
  broccoli: 92.7,
  cherrytomato: 92.4,
  redpepper: 92.1,
  melon: 91.8,
  greenonion: 91.5,
  watermelon: 91.2,
  cucumber: 90.8,
  perilla: 90.3,
  // 기상에 바로 반응하는 잎채소·단기 과채 — 날씨 보정 대상
  pumpkin: 89.9,
  waterdropwort: 89.6,
  chive: 89.4,
  zucchini: 88.7,
  spinach: 88.2,
  lettuce: 87.6,
  strawberry: 86.9,
};

/** 품목의 정확도 (아직 평가값이 없는 품목이면 undefined) */
export function findAccuracy(itemId: string): ForecastAccuracy | undefined {
  const accuracy = ACCURACY_BY_ITEM_ID[itemId];
  if (accuracy === undefined) return undefined;
  const name = PRODUCE_CATALOG.find((entry) => entry.itemId === itemId)?.name ?? itemId;
  return { itemId, name, accuracy, tier: tierOf(accuracy) };
}

/** 정확도가 높은 순으로 정렬된 전체 품목 목록 */
export const MOCK_FORECAST_ACCURACY: ForecastAccuracy[] = PRODUCE_CATALOG.map((entry) => {
  const accuracy = ACCURACY_BY_ITEM_ID[entry.itemId];
  return accuracy === undefined
    ? null
    : { itemId: entry.itemId, name: entry.name, accuracy, tier: tierOf(accuracy) };
})
  .filter((row): row is ForecastAccuracy => row !== null)
  .sort((a, b) => b.accuracy - a.accuracy);
