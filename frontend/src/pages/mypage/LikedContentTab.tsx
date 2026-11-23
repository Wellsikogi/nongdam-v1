import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import type { FreeBoardPostPage, PriceItem, RecipePage } from '../../types';
import { fetchMyLikedFreeBoardPosts, unlikeMyFreeBoardPost } from '../../api/mypage';
import { fetchPrices } from '../../api/prices';
import { fetchLikedRecipes } from '../../api/recipes';
import { formatBoardDateTime } from '../../lib/board';
import { rankByIngredientDrop } from '../../lib/recipeCost';
import Card from '../../components/ui/Card';
import LikeButton from '../../components/common/LikeButton';
import RecipeCard from '../../components/recipe/RecipeCard';
import { FilterChip } from '../../components/ui/Chip';
import Pagination from '../../components/ui/Pagination';
import { Placeholder } from '../../components/ui/Section';
import TabPanel from './TabPanel';

type View = 'post' | 'recipe';

const VIEWS: { key: View; label: string }[] = [
  { key: 'recipe', label: '레시피' },
  { key: 'post', label: '게시글' },
];

/** 레시피 카드는 게시글 카드보다 커서 한 줄에 4개 × 3줄 = 12개를 한 페이지로 본다 */
const LIKED_RECIPES_PER_PAGE = 12;
const RECIPE_GRID = 'grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4';

/**
 * 마이페이지 '좋아하는 콘텐츠' — 좋아요한 자유게시판 글과 좋아요한 레시피.
 *
 * 게시글은 자유게시판 "인기 게시글"과 같은 카드로 보여주고(한 행 5개 × 4줄 = 한 페이지 20개),
 * 카드의 하트를 누르면 이 자리에서 바로 좋아요를 해제한다.
 * 레시피는 레시피 마당의 카드를 그대로 쓴다 — 하트로 해제하면 목록에서 빠지고, 서버 반영
 * 뒤 다시 받아 빈 자리를 채운다. 재료비는 레시피 마당과 같은 계산(가격 데이터 필요)이다.
 *
 * initialView — 밖에서 첫 화면을 지목할 수 있다 (마이페이지 ?view=post).
 * 기본은 칩 순서와 같은 레시피다.
 */
