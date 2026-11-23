import type { ProduceCategory } from '../types';

/**
 * 서비스가 다루는 농산물 품목 사전 — 35종.
 *
 * 참깨는 수집 파이프라인에서 비활성(operational_item_scope.csv 의 is_active=false)이라
 * 가격·예측이 영원히 들어오지 않는다. 사전에 남겨두면 가격 페이지에 0원 카드로 뜨므로
 * 뺀다. 레시피 재료로는 그대로 쓰이므로 DB 의 상품 행은 건드리지 않는다.
 *
 * 이 목록이 곧 서비스의 품목 범위다. 근거와 품종 통합·제외 규칙은
 * docs/db/PRODUCT_SCOPE_DECISIONS.md 의 결정표에 있고, 이 파일은 그 표를
 * 코드로 옮겨둔 것이다 (표를 고치면 여기도 같이 고쳐야 한다).
 *
 * 쓰이는 곳
 *  - 검색 범위 (lib/produceSearch.ts) — 가격 데이터가 아직 없는 품목도 검색되되
 *    "가격 데이터 준비 중"으로 안내된다.
 *  - 대분류 필터 (inferProduceCategory)
 *  - 예측 정확도 보드 (data/mockForecastAccuracy.ts)
 *
 * varieties 는 결정표의 품종·별칭을 코드에 옮겨둔 기록이다. 검색에는 쓰지 않는다 —
 * 품종명("아오")을 쳤을 때 품목명(사과)이 뜨면 왜 나왔는지 알 수 없어서, 검색은
 * 품목명으로만 건다 (lib/produceSearch.ts).
 */
export interface ProduceCatalogEntry {
  /** 상품 코드 = 아이콘 파일명 = URL 파라미터. 서비스 전체에서 같은 값을 쓴다. */
  itemId: string;
  name: string;
  category: ProduceCategory;
  varieties: string[];
}

export const PRODUCE_CATALOG: ProduceCatalogEntry[] = [
  // ---- 곡물 · 두류 · 특용작물 (국산만, 수입산 제외) ----
  { itemId: 'beans', name: '콩', category: 'grain', varieties: ['흰콩', '백태', '메주콩'] },
  { itemId: 'redbean', name: '팥', category: 'grain', varieties: ['붉은팥', '적두'] },
  { itemId: 'peanut', name: '땅콩', category: 'grain', varieties: [] },
  { itemId: 'mungbean', name: '녹두', category: 'grain', varieties: [] },

  // ---- 과일 ----
  { itemId: 'apple', name: '사과', category: 'fruit', varieties: ['후지', '부사', '홍로', '쓰가루', '아오리'] },
  { itemId: 'pear', name: '배', category: 'fruit', varieties: ['신고', '원황'] },
  { itemId: 'strawberry', name: '딸기', category: 'fruit', varieties: ['설향'] },
  { itemId: 'watermelon', name: '수박', category: 'fruit', varieties: [] },
  { itemId: 'melon', name: '멜론', category: 'fruit', varieties: ['머스크멜론'] },

  // ---- 채소 · 버섯 ----
  { itemId: 'cabbage', name: '배추', category: 'vegetable', varieties: ['알배기배추', '알배추', '얼갈이배추', '얼갈이', '봄배추', '고랭지배추', '월동배추'] },
  { itemId: 'greencabbage', name: '양배추', category: 'vegetable', varieties: [] },
  { itemId: 'radish', name: '무', category: 'vegetable', varieties: ['봄무', '가을무', '고랭지무', '월동무'] },
  { itemId: 'carrot', name: '당근', category: 'vegetable', varieties: ['무세척당근'] },
  { itemId: 'onion', name: '양파', category: 'vegetable', varieties: ['햇양파'] },
  { itemId: 'garlic', name: '마늘', category: 'vegetable', varieties: ['깐마늘', '남도', '대서'] },
  { itemId: 'greenonion', name: '대파', category: 'vegetable', varieties: [] },
  { itemId: 'chive', name: '쪽파', category: 'vegetable', varieties: [] },
  { itemId: 'potato', name: '감자', category: 'vegetable', varieties: ['수미'] },
  { itemId: 'sweetpotato', name: '고구마', category: 'vegetable', varieties: ['밤고구마'] },
  { itemId: 'ginger', name: '생강', category: 'vegetable', varieties: [] },
  { itemId: 'cucumber', name: '오이', category: 'vegetable', varieties: ['다다기', '다다기계통'] },
  { itemId: 'pumpkin', name: '애호박', category: 'vegetable', varieties: [] },
  { itemId: 'zucchini', name: '쥬키니', category: 'vegetable', varieties: ['주키니'] },
  { itemId: 'tomato', name: '토마토', category: 'vegetable', varieties: ['일반토마토', '완숙토마토'] },
  { itemId: 'cherrytomato', name: '대추방울토마토', category: 'vegetable', varieties: ['대추토마토'] },
  { itemId: 'yellowpepper', name: '파프리카', category: 'vegetable', varieties: ['컬러파프리카'] },
  { itemId: 'redpepper', name: '피망', category: 'vegetable', varieties: ['청피망'] },
  { itemId: 'broccoli', name: '브로콜리', category: 'vegetable', varieties: [] },
  { itemId: 'spinach', name: '시금치', category: 'vegetable', varieties: [] },
  { itemId: 'lettuce', name: '상추', category: 'vegetable', varieties: ['적상추', '청상추'] },
  { itemId: 'perilla', name: '깻잎', category: 'vegetable', varieties: [] },
  { itemId: 'waterdropwort', name: '미나리', category: 'vegetable', varieties: [] },
  { itemId: 'kingoystermushroom', name: '새송이버섯', category: 'vegetable', varieties: [] },
  { itemId: 'oystermushroom', name: '느타리버섯', category: 'vegetable', varieties: ['느타리', '애느타리'] },
  { itemId: 'enokimushroom', name: '팽이버섯', category: 'vegetable', varieties: [] },
];

const BY_ITEM_ID = new Map(PRODUCE_CATALOG.map((entry) => [entry.itemId, entry]));

export function findCatalogEntry(itemId: string): ProduceCatalogEntry | undefined {
  return BY_ITEM_ID.get(itemId);
}

/** 품목의 품종·별칭 목록 (사전에 없으면 빈 배열) */
export function varietiesOf(itemId: string): string[] {
  return BY_ITEM_ID.get(itemId)?.varieties ?? [];
}
