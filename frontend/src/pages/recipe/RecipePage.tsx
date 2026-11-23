import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import type { PriceItem, Recipe } from '../../types';
import { fetchPrices } from '../../api/prices';
import { fetchRecipes } from '../../api/recipes';
import { rankByIngredientDrop } from '../../lib/recipeCost';
import { matchesRecipe, rankSearchResults } from '../../lib/recipeSearch';
import { SEARCH_MAX_LENGTH } from '../../lib/search';
import { useRecipeLikes } from '../../context/RecipeLikesContext';
import InlineSearch from '../../components/common/InlineSearch';
import RecipeCard from '../../components/recipe/RecipeCard';
import RowPager from '../../components/ui/RowPager';
import Section, { PageHead, Placeholder } from '../../components/ui/Section';

/**
 * 레시피 마당 — 상단 네비게이션 "레시피 마당"
 *
 * 구성 (두 섹션이 같은 모양의 카드를 쓴다 — 숏폼 썸네일 · 요리 이름 + 좋아요 ·
 * 한 줄 설명 · 재료 · 재료비 + 변동폭)
 *  1 추천 레시피 — 재료비가 많이 내린 순서
 *  2 인기 레시피 — 좋아요 많은 순서
 * 두 섹션 모두 한 줄(4개)씩만 놓고, 나머지는 섹션 오른쪽 위 좌·우 버튼으로 넘긴다.
 * 검색어를 넣으면 두 섹션 대신 "검색 결과" 한 섹션(두 줄, 8개씩)으로 바뀐다 — 예전엔 인기 레시피
 * 줄만 걸러서 위쪽 추천 줄이 그대로 남아 검색이 안 되는 것처럼 보였다.
 *
 * TODO(예정): 레시피 CRUD, 숏폼 영상 연동, 저장(북마크)
 */
/** 한 줄에 놓는 카드 수 = 한 페이지 */
const PAGE_SIZE = 4;
/** 검색 결과는 두 줄(8개)씩 */
const SEARCH_PAGE_SIZE = 8;
/** 두 섹션이 함께 쓰는 카드 줄 — 넓은 화면에서 한 줄에 4개 */
const CARD_ROW = 'grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4';

/** 목록을 한 페이지만큼 잘라준다. 목록이 줄어 페이지 번호가 넘치면 당겨준다. */
function usePage<T>(items: T[], page: number, size = PAGE_SIZE) {
  const totalPages = Math.max(1, Math.ceil(items.length / size));
  const current = Math.min(page, totalPages);
  return {
    totalPages,
    current,
    visible: items.slice((current - 1) * size, current * size),
  };
}

