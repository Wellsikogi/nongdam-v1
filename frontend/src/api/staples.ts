import type { StapleItem, StapleItemInput } from '../types';
import { request } from './client';

/**
 * 공산품 단가표 API — 관리자 전용(서버가 ROLE_ADMIN 검사). 목업 대체가 없다.
 *
 *   GET  /v1/admin/staples            -> StapleItemResponse[] (사용 횟수 많은 순)
 *   POST /v1/admin/staples            -> 새 항목 (만든 뒤 안 붙은 재료를 바로 다시 매핑한다)
 *   PUT  /v1/admin/staples/{id}       -> 전체 값 갱신
 *   POST /v1/admin/staples/remap      -> { attached: n } 새로 붙은 재료 줄 수
 *
 * 단가를 고치면 레시피 응답의 fixedCostKrw 가 그 즉시 바뀐다 — 서버가 읽을 때 계산한다.
 */
interface StapleItemResponse {
  stapleId: number;
  name: string;
  aliases: string | null;
  priceBasis: 'KG' | 'L';
  pricePerBasis: number | null;
  gramsPerPiece: number | null;
  usageCount: number;
}

function toStaple(item: StapleItemResponse): StapleItem {
  return {
    id: String(item.stapleId),
    name: item.name,
    aliases: item.aliases ?? '',
    priceBasis: item.priceBasis,
    pricePerBasis: item.pricePerBasis,
    gramsPerPiece: item.gramsPerPiece,
    usageCount: item.usageCount,
  };
}

function toRequestBody(input: StapleItemInput) {
  return JSON.stringify({
    name: input.name.trim(),
    aliases: input.aliases.trim() || null,
    priceBasis: input.priceBasis,
    pricePerBasis: input.pricePerBasis,
    gramsPerPiece: input.gramsPerPiece,
  });
}

export async function fetchStaples(): Promise<StapleItem[]> {
  return (await request<StapleItemResponse[]>('/v1/admin/staples')).map(toStaple);
}

export async function createStaple(input: StapleItemInput): Promise<StapleItem> {
  return toStaple(
    await request<StapleItemResponse>('/v1/admin/staples', { method: 'POST', body: toRequestBody(input) }),
  );
}

export async function updateStaple(id: string, input: StapleItemInput): Promise<StapleItem> {
  return toStaple(
    await request<StapleItemResponse>(`/v1/admin/staples/${id}`, { method: 'PUT', body: toRequestBody(input) }),
  );
}

export async function remapStaples(): Promise<number> {
  const res = await request<{ attached: number }>('/v1/admin/staples/remap', { method: 'POST' });
  return res.attached;
}
