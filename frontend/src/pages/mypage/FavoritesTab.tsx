import { Link } from 'react-router-dom';
import ProduceIcon from '../../components/common/ProduceIcon';
import { useFavorites } from '../../context/FavoritesContext';
import TabPanel from './TabPanel';

/**
 * 마이페이지 '관심 농산물 관리'. 목록의 원본은 서버이며, 새로고침·계정 전환 후에도
 * 현재 로그인한 사용자의 즐겨찾기만 표시된다.
 */
export default function FavoritesTab() {
  const { favoriteProducts, loading } = useFavorites();

  return (
    <TabPanel
      title="관심 농산물 관리"
      desc="관심 품목으로 등록한 농산물을 확인하고 관리할 수 있습니다."
    >
      {loading ? (
        <div className="grid gap-3 sm:grid-cols-2">
          {Array.from({ length: 4 }).map((_, index) => (
            <div key={index} className="h-20 animate-pulse rounded-xl bg-surface-2" />
          ))}
        </div>
      ) : favoriteProducts.length === 0 ? (
        <p className="rounded-xl border border-line bg-surface-2 px-5 py-8 text-center text-sm text-ink-3">
          아직 관심 품목이 없습니다.
        </p>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          {favoriteProducts.map((favorite) => (
            <Link
              key={favorite.productId}
              to={`/prices/${favorite.productCode}`}
              className="flex items-center gap-3 rounded-xl border border-line bg-surface px-4 py-3 transition-colors hover:border-brand"
            >
              <ProduceIcon itemId={favorite.productCode} size={34} />
              <span className="font-semibold text-ink">{favorite.name}</span>
              <span className="ml-auto text-xs text-ink-3">가격 보기 →</span>
            </Link>
          ))}
        </div>
      )}
    </TabPanel>
  );
}
