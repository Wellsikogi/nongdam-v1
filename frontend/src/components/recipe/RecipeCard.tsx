import { Link } from 'react-router-dom';
import { YoutubeLogo } from '@phosphor-icons/react';
import type { Recipe, RecipeIngredient } from '../../types';
import type { RecipeCost } from '../../lib/recipeCost';

/**
 * 카드 칩에 올릴 재료 네 개 — 가격을 추적하는 품목(아이콘 있음)을 앞에, 모자라면 조미료로 채운다.
 * 원문 순서대로 자르면 "식용유 · 된장 · 쌈장 · 고추장"처럼 조미료만 남는 카드가 생긴다.
 */
function chipIngredients(recipe: Recipe): RecipeIngredient[] {
  const tracked = recipe.ingredients.filter((ingredient) => ingredient.itemId);
  const others = recipe.ingredients.filter((ingredient) => !ingredient.itemId);
  return [...tracked, ...others].slice(0, 4);
}
import { formatChange } from '../../lib/signal';
import { formatWon } from '../../lib/priceSeries';
import { useRecipeLikeAction } from '../../lib/useRecipeLikeAction';
import { cn } from '../../lib/cn';
import LikeButton from '../common/LikeButton';
import ProduceIcon from '../common/ProduceIcon';

/**
 * 레시피 목록 카드 — 누르면 상세 페이지로 가고, 제목 오른쪽 하트로 좋아요를 누른다.
 *
 * 위에서부터 숏폼 썸네일 · 요리 이름 + 좋아요 · 한 줄 설명 · 재료 · 재료비 + 변동폭
 * 순서로 쌓고, 전부 카드 테두리 안에 들어간다.
 *
 * 요약(2줄)과 재료 칩(2줄)이 들어갈 자리를 min-h 로 미리 잡아둔다 — 칩이 한 줄인
 * 카드와 두 줄인 카드가 섞이면 글씨가 눌린 것처럼 답답해 보이기 때문이다.
 * 요약에는 break-keep(단어 중간에서 줄바꿈 금지) + text-balance(두 줄의 길이를
 * 비슷하게)를 걸어둔다 — 카드가 좁은 자리에서 "…배추김치 한 / 통." 처럼 한 글자만
 * 다음 줄로 떨어지는 것을 막는다.
 */
