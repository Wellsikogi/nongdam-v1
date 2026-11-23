import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import type { Recipe } from '../types';
import { useAuth } from '../context/AuthContext';
import { useRecipeLikes } from '../context/RecipeLikesContext';
import { useToast } from '../context/ToastContext';
import { withParticle } from './korean';

const HEART_ICON = (
  <img src="/icons/heart.svg" alt="" className="size-[26px] shrink-0 object-contain" />
);

/**
 * 레시피 카드·상세의 좋아요 하트가 공유하는 클릭 동작.
 * 관심 품목 하트(useFavoriteAction)와 같은 규칙이다 — 비로그인이면 토글하지 않고
 * 로그인 페이지로 보내고, 로그인 상태에서는 서버에 반영한 뒤 하단 토스트로 알린다.
 * 서버가 거절하면(중복 · 네트워크) 하트는 그대로 두고 이유를 토스트로 보여준다.
 *
 * onChange — 결과가 확정된 뒤 부른다. 마이페이지 '좋아하는 레시피'처럼 해제되면
 * 목록에서 빼야 하는 화면이 쓴다.
 */
export function useRecipeLikeAction(recipe: Recipe, onChange?: (liked: boolean) => void) {
  const { user } = useAuth();
  const navigate = useNavigate();
  const { isLiked, likeCount, toggle } = useRecipeLikes();
  const { showToast } = useToast();
  // 응답을 기다리는 동안 연타를 막는다 — 두 번째 요청은 서버가 409 로 거절하지만 토스트가 튄다.
  const [pending, setPending] = useState(false);
  const liked = isLiked(recipe);
  const count = likeCount(recipe);

  const handleToggle = async () => {
    if (!user) {
      navigate('/login');
      return;
    }
    if (pending) return;

    setPending(true);
    try {
      const next = await toggle(recipe);
      showToast({
        icon: HEART_ICON,
        message: `${withParticle(recipe.title, '을', '를')} 관심 레시피${
          next.liked ? '에 추가' : '에서 제외'
        }했습니다.`,
        actionLabel: '관심 레시피 보기',
        actionTo: '/mypage?tab=liked&view=recipe',
      });
      onChange?.(next.liked);
    } catch (err) {
      showToast({
        icon: HEART_ICON,
        message:
          err instanceof Error && err.message
            ? err.message
            : '좋아요를 처리하지 못했습니다. 잠시 후 다시 시도해주세요.',
      });
    } finally {
      setPending(false);
    }
  };

  return { liked, count, handleToggle };
}
