import { request } from './client';

export interface FavoriteProductResponse {
  favoriteProductId: number;
  productId: number;
  productCode: string;
  name: string;
  createdAt: string;
}

interface ProductSummary {
  productId: number;
  productCode: string;
}

/** 로그인한 사용자의 관심 품목을 서버에서 조회한다. */
export function fetchFavorites(): Promise<FavoriteProductResponse[]> {
  return request<FavoriteProductResponse[]>('/v1/me/favorites');
}

/** 화면이 쓰는 품목 코드와 백엔드가 요구하는 숫자 PK를 연결한다. */
export function fetchProductIds(): Promise<ProductSummary[]> {
  return request<ProductSummary[]>('/v1/products');
}

export function addFavorite(productId: number): Promise<FavoriteProductResponse> {
  return request<FavoriteProductResponse>(`/v1/favorites/${productId}`, { method: 'POST' });
}

export function removeFavorite(productId: number): Promise<void> {
  return request<void>(`/v1/favorites/${productId}`, { method: 'DELETE' });
}