export default function RecipePage() {
  const [recipes, setRecipes] = useState<Recipe[]>([]);
  const [prices, setPrices] = useState<PriceItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState('');
  const [recommendPage, setRecommendPage] = useState(1);
  const [popularPage, setPopularPage] = useState(1);
  const [searchPage, setSearchPage] = useState(1);
  const { sortByLikes } = useRecipeLikes();

  // 검색어가 바뀌면 결과 1페이지로 — 안 그러면 결과 3개짜리 검색에서 5페이지에 머문다
  useEffect(() => {
    setSearchPage(1);
  }, [query]);

  // 레시피와 가격을 같이 받는다 — 재료비 정렬은 둘이 다 있어야 계산할 수 있어서
  // 어느 한쪽만 먼저 그리면 순서가 한 번 튄다.
  useEffect(() => {
    Promise.all([fetchRecipes(), fetchPrices()])
      .then(([recipeList, priceList]) => {
        setRecipes(recipeList);
        setPrices(priceList);
      })
      .finally(() => setLoading(false));
  }, []);

  const ranked = useMemo(() => rankByIngredientDrop(recipes, prices), [recipes, prices]);
  const costOf = (recipeId: string) =>
    ranked.find((entry) => entry.recipe.id === recipeId) ?? null;

  /** 재료비 낙폭이 큰 순서 (rankByIngredientDrop 이 이미 그 순서로 준다) */
  const recommended = useMemo(() => ranked.map((cost) => cost.recipe), [ranked]);

  // 카드에 보이는 좋아요 수와 같은 값으로 정렬한다 — 하트를 누른 직후의 변화도 순서에
  // 반영된다 (RecipeLikesContext 주석 참고).
  const popular = useMemo(() => sortByLikes(recipes), [recipes, sortByLikes]);

  /** 검색 중인가 — 검색어가 있으면 추천·인기 대신 결과 섹션 하나만 그린다 */
  const searching = query.trim().length > 0;
  const results = useMemo(
    () =>
      searching
        ? rankSearchResults(popular.filter((recipe) => matchesRecipe(recipe, query)), query)
        : [],
    [popular, query, searching],
  );

  const recommendRow = usePage(recommended, recommendPage);
  const popularRow = usePage(popular, popularPage);
  const searchRow = usePage(results, searchPage, SEARCH_PAGE_SIZE);

  return (
    <>
      <PageHead
        title="레시피 마당"
        desc="오늘 장보기한 재료로 만들 수 있는 요리를 찾아보세요."
      />

      <div className="mb-5.5">
        <InlineSearch
          size="lg"
          maxLength={SEARCH_MAX_LENGTH}
          placeholder="레시피 이름이나 재료로 검색해보세요"
          onSearch={setQuery}
        />
        {/* 임시 — 시드된 레시피 전체를 훑어보는 화면으로 간다. 정식 화면이 생기면 뺀다. */}
        {!loading && (
          <div className="mt-2 text-right text-[13px]">
            <Link
              to="/recipes/all"
              className="text-brand transition-colors hover:text-brand-hover"
            >
              전체 레시피 {recipes.length.toLocaleString()}개 보기 →
            </Link>
          </div>
        )}
      </div>

      {searching ? (
        /* ---------- 검색 결과 (검색어가 있을 때 두 섹션을 대신한다) ---------- */
        <Section
          title={`"${query.trim()}" 검색 결과`}
          desc={
            loading
              ? '레시피를 불러오는 중이에요.'
              : `${results.length.toLocaleString()}개 · 제목에 들어 있는 레시피를 먼저, 재료에만 들어 있는 레시피를 뒤에 보여줘요.`
          }
          tone="accent"
          aside={
            !loading && (
              <RowPager
                page={searchRow.current}
                totalPages={searchRow.totalPages}
                onChange={setSearchPage}
                label="검색 결과"
                className="shrink-0"
              />
            )
          }
        >
          {loading ? (
            <CardRowSkeleton />
          ) : searchRow.visible.length === 0 ? (
            <Placeholder title="검색 결과가 없어요">
              "{query.trim()}" 이 들어간 요리 이름·재료·태그가 없습니다. 띄어쓰기는 무시하니 다른
              이름으로 찾아보세요 (예: 닭발, 두부, 자취요리).
            </Placeholder>
          ) : (
            <RecipeRow recipes={searchRow.visible} costOf={costOf} />
          )}
        </Section>
      ) : (
      <>
      {/* ---------- 1. 추천 레시피 ---------- */}
      <Section
        title="추천 레시피"
        desc="어제보다 재료비가 많이 내린 순서로 정렬했어요."
        tone="accent"
        aside={
          !loading && (
            <RowPager
              page={recommendRow.current}
              totalPages={recommendRow.totalPages}
              onChange={setRecommendPage}
              label="추천 레시피"
              className="shrink-0"
            />
          )
        }
      >
        {loading ? (
          <CardRowSkeleton />
        ) : recommendRow.visible.length === 0 ? (
          <Placeholder title="지금은 추천할 레시피가 없어요">
            재료비를 계산할 수 있는 레시피가 아직 없습니다. 가격 데이터가 들어오면 여기에
            추천이 올라옵니다.
          </Placeholder>
        ) : (
          <RecipeRow recipes={recommendRow.visible} costOf={costOf} />
        )}
      </Section>

      {/* ---------- 2. 인기 레시피 ---------- */}
      <Section
        title="인기 레시피"
        desc="좋아요를 많이 받은 순서로 표시돼요."
        aside={
          !loading && (
            <RowPager
              page={popularRow.current}
              totalPages={popularRow.totalPages}
              onChange={setPopularPage}
              label="인기 레시피"
              className="shrink-0"
            />
          )
        }
      >
        {loading ? (
          <CardRowSkeleton />
        ) : popularRow.visible.length === 0 ? (
          <Placeholder title="아직 레시피가 없어요">
            레시피가 들어오면 좋아요 많은 순서로 여기에 보입니다.
          </Placeholder>
        ) : (
          <RecipeRow recipes={popularRow.visible} costOf={costOf} />
        )}
      </Section>
      </>
      )}
    </>
  );
}

/** 카드 한 줄 (최대 4개) */
function RecipeRow({
  recipes,
  costOf,
}: {
  recipes: Recipe[];
  costOf: (recipeId: string) => ReturnType<typeof rankByIngredientDrop>[number] | null;
}) {
  return (
    <div className={CARD_ROW}>
      {recipes.map((recipe) => (
        <RecipeCard
          key={recipe.id}
          recipe={recipe}
          cost={costOf(recipe.id)}
          from="/recipes"
          showThumbnail
        />
      ))}
    </div>
  );
}

/** 가격을 받아오는 동안 카드 자리를 잡아둔다 — 로딩 후 화면이 밀리지 않게 같은 높이로 */
function CardRowSkeleton() {
  return (
    <div className={CARD_ROW}>
      {Array.from({ length: PAGE_SIZE }).map((_, i) => (
        <div key={i} className="h-[340px] animate-pulse rounded-xl bg-surface-2" />
      ))}
    </div>
  );
}
