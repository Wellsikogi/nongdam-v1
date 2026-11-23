import { useToast } from '../context/ToastContext';
import { withParticle } from './korean';

/**
 * 게시글 좋아요 토스트 — 관심 품목·관심 레시피와 같은 형태로 누를 때와 취소할 때
 * 모두 알리고, 마이페이지의 "좋아하는 콘텐츠 › 게시글"로 갈 수 있게 한다.
 *
 * 좋아요 토글 자체는 목록·상세 화면이 각자 낙관적 갱신과 재조회를 하고 있어서
 * 여기서는 알림만 맡는다(관심 품목 하트처럼 토글까지 감싸지 않는다).
 */
export function usePostLikeToast() {
  const { showToast } = useToast();

  return (title: string, liked: boolean) =>
    showToast({
      icon: <img src="/icons/heart.svg" alt="" className="size-[26px] shrink-0 object-contain" />,
      message: liked
        ? `${withParticle(title, '을', '를')} 좋아요한 게시글에 추가했습니다.`
        : `${withParticle(title, '을', '를')} 좋아요한 게시글에서 제외했습니다.`,
      actionLabel: '좋아요한 게시글 보기',
      actionTo: '/mypage?tab=liked&view=post',
    });
}
