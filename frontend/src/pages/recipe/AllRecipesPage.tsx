import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import type { PriceItem, Recipe } from '../../types';
import { fetchPrices } from '../../api/prices';
import { fetchRecipes } from '../../api/recipes';
import { useAuth } from '../../context/AuthContext';
import { rankByIngredientDrop } from '../../lib/recipeCost';
import InlineSearch from '../../components/common/InlineSearch';
import { matchesRecipe } from '../../lib/recipeSearch';
import RecipeCard from '../../components/recipe/RecipeCard';
import RowPager from '../../components/ui/RowPager';
import Section, { PageHead, Placeholder } from '../../components/ui/Section';

/**
 * 전체 레시피 보기 — 임시 화면.
 *
 * 시드로 들어간 레시피가 전부 어떻게 보이는지 훑어보기 위한 것이다. 정식 화면(태그 필터 ·
 * 정렬 · 무한 스크롤 등)은 프론트엔드 담당이 만들고, 그때 이 파일은 지우거나 대체한다.
 * 그래서 새 컴포넌트를 만들지 않고 레시피 마당의 카드·검색·페이저를 그대로 빌려 쓴다.
 *
 * 필터·페이징은 전부 화면 안에서 한다 — fetchRecipes 가 이미 전체를 받아오기 때문에
 * 서버에 다시 갈 이유가 없다.
 */
const PAGE_SIZE = 24;
const CARD_GRID = 'grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4';

export default function AllRecipesPage() {
  const { user } = useAuth();
  const [recipes, setRecipes] = useState<Recipe[]>([]);
  const [prices, setPrices] = useState<PriceItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState('');
  const [videoOnly, setVideoOnly] = useState(false);
  const [page, setPage] = useState(1);

  useEffect(() => {
    Promise.all([fetchRecipes(), fetchPrices()])
      .then(([recipeList, priceList]) => {
        setRecipes(recipeList);
        setPrices(priceList);
      })
      .finally(() => setLoading(false));
  }, []);

  // 조건이 바뀌면 1페이지로 — 안 그러면 결과 3개짜리 검색에서 12페이지에 머문다.
  useEffect(() => {
    setPage(1);
  }, [query, videoOnly]);

  /** 재료비는 카드가 받아 그리기만 한다. 계산은 레시피 마당과 같은 함수를 쓴다. */
  const costById = useMemo(
    () => new Map(rankByIngredientDrop(recipes, prices).map((cost) => [cost.recipe.id, cost])),
    [recipes, prices],
  );

  // 검색 규칙은 레시피 마당과 같다(lib/recipeSearch) — 제목·태그·재료, 공백 무시
  const filtered = useMemo(
    () =>
      recipes.filter(
        (recipe) => (!videoOnly || recipe.youtubeId) && matchesRecipe(recipe, query),
      ),
    [recipes, query, videoOnly],
  );

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const current = Math.min(page, totalPages);
  const visible = filtered.slice((current - 1) * PAGE_SIZE, current * PAGE_SIZE);
  const withVideo = recipes.filter((recipe) => recipe.youtubeId).length;

  return (
    <>
      <PageHead
        title="전체 레시피"
        desc={
          loading
            ? '레시피를 불러오는 중이에요.'
            : `${recipes.length.toLocaleString()}개 중 ${filtered.length.toLocaleString()}개 · 영상 있는 레시피 ${withVideo.toLocaleString()}개 · 임시 화면입니다.`
        }
      />

      <div className="mb-5.5 flex flex-wrap items-center gap-x-4 gap-y-3">
        <div className="min-w-[260px] flex-1">
          <InlineSearch size="lg" placeholder="레시피 이름이나 재료로 검색해보세요" onSearch={setQuery} />
        </div>
        <label className="flex cursor-pointer items-center gap-2 text-[13.5px] text-ink-2">
          <input
            type="checkbox"
            checked={videoOnly}
            onChange={(event) => setVideoOnly(event.target.checked)}
            className="size-4 accent-brand"
          />
          영상 있는 것만
        </label>
        <Link to="/recipes" className="text-[13.5px] text-brand transition-colors hover:text-brand-hover">
          ← 레시피 마당
        </Link>
        {/* 관리자에게만 보이는 진입점 — 권한 검사는 서버가 한다 */}
        {user?.role === 'ADMIN' && (
          <Link
            to="/admin/recipes"
            className="text-[13.5px] font-semibold text-brand transition-colors hover:text-brand-hover"
          >
            검수 화면 →
          </Link>
        )}
      </div>

      <Section
        title={`${current} / ${totalPages} 페이지`}
        desc={`한 페이지에 ${PAGE_SIZE}개씩 보여줘요.`}
        aside={
          !loading && (
            <RowPager
              page={current}
              totalPages={totalPages}
              onChange={setPage}
              label="전체 레시피"
              className="shrink-0"
            />
          )
        }
      >
        {loading ? (
          <div className={CARD_GRID}>
            {Array.from({ length: 8 }).map((_, i) => (
              <div key={i} className="h-[340px] animate-pulse rounded-xl bg-surface-2" />
            ))}
          </div>
        ) : visible.length === 0 ? (
          <Placeholder title="조건에 맞는 레시피가 없어요">
            검색어나 필터를 바꿔보세요.
          </Placeholder>
        ) : (
          <div className={CARD_GRID}>
            {visible.map((recipe) => (
              <RecipeCard
                key={recipe.id}
                recipe={recipe}
                cost={costById.get(recipe.id) ?? null}
                from="/recipes/all"
                showThumbnail
              />
            ))}
          </div>
        )}
      </Section>
    </>
  );
}
