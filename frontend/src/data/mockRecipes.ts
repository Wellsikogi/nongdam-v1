/**
 * 레시피 목업 — api/recipes.ts 가 백엔드 호출에 실패했을 때 대신 보여주는 데이터.
 *
 * TODO: 백엔드 /v1/recipes 가 안정되면 제거한다 (api/recipes.ts 의 fallback 도 함께).
 *
 * 재료의 itemId 는 반드시 서비스 품목 사전(lib/produceCatalog)에 있는 값이어야
 * 한다 — 그래야 재료비와 가격 추이를 실제 가격 데이터로 계산할 수 있다.
 * 조미료(간장·설탕·소금 등)는 가격 추적 대상이 아니라 재료 목록에서 뺐다.
 */
import type { Recipe, RecipeIngredient } from '../types';

/** 타입은 types/index.ts 로 옮겼다. 기존 import 경로를 깨지 않도록 다시 내보낸다. */
export type { Recipe, RecipeIngredient };

export const MOCK_RECIPES: Recipe[] = [];
