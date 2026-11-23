import type { PriceItem } from '../types';
import { PRODUCE_CATALOG, type ProduceCatalogEntry } from './produceCatalog';

/**
 * 메인페이지 검색 — 입력 즉시 후보를 좁혀 보여주기 위한 매칭 로직.
 *
 * 규칙
 *  - 품목명(배추)으로만 걸린다. 품종명(알배추·아오리)은 검색어로 받지 않는다 —
 *    "아오"를 쳤는데 사과가 뜨면 사용자는 왜 나왔는지 알 수 없어서다.
 *  - 가격 데이터가 있는 품목을 먼저, 없는 품목은 뒤로 (없으면 "준비 중"으로 안내).
 *  - 같은 조건이면 정확히 일치 > 앞부분 일치 > 부분 일치 순.
 */
export interface ProduceSearchResult {
  itemId: string;
  name: string;
  /** 가격 데이터. 아직 수집되지 않은 품목이면 undefined */
  item?: PriceItem;
}

/** 공백·대소문자 차이는 무시하고 비교한다 ("샤인 머스캣" → "샤인머스캣") */
function normalize(text: string): string {
  return text.replace(/\s+/g, '').toLowerCase();
}

interface Scored extends ProduceSearchResult {
  score: number;
}

/** 낮을수록 앞에 온다 */
function scoreOf(entry: ProduceCatalogEntry, query: string): Scored | null {
  const name = normalize(entry.name);
  if (name === query) return { itemId: entry.itemId, name: entry.name, score: 0 };
  if (name.startsWith(query)) return { itemId: entry.itemId, name: entry.name, score: 1 };
  if (name.includes(query)) return { itemId: entry.itemId, name: entry.name, score: 2 };

  // 영문 코드(cabbage)로도 찾을 수 있게 — 개발·QA 편의 겸 URL 을 아는 사용자용
  if (entry.itemId.startsWith(query)) {
    return { itemId: entry.itemId, name: entry.name, score: 5 };
  }
  return null;
}

/**
 * 검색 대상 목록.
 *
 * 기본은 품목 사전(= 서비스 품목 범위)이지만, API 가 사전에 없는 품목의 가격을
 * 내려주는 경우(범위 확정 전 시드 데이터 등)도 검색에 포함한다 — 화면에는 가격이
 * 보이는데 검색으로는 못 찾는 상태가 더 이상하기 때문이다.
 */
function searchIndex(prices: PriceItem[]): ProduceCatalogEntry[] {
  const known = new Set(PRODUCE_CATALOG.map((entry) => entry.itemId));
  const extras = prices
    .filter((price) => !known.has(price.itemId))
    .map<ProduceCatalogEntry>((price) => ({
      itemId: price.itemId,
      name: price.name,
      category: price.category,
      varieties: [],
    }));
  return [...PRODUCE_CATALOG, ...extras];
}

export function searchProduce(
  query: string,
  prices: PriceItem[],
  limit = 6,
): ProduceSearchResult[] {
  const q = normalize(query);
  if (!q) return [];

  const priceByItemId = new Map(prices.map((price) => [price.itemId, price]));

  return searchIndex(prices)
    .map((entry) => scoreOf(entry, q))
    .filter((result): result is Scored => result !== null)
    .map((result) => ({ ...result, item: priceByItemId.get(result.itemId) }))
    .sort((a, b) => {
      // 데이터가 있는 품목이 언제나 먼저 — 검색의 목적이 "지금 가격 확인"이라서.
      const dataDiff = Number(Boolean(b.item)) - Number(Boolean(a.item));
      if (dataDiff !== 0) return dataDiff;
      if (a.score !== b.score) return a.score - b.score;
      return a.name.localeCompare(b.name, 'ko');
    })
    .slice(0, limit)
    .map(({ score: _score, ...result }) => result);
}
