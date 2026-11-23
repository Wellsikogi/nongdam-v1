import { useEffect, useMemo, useState } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import type { PriceItem, Recipe } from '../../types';
import { fetchPrices } from '../../api/prices';
import { fetchRecipe } from '../../api/recipes';
import { computeRecipeCost } from '../../lib/recipeCost';
import RecipeCostView from '../../components/recipe/RecipeCostView';
import { Placeholder } from '../../components/ui/Section';

/** 카드에서 넘겨주는 출발 경로 — 뒤로 링크 문구를 여기에 맞춘다. */
const BACK_LABEL: Record<string, string> = {
  '/': '메인으로',
  '/recipes': '레시피 마당',
  '/recipes/all': '전체 레시피',
  '/mypage': '마이페이지',
  '/admin/recipes': '검수 화면',
};

/**
 * 레시피 상세 — 레시피 마당·메인페이지의 레시피 카드에서 들어온다.
 * 화면 자체는 레시피 마당의 추천 레시피와 같은 RecipeCostView 를 쓴다
 * (숏폼 · 재료/정량/가격 · 품목 합산 추이 그래프).
 */
export default function RecipeDetailPage() {
  const { recipeId } = useParams<{ recipeId: string }>();
  const { state } = useLocation() as { state: { from?: string } | null };
  const navigate = useNavigate();
  const [recipe, setRecipe] = useState<Recipe | null>(null);
  const [prices, setPrices] = useState<PriceItem[]>([]);
  const [loading, setLoading] = useState(true);

  // 레시피와 가격을 같이 받는다. 레시피를 못 찾으면(API 도, 목업에도 없음) null 로 두고
  // 아래에서 "찾을 수 없어요"를 그린다 — 가격 응답과 무관하게 판정해야 하므로 여기서 잡는다.
  useEffect(() => {
    if (!recipeId) {
      setLoading(false);
      return;
    }
    setLoading(true);
    Promise.all([fetchRecipe(recipeId).catch(() => null), fetchPrices()])
      .then(([found, priceList]) => {
        setRecipe(found);
        setPrices(priceList);
      })
      .finally(() => setLoading(false));
  }, [recipeId]);

  const cost = useMemo(
    () => (recipe ? computeRecipeCost(recipe, prices) : null),
    [recipe, prices],
  );

  if (!loading && !recipe) {
    return (
      <Placeholder title="레시피를 찾을 수 없어요">
        <Link to="/recipes" className="font-semibold text-brand">
          레시피 마당으로 돌아가기 →
        </Link>
      </Placeholder>
    );
  }

  // 품목 상세(/prices/onion)처럼 경로에 id 가 붙는 곳은 앞부분으로 맞춘다
  const backLabel = state?.from
    ? (BACK_LABEL[state.from] ?? (state.from.startsWith('/prices/') ? '품목 상세' : undefined))
    : undefined;

  return (
    <div>
      {/* 들어온 곳으로 되돌린다 — 히스토리를 되감아 스크롤 위치까지 그대로 복원한다. */}
      {backLabel ? (
        <button
          type="button"
          onClick={() => navigate(-1)}
          className="cursor-pointer text-[15.5px] text-brand transition-colors hover:text-brand-hover"
        >
          ← {backLabel}
        </button>
      ) : (
        <Link
          to="/recipes"
          className="text-[15.5px] text-brand transition-colors hover:text-brand-hover"
        >
          ← 레시피 마당
        </Link>
      )}

      <div className="mt-3.5">
        {loading || !recipe ? (
          <div className="h-[320px] animate-pulse rounded-2xl bg-surface-2" />
        ) : cost ? (
          <RecipeCostView cost={cost} headingLevel={1} />
        ) : (
          <Placeholder title={`${recipe.title} 의 재료비를 아직 계산할 수 없어요`}>
            이 레시피의 재료 중 가격을 추적하는 품목이 없거나, 재료 분량이 적혀 있지
            않습니다. 품목·분량이 채워지면 재료비와 가격 추이가 여기에 표시됩니다.
          </Placeholder>
        )}
      </div>
    </div>
  );
}