export default function LikedContentTab({ initialView = 'recipe' }: { initialView?: View }) {
  const [view, setView] = useState<View>(initialView);

  // 게시글 좋아요 토스트처럼 특정 화면을 지목해 들어온 경우 (?view=post)
  useEffect(() => {
    setView(initialView);
  }, [initialView]);

  /* ────────────── 게시글 ────────────── */
  const [postPage, setPostPage] = useState<FreeBoardPostPage | null>(null);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);

  const posts = postPage?.items ?? [];

  const loadPosts = useCallback(
    () => fetchMyLikedFreeBoardPosts(page).then(setPostPage),
    [page],
  );

  useEffect(() => {
    setLoading(true);
    loadPosts().finally(() => setLoading(false));
  }, [loadPosts]);

  // 좋아요를 해제해 페이지 수가 줄면 보고 있던 페이지를 당겨준다
  useEffect(() => {
    if (postPage && postPage.totalPages > 0 && page > postPage.totalPages) {
      setPage(postPage.totalPages);
    }
  }, [postPage, page]);

  const handleUnlike = async (postId: string) => {
    // 해제하면 이 목록에서 빠져야 하므로 화면에서 먼저 지우고,
    // 서버 반영 후 다시 받아 다음 페이지의 글로 빈 자리를 채운다
    setPostPage((prev) =>
      prev ? { ...prev, items: prev.items.filter((post) => post.id !== postId) } : prev,
    );
    try {
      await unlikeMyFreeBoardPost(postId);
    } finally {
      await loadPosts();
    }
  };

  /* ────────────── 레시피 ────────────── */
  const [recipePage, setRecipePage] = useState<RecipePage | null>(null);
  const [recipePageNo, setRecipePageNo] = useState(1);
  const [recipeLoading, setRecipeLoading] = useState(true);
  const [recipeError, setRecipeError] = useState<string | null>(null);
  const [prices, setPrices] = useState<PriceItem[]>([]);

  // 가격은 재료비 계산에만 쓰이고 자주 바뀌지 않으니 탭이 뜰 때 한 번만 받는다
  useEffect(() => {
    fetchPrices().then(setPrices);
  }, []);

  const loadRecipes = useCallback(
    () => fetchLikedRecipes(recipePageNo, LIKED_RECIPES_PER_PAGE).then(setRecipePage),
    [recipePageNo],
  );

  useEffect(() => {
    setRecipeLoading(true);
    setRecipeError(null);
    loadRecipes()
      .catch((err: unknown) =>
        setRecipeError(err instanceof Error ? err.message : '좋아요한 레시피를 불러오지 못했습니다.'),
      )
      .finally(() => setRecipeLoading(false));
  }, [loadRecipes]);

  useEffect(() => {
    if (recipePage && recipePage.totalPages > 0 && recipePageNo > recipePage.totalPages) {
      setRecipePageNo(recipePage.totalPages);
    }
  }, [recipePage, recipePageNo]);

  const recipes = recipePage?.items ?? [];
  const costById = useMemo(
    () => new Map(rankByIngredientDrop(recipes, prices).map((cost) => [cost.recipe.id, cost])),
    [recipes, prices],
  );

  // 카드의 하트가 서버에서 해제를 확정한 뒤 불러준다 — 게시글과 같은 순서로 빼고 다시 받는다
  const handleRecipeLikeChange = (recipeId: string, liked: boolean) => {
    if (liked) return;
    setRecipePage((prev) =>
      prev ? { ...prev, items: prev.items.filter((recipe) => recipe.id !== recipeId) } : prev,
    );
    void loadRecipes();
  };

  return (
    <TabPanel
      title="좋아하는 콘텐츠"
      desc="흥미롭게 본 게시글과 레시피를 확인하고 관리할 수 있습니다."
      aside={VIEWS.map((item) => (
        <FilterChip
          key={item.key}
          active={view === item.key}
          onClick={() => setView(item.key)}
        >
          {item.label}
        </FilterChip>
      ))}
    >
      {view === 'recipe' ? (
        recipeLoading ? (
          <div className={RECIPE_GRID}>
            {Array.from({ length: 4 }).map((_, i) => (
              <div key={i} className="h-[204px] animate-pulse rounded-xl bg-surface-2" />
            ))}
          </div>
        ) : recipeError ? (
          <Placeholder title="좋아요한 레시피를 불러오지 못했습니다.">{recipeError}</Placeholder>
        ) : recipes.length === 0 ? (
          <Placeholder title="좋아요한 레시피가 없습니다.">
            <Link to="/recipes" className="font-semibold text-brand">
              레시피 마당에서 마음에 드는 레시피에 하트를 눌러보세요 →
            </Link>
          </Placeholder>
        ) : (
          <>
            <div className={RECIPE_GRID}>
              {recipes.map((recipe) => (
                <RecipeCard
                  key={recipe.id}
                  recipe={recipe}
                  cost={costById.get(recipe.id) ?? null}
                  from="/mypage"
                  onLikeChange={(liked) => handleRecipeLikeChange(recipe.id, liked)}
                />
              ))}
            </div>
            <Pagination
              page={recipePageNo}
              totalPages={recipePage?.totalPages ?? 0}
              onChange={setRecipePageNo}
            />
          </>
        )
      ) : loading ? (
        <div className="grid grid-cols-5 gap-3">
          {Array.from({ length: 10 }).map((_, i) => (
            <div key={i} className="h-[108px] animate-pulse rounded-xl bg-surface-2" />
          ))}
        </div>
      ) : posts.length === 0 ? (
        <Placeholder title="좋아요한 게시글이 없습니다.">
          자유게시판에서 마음에 드는 글에 좋아요를 눌러보세요.
        </Placeholder>
      ) : (
        // 자유게시판 인기 게시글과 같은 5열 그리드 — 6개째부터 다음 줄로 내려간다
        <>
          <ul className="grid grid-cols-5 gap-3">
          {posts.map((post) => (
            <li key={post.id}>
              <Link to={`/community/free/${post.id}`} className="group block h-full">
                <Card interactive className="flex h-full flex-col justify-between gap-2.5">
                  <p className="line-clamp-2 font-display text-[14px] leading-snug font-bold">
                    {post.title}
                  </p>
                  <div className="flex items-end justify-between gap-2">
                    <div className="min-w-0">
                      <p className="truncate text-[11.5px] font-semibold text-ink-2">
                        {post.authorNickname}
                      </p>
                      <p className="truncate text-[11px] text-ink-decor">
                        {formatBoardDateTime(post.createdAt)}
                      </p>
                    </div>
                    {/* 눌러서 이 자리에서 바로 좋아요 해제 (카드 링크로 번지지 않는다) */}
                    <LikeButton
                      liked
                      count={post.likeCount}
                      size={16}
                      onToggle={() => handleUnlike(post.id)}
                    />
                  </div>
                </Card>
              </Link>
            </li>
          ))}
          </ul>
          {/* 페이지 전환 버튼은 목록 하단 가운데 */}
          <Pagination page={page} totalPages={postPage?.totalPages ?? 0} onChange={setPage} />
        </>
      )}
    </TabPanel>
  );
}