export default function RecipeCard({
  recipe,
  cost,
  from,
  showThumbnail = false,
  onLikeChange,
}: {
  recipe: Recipe;
  cost: RecipeCost | null;
  /** 상세에서 돌아갈 곳(뒤로 링크 문구)을 위해 남기는 출발 경로 */
  from?: string;
  /**
   * 카드 위쪽에 숏폼 썸네일 자리를 둔다.
   * 레시피 마당처럼 카드가 넓은 자리에서만 켠다 — 메인페이지의 좁은 2×2 묶음에서는
   * 썸네일이 카드를 한 화면 넘게 늘려버린다.
   */
  showThumbnail?: boolean;
  /** 하트를 눌러 좋아요가 확정된 뒤 알려준다 — 해제되면 목록에서 빼야 하는 화면용 */
  onLikeChange?: (liked: boolean) => void;
}) {
  const { liked, count, handleToggle } = useRecipeLikeAction(recipe, onLikeChange);

  return (
    <Link
      to={`/recipes/${recipe.id}`}
      state={from ? { from } : undefined}
      className="group block h-full"
    >
      <div
        className={cn(
          'flex h-full flex-col rounded-xl border border-line bg-surface p-4 shadow-card transition-all',
          'group-hover:-translate-y-0.5 group-hover:border-brand group-hover:shadow-lift',
          !showThumbnail && 'min-h-[204px] p-5',
        )}
      >
        {showThumbnail && (
          <div className="mb-3.5 overflow-hidden rounded-lg">
            {recipe.youtubeId ? (
              /* 유튜브 썸네일은 16:9 캔버스다(hq720 1280×720, mqdefault 320×180 — 실제 이미지를
                 받아 확인했다). 세로 박스에 cover 로 넣으면 양옆이 잘리므로 박스도 16:9 로 맞춘다.
                 hq720 이 없는 옛 영상은 hqdefault(4:3, 위아래 검은 띠)로 대체하는데, 16:9 박스의
                 cover 가 그 띠만 정확히 잘라낸다.

                 loading="lazy" 는 일부러 안 쓴다 — 한 화면에 8장까지만 뜨는데(RowPager 로
                 페이지가 나뉜다) 브라우저의 지연 로딩 판정이 늦게 걸리면(화면이 포커스를
                 잃은 상태로 열렸을 때 특히) 뷰포트 안에 있는 카드조차 몇 초씩 빈 채로 남고,
                 실제로 그 때문에 "영상이 안 뜬다"는 증상이 재현됐다. */
              <img
                src={`https://i.ytimg.com/vi/${recipe.youtubeId}/hq720.jpg`}
                onError={(event) => {
                  const img = event.currentTarget;
                  if (!img.src.endsWith('/hqdefault.jpg')) {
                    img.src = `https://i.ytimg.com/vi/${recipe.youtubeId}/hqdefault.jpg`;
                  }
                }}
                alt=""
                className="aspect-video w-full bg-surface-2 object-cover"
              />
            ) : (
              /* 영상을 붙이기 전까지 자리만 잡아둔다 — 임의의 이미지를 채우지 않는다. */
              <div className="flex aspect-video w-full flex-col items-center justify-center gap-1.5 rounded-lg border-[1.5px] border-dashed border-line-strong bg-surface-2 px-3 text-center">
                <YoutubeLogo size={26} weight="duotone" className="text-ink-decor" />
                <span className="font-display text-[12.5px] font-bold text-ink-2">숏폼 썸네일</span>
                <span className="text-[11px] text-ink-3">영상 연동 후 노출됩니다.</span>
              </div>
            )}
          </div>
        )}

        <div className="flex items-start justify-between gap-2">
          <h3 className="font-display text-[15px] leading-[1.35] font-bold break-keep transition-colors group-hover:text-brand">
            {recipe.title}
          </h3>
          <LikeButton
            liked={liked}
            count={count}
            onToggle={handleToggle}
            size={17}
            layout="inline"
            className="mt-px"
          />
        </div>

        <p className="mt-1.5 line-clamp-2 min-h-[40px] text-[12.5px] leading-[1.55] text-balance break-keep text-ink-2">
          {recipe.summary}
        </p>

        <div className="mt-3 flex min-h-[56px] flex-wrap content-start gap-1.5">
          {chipIngredients(recipe).map((ingredient, index) => (
            <span
              key={ingredient.itemId ?? `${index}-${ingredient.label}`}
              className="flex h-6 items-center gap-1 rounded-full bg-surface-2 px-2 text-[11.5px] whitespace-nowrap text-ink-2"
            >
              {ingredient.itemId && <ProduceIcon itemId={ingredient.itemId} size={14} />}
              {ingredient.label}
            </span>
          ))}
        </div>

        <div className="mt-auto flex items-baseline justify-between gap-2 border-t border-line pt-3">
          {cost ? (
            <span className="flex items-baseline gap-1.5">
              <span className="tnum font-display text-[14px] font-bold">
                {formatWon(cost.totalNow)}원
              </span>
              {/* 일부 재료만 가격을 아는 경우 합계가 실제보다 싸 보이므로 기준을 밝힌다 */}
              {cost.pricedCount < cost.totalCount && (
                <span className="text-[11px] text-ink-3">
                  재료 {cost.pricedCount}/{cost.totalCount}
                </span>
              )}
            </span>
          ) : (
            <span className="text-[12px] text-ink-decor">재료비 준비 중</span>
          )}
          {cost && (
            <span
              className={cn(
                'tnum text-[12px] font-semibold',
                cost.changePct < 0 ? 'text-down-ink' : 'text-up-ink',
              )}
            >
              {formatChange(cost.changePct)}
            </span>
          )}
        </div>
      </div>
    </Link>
  );
}
