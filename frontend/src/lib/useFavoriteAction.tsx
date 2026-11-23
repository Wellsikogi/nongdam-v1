import { useAuth } from '../context/AuthContext';
import { useFavorites } from '../context/FavoritesContext';
import { useToast } from '../context/ToastContext';
import { withParticle } from './korean';
import ProduceIcon from '../components/common/ProduceIcon';
import { Heart } from '@phosphor-icons/react';

/**
 * 하트 버튼(아이콘형 FavoriteButton, 상세페이지의 텍스트형 버튼)이 공유하는
 * 클릭 동작: 비로그인이면 토글하지 않고 로그인 안내 토스트를 띄우며,
 * 로그인 상태에서는 추가·해제 모두 관심 품목 토스트를 띄운다.
 */
export function useFavoriteAction(itemId: string, name: string) {
  const { user } = useAuth();
  const { isFavorite, toggle, loading } = useFavorites();
  const { showToast } = useToast();
  const active = isFavorite(itemId);

  const handleToggle = async () => {
    if (!user) {
      showToast({
        icon: <Heart size={26} weight="bold" className="text-up-ink" />,
        message: '관심 농산물을 등록하려면 로그인이 필요합니다.',
        actionLabel: '로그인 페이지로 이동하기',
        actionTo: '/login',
      });
      return;
    }
    if (loading) return;

    try {
      const added = await toggle(itemId);
      showToast({
        icon: <ProduceIcon itemId={itemId} size={26} />,
        message: `${withParticle(name, '이', '가')} 관심 품목${added ? '에 추가' : '에서 해제'}되었습니다.`,
        actionLabel: '관심 품목 보기',
        actionTo: '/mypage?tab=favorites',
      });
    } catch (err) {
      showToast({
        icon: <Heart size={26} weight="fill" className="text-up-ink" />,
        message: err instanceof Error ? err.message : '관심 품목 변경에 실패했습니다.',
      });
    }
  };

  return { active, handleToggle, loading };
}
