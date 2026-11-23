import type { ProduceCategory } from '../types';
import { findCatalogEntry } from './produceCatalog';

/**
 * itemId(= 상품 코드) → 대분류.
 *
 * 분류 값은 품목 사전(produceCatalog) 한 곳에만 두고 여기서는 조회만 한다.
 * 두 곳에 같은 목록을 두면 품목이 추가될 때 한쪽만 고쳐져 카테고리 필터에서
 * 조용히 빠지는 일이 생긴다.
 */
export function inferProduceCategory(itemId: string): ProduceCategory {
  // 사전에 없는 품목(= 서비스 범위 밖인데 API 가 내려준 경우)은 항목이 가장 많은
  // 채소로 취급한다. 필터에서 사라지는 것보다 낫다.
  return findCatalogEntry(itemId)?.category ?? 'vegetable';
}

export const CATEGORY_LABEL: Record<ProduceCategory, string> = {
  fruit: '과일',
  vegetable: '채소',
  grain: '곡물',
};
