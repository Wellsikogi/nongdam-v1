import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import {
  addFavorite,
  fetchFavorites,
  fetchProductIds,
  removeFavorite,
  type FavoriteProductResponse,
} from '../api/favorites';
import { useAuth } from './AuthContext';

interface FavoritesContextValue {
  favoriteIds: string[];
  favoriteProducts: FavoriteProductResponse[];
  isFavorite: (productCode: string) => boolean;
  toggle: (productCode: string) => Promise<boolean>;
  loading: boolean;
}

const FavoritesContext = createContext<FavoritesContextValue | null>(null);

/** 서버를 관심 품목의 단일 원본으로 사용한다. 화면의 품목 코드는 서버의 숫자 PK와
 * 다르므로 로그인 시 전체 품목 목록을 받아 등록·해제 요청에 사용할 ID를 캐시한다. */
export function FavoritesProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const [favoriteProducts, setFavoriteProducts] = useState<FavoriteProductResponse[]>([]);
  const [productIds, setProductIds] = useState<Map<string, number>>(new Map());
  const [loading, setLoading] = useState(false);

  // 계정이 바뀌면 이전 계정의 상태를 먼저 지우고 새 계정 데이터를 조회한다.
  useEffect(() => {
    let cancelled = false;
    setFavoriteProducts([]);
    setProductIds(new Map());

    if (!user) {
      setLoading(false);
      return undefined;
    }

    setLoading(true);
    Promise.all([fetchFavorites(), fetchProductIds()])
      .then(([favorites, products]) => {
        if (cancelled) return;
        setFavoriteProducts(favorites);
        const ids = new Map(products.map((product) => [product.productCode, product.productId]));
        // 비활성 품목이 기존 즐겨찾기에 남아 있어도 해제할 수 있도록 서버 목록도 합친다.
        favorites.forEach((favorite) => ids.set(favorite.productCode, favorite.productId));
        setProductIds(ids);
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        console.warn('[favorites] 서버에서 관심 품목을 불러오지 못했습니다.', error);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [user?.memberId, user?.id]);

  const isFavorite = useCallback(
    (productCode: string) =>
      Boolean(user) && favoriteProducts.some((favorite) => favorite.productCode === productCode),
    [favoriteProducts, user],
  );

  const toggle = useCallback(async (productCode: string) => {
    const productId = productIds.get(productCode);
    if (productId === undefined) {
      throw new Error('품목 정보를 찾을 수 없습니다. 잠시 후 다시 시도해주세요.');
    }

    const current = favoriteProducts.find((favorite) => favorite.productCode === productCode);
    if (current) {
      await removeFavorite(productId);
      setFavoriteProducts((previous) =>
        previous.filter((favorite) => favorite.productCode !== productCode),
      );
      return false;
    }

    const added = await addFavorite(productId);
    setFavoriteProducts((previous) => [
      added,
      ...previous.filter((favorite) => favorite.productCode !== productCode),
    ]);
    return true;
  }, [favoriteProducts, productIds]);

  const value = useMemo<FavoritesContextValue>(
    () => ({
      favoriteIds: user ? favoriteProducts.map((favorite) => favorite.productCode) : [],
      favoriteProducts,
      isFavorite,
      toggle,
      loading,
    }),
    [favoriteProducts, isFavorite, loading, toggle, user],
  );

  return <FavoritesContext.Provider value={value}>{children}</FavoritesContext.Provider>;
}

export function useFavorites(): FavoritesContextValue {
  const ctx = useContext(FavoritesContext);
  if (!ctx) {
    throw new Error('useFavorites 는 FavoritesProvider 안에서만 사용할 수 있습니다.');
  }
  return ctx;
}
