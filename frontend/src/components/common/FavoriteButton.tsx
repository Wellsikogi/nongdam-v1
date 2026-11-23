import { Heart } from '@phosphor-icons/react';
import { cn } from '../../lib/cn';
import { useFavoriteAction } from '../../lib/useFavoriteAction';

const TONES = {
  /** 밝은 배경 위 (기본 카드) */
  default: 'text-ink-decor hover:text-up-ink',
  /** 딥그린 배경 위 (featured 카드) */
  onDark: 'text-on-dark-3 hover:text-accent-on-dark',
} as const;

const ACTIVE = {
  default: 'text-up-ink',
  onDark: 'text-accent-on-dark',
} as const;

/**
 * 관심 농산물 등록 하트 버튼. Link 카드 위에 얹을 때가 많아서
 * 클릭 시 상위 Link 로 이벤트가 번지지 않게 막아준다.
 * 색은 className 오버라이드가 아니라 tone 으로 고른다 — 밖에서 색 유틸리티를
 * 덮어씌우면 순서 문제로 무시될 수 있어서다(Card.tsx 참고).
 *
 * 비로그인 상태에서는 토글 대신 로그인 안내 토스트를 띄운다(useFavoriteAction).
 */
export default function FavoriteButton({
  itemId,
  name,
  size = 20,
  tone = 'default',
  className,
}: {
  itemId: string;
  name: string;
  size?: number;
  tone?: keyof typeof TONES;
  className?: string;
}) {
  const { active, handleToggle, loading } = useFavoriteAction(itemId, name);

  return (
    <button
      type="button"
      disabled={loading}
      aria-label={active ? '관심 농산물에서 제거' : '관심 농산물로 등록'}
      aria-pressed={active}
      onClick={(e) => {
        e.preventDefault();
        e.stopPropagation();
        handleToggle();
      }}
      className={cn(
        'flex cursor-pointer items-center justify-center rounded-full transition-colors',
        active ? ACTIVE[tone] : TONES[tone],
        className,
      )}
    >
      {/* 등록 전엔 테두리만 남은 빈 하트, 등록하면 꽉 찬 하트로 바뀐다 */}
      <Heart size={size} weight={active ? 'fill' : 'regular'} />
    </button>
  );
}
