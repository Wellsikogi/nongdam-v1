import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { Heart } from '@phosphor-icons/react';
import { cn } from '../../lib/cn';

/** 터짐 조각이 날아가는 방향 — 여섯 갈래로 고르게 */
const SPARK_ANGLES = [0, 60, 120, 180, 240, 300];
/** 터짐 애니메이션 길이(ms). styles/index.css 의 heart-burst-* 와 같은 값이어야 한다. */
const BURST_MS = 460;

/**
 * 좋아요 버튼 — 테두리 하트를 누르면 빨간 채움 하트로 바뀌며 개수가 1 올라가고,
 * 다시 누르면 원래대로 취소되며 1 내려간다(토글).
 * Link 카드 위에 얹을 때가 많아서 클릭 시 상위 Link 로 이벤트가 번지지 않게 막는다.
 *
 * 켜지는 순간에는 하트가 한 번 부풀고 같은 색의 고리·조각이 퍼진다. 끄는 순간에는
 * 아무 효과도 주지 않는다 — 되돌리는 동작까지 축하하면 실수로 눌렀을 때 시끄럽다.
 * 효과는 `liked` 가 false → true 로 바뀌는 것을 보고 건다. 그래서 낙관적 갱신을 하는
 * 화면(자유게시판)이든 서버 응답을 기다리는 화면(레시피)이든 실제로 켜진 순간에 터진다.
 *
 * layout
 *  - stacked : 하트 아래 개수 (자유게시판 카드 오른쪽)
 *  - inline  : 하트 옆 개수 (레시피 카드 제목 줄처럼 높이가 아쉬운 자리)
 */
export default function LikeButton({
  liked,
  count,
  onToggle,
  size = 20,
  layout = 'stacked',
  className,
  countClassName,
}: {
  liked: boolean;
  count: number;
  onToggle: () => void;
  size?: number;
  layout?: 'stacked' | 'inline';
  className?: string;
  /** 하트를 키운 자리에서 숫자만 11px 로 남지 않게 따로 키울 때 */
  countClassName?: string;
}) {
  const inline = layout === 'inline';

  const [bursting, setBursting] = useState(false);
  const wasLiked = useRef(liked);
  useEffect(() => {
    const previous = wasLiked.current;
    wasLiked.current = liked;
    if (!liked || previous) return;

    setBursting(true);
    const timer = window.setTimeout(() => setBursting(false), BURST_MS);
    return () => window.clearTimeout(timer);
  }, [liked]);

  /** 조각이 날아가는 거리와 크기는 하트 크기를 따라간다 — 작은 하트에 큰 불꽃은 안 어울린다 */
  const sparkDistance = Math.round(size * 0.85);
  const sparkSize = Math.max(3, Math.round(size * 0.15));

  return (
    <button
      type="button"
      aria-pressed={liked}
      aria-label={liked ? '좋아요 취소' : '좋아요'}
      onClick={(e) => {
        e.preventDefault();
        e.stopPropagation();
        onToggle();
      }}
      className={cn(
        'flex shrink-0 cursor-pointer items-center',
        inline ? 'gap-1' : 'flex-col gap-0.5',
        className,
      )}
    >
      {/* 하트와 터짐을 같은 중심에 겹쳐 놓는 자리. 터짐은 레이아웃을 밀지 않도록
          absolute 로 띄우고, 크기는 하트만큼만 차지한다. */}
      <span
        className="relative inline-flex shrink-0 items-center justify-center"
        style={{ width: size, height: size }}
      >
        {bursting && (
          <span
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 flex items-center justify-center text-up"
          >
            <span className="heart-burst-ring absolute inset-0 rounded-full border-2 border-current" />
            {SPARK_ANGLES.map((angle) => (
              <span
                key={angle}
                className="heart-burst-spark absolute rounded-full bg-current"
                style={
                  {
                    width: sparkSize,
                    height: sparkSize,
                    '--spark-angle': `${angle}deg`,
                    '--spark-distance': `${sparkDistance}px`,
                  } as CSSProperties
                }
              />
            ))}
          </span>
        )}

        {/* inline 은 카드 안 보조 요소라 비어 있을 때 흐리게 두고, 호버에서만 하트색을
            비친다 — 제목보다 진한 하트가 시선을 먼저 끌면 안 된다. */}
        <Heart
          size={size}
          weight={liked ? 'fill' : 'regular'}
          className={cn(
            'relative transition-colors',
            bursting && 'heart-pop',
            liked ? 'text-up' : inline ? 'text-ink-decor hover:text-up-ink' : 'text-ink',
          )}
        />
      </span>
      <span className={cn('tnum text-[11px] font-semibold text-ink-3', countClassName)}>
        {count}
      </span>
    </button>
  );
}
