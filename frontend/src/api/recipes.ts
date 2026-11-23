import type { Recipe, RecipeAdminPatch, RecipePage, RecipeReviewFilter } from '../types';
import { request } from './client';
import { MOCK_RECIPES } from '../data/mockRecipes';
import { findCatalogEntry } from '../lib/produceCatalog';

/**
 * 레시피 API — 백엔드 계약.
 * DB 는 backend/src/main/resources/db/migration/V12__add_recipes.sql 이다.
 *
 *   GET    /v1/recipes?page=1&size=N            -> RecipePageResponse (로그인 시 liked 채워짐)
 *   GET    /v1/recipes?itemId=onion&size=8      -> 그 품목이 들어간 레시피만
 *   GET    /v1/recipes/{recipeId}               -> RecipeResponse (열 때마다 viewCount +1)
 *   POST   /v1/recipes/{recipeId}/like          -> RecipeResponse (갱신된 likeCount · liked), 중복 409
 *   DELETE /v1/recipes/{recipeId}/like          -> RecipeResponse, 안 누른 것 취소 409
 *   GET    /v1/me/liked-recipes?page=1&size=N   -> RecipePageResponse (내가 누른 순, 로그인 필요)
 *
 * 응답 필드는 DB 컬럼을 camelCase 로 옮긴 것이고, 서버가 따로 만들어 주는 값은 둘이다.
 *   - ingredients[].itemId : products.product_code (프론트 품목 코드 — product_id 가 아니다)
 *   - tags[]               : '#' 을 붙여 내려준다 (DB 에는 '#' 없이 저장)
 * 분량은 amountGram(그램)으로 받고 kg 환산은 여기 toRecipe 에서만 한다 —
 * 어느 한쪽에서만 나누게 고정해 두면 "1000배" 사고가 나지 않는다. 필드 이름이
 * 단위를 말하고 있으니 서버는 amount_gram 을 그대로 옮기면 된다.
 */
interface RecipeIngredientResponse {
  /** 가격 추적 품목 코드. 조미료 등은 null */
  itemId: string | null;
  label: string;
  section: string | null;
  amountText: string | null;
  amountGram: number | null;
  /** 원문에 분량이 없어 서버가 기본 분량표로 amountText·amountGram 을 채웠는가 */
  estimated: boolean;
  /** 'g' 또는 'ml' — 액체(단가표 기준 L)면 ml */
  unit: 'g' | 'ml';
  sortOrder: number;
  stapleId: number | null;
  stapleName: string | null;
  /** 고정가 재료비(원) — 단가 있는 공산품에만 */
  fixedCostKrw: number | null;
}

interface RecipeResponse {
  recipeId: number;
  title: string;
  summary: string | null;
  tags: string[];
  likeCount: number;
  liked?: boolean;
  youtubeVideoId: string | null;
  videoDurationSec: number | null;
  sourceUrl: string | null;
  /** 원 글 작성일 (yyyy-MM-dd) */
  sourceDate: string | null;
  active: boolean;
  reviewNote: string | null;
  ingredients: RecipeIngredientResponse[];
}

/** 목록 응답 봉투 — 자유게시판(FreeBoardPostPage)과 같은 모양, page 는 1부터 */
interface RecipePageResponse {
  items: RecipeResponse[];
  page: number;
  size: number;
  totalElements: number;
  totalPages: number;
}

/**
 * 레시피는 노출 중인 것을 전부 받아온다 — 페이지를 끝까지 넘겨서.
 *
 * 추천 레시피(재료비 낙폭 순)는 서버가 아니라 lib/recipeCost 가 가격 데이터와 함께
 * 계산하므로, 정렬하려면 후보 전체가 프론트에 있어야 한다. 서버 페이지 크기(상한)에
 * 맞춰 200개씩 끊어 받고 totalPages 까지 이어 붙인다. 지금은 782건(4페이지)이다.
 * 몇천 건이 되면 이 방식이 아니라 서버 쪽 계산으로 옮기는 게 맞다 — MAX_PAGES 는
 * 그 선을 넘었을 때 무한정 받지 않게 막는 안전핀이다.
 */
const RECIPE_PAGE_SIZE = 200;
const RECIPE_MAX_PAGES = 10;

function toRecipe(recipe: RecipeResponse): Recipe {
  return {
    // 라우트(/recipes/:recipeId)와 좋아요 저장소가 문자열 id 를 쓴다.
    id: String(recipe.recipeId),
    title: recipe.title,
    summary: recipe.summary ?? '',
    // 서버가 '#' 을 붙여 주기로 했지만, 빠져 와도 화면이 깨지지 않게 여기서 한 번 더 맞춘다.
    tags: recipe.tags.map((tag) => (tag.startsWith('#') ? tag : `#${tag}`)),
    likes: recipe.likeCount,
    liked: recipe.liked ?? false,
    youtubeId: recipe.youtubeVideoId ?? undefined,
    sourceDate: recipe.sourceDate ?? undefined,
    sourceUrl: recipe.sourceUrl ?? undefined,
    active: recipe.active,
    reviewNote: recipe.reviewNote ?? undefined,
    ingredients: [...recipe.ingredients]
      // 서버 정렬을 믿지 않고 원문 순서(sort_order)로 다시 세운다 — 카드가 앞 네 개만 보여준다.
      .sort((a, b) => a.sortOrder - b.sortOrder)
      .map((ingredient) => ({
        // 품목 사전에 없는 코드는 itemId 로 치지 않는다. 서비스에서 뺀 품목(참깨)도
        // 레시피 재료로는 남아 서버가 코드를 계속 내려주는데, 그대로 받으면 가격
        // 페이지에 없는 품목으로 링크가 걸린다. 사전 밖 재료는 조미료와 같게 다룬다.
        itemId: ingredient.itemId && findCatalogEntry(ingredient.itemId) ? ingredient.itemId : undefined,
        label: ingredient.label,
        section: ingredient.section ?? undefined,
        amount: ingredient.amountText ?? '',
        quantityKg: ingredient.amountGram == null ? null : ingredient.amountGram / 1000,
        estimated: ingredient.estimated || undefined,
        unit: ingredient.unit === 'ml' ? 'ml' : 'g',
        stapleName: ingredient.stapleName ?? undefined,
        fixedCost: ingredient.fixedCostKrw ?? undefined,
      })),
  };
}

/**
 * 실제 백엔드 호출이 실패하면(서버 미기동, 엔드포인트 미구현, Vite 프록시가 연결
 * 실패를 500 으로 감싸서 내려주는 경우 포함) 개발 편의를 위해 목업 데이터로 대체한다.
 * 콘솔에 경고를 남겨서 "지금 실제 데이터가 아니다"를 알 수 있게 한다. (api/prices.ts 와 같은 방식)
 */
export async function fetchRecipes(): Promise<Recipe[]> {
  try {
    const items: RecipeResponse[] = [];
    let page = 1;
    let totalPages = 1;
    do {
      const res = await request<RecipePageResponse>(
        `/v1/recipes?page=${page}&size=${RECIPE_PAGE_SIZE}`,
      );
      items.push(...res.items);
      totalPages = res.totalPages;
      page += 1;
    } while (page <= totalPages && page <= RECIPE_MAX_PAGES);
    return items.map(toRecipe);
  } catch (err) {
    console.warn('[recipes] 백엔드 응답에 실패해 목업 데이터로 표시합니다.', err);
    return MOCK_RECIPES;
  }
}

export async function fetchRecipe(recipeId: string): Promise<Recipe> {
  try {
    return toRecipe(await request<RecipeResponse>(`/v1/recipes/${recipeId}`));
  } catch (err) {
    const mock = MOCK_RECIPES.find((recipe) => recipe.id === recipeId);
    if (!mock) throw err;
    console.warn('[recipes] 백엔드 응답에 실패해 목업 데이터로 표시합니다.', err);
    return mock;
  }
}

/**
 * 좋아요 — 자유게시판(likeFreeBoardPost)과 같은 규약이다. 서버가 갱신된 레시피를
 * 돌려주므로 호출한 쪽은 그 값으로 likes · liked 를 덮어쓰면 된다.
 * 목업 대체는 하지 않는다 — 실패했는데 성공한 것처럼 하트를 채우면 안 된다.
 * RecipeLikesContext 는 아직 localStorage 를 쓰고 있고, 서버 저장으로 옮길 때 이 둘을 붙인다.
 */
export async function likeRecipe(recipeId: string): Promise<Recipe> {
  return toRecipe(
    await request<RecipeResponse>(`/v1/recipes/${recipeId}/like`, { method: 'POST' }),
  );
}

export async function unlikeRecipe(recipeId: string): Promise<Recipe> {
  return toRecipe(
    await request<RecipeResponse>(`/v1/recipes/${recipeId}/like`, { method: 'DELETE' }),
  );
}

/**
 * 내가 좋아요한 레시피 — 마이페이지 탭. 로그인 전용이라 목업 대체가 없다
 * (비로그인이면 서버가 거절하고, 그건 화면이 그대로 보여줘야 하는 사실이다).
 * 이 목록은 정의상 전부 좋아요한 레시피라 서버도 liked=true 로 내려준다.
 */
export async function fetchLikedRecipes(page = 1, size = 20): Promise<RecipePage> {
  const params = new URLSearchParams({ page: String(page), size: String(size) });
  const res = await request<RecipePageResponse>(`/v1/me/liked-recipes?${params}`);
  return { ...res, items: res.items.map(toRecipe) };
}

/**
 * 관리자 검수 목록 — 숨긴 레시피까지 전부. 관리자 전용(서버가 ROLE_ADMIN 검사)이라 목업 대체가 없다.
 *   GET /v1/admin/recipes?filter=needs-review|no-video|inactive|all&q=&page=&size=
 */
export async function fetchAdminRecipes(params: {
  filter?: RecipeReviewFilter;
  q?: string;
  page?: number;
  size?: number;
} = {}): Promise<RecipePage> {
  const query = new URLSearchParams({
    filter: params.filter ?? 'needs-review',
    page: String(params.page ?? 1),
    size: String(params.size ?? 20),
  });
  if (params.q?.trim()) query.set('q', params.q.trim());
  const res = await request<RecipePageResponse>(`/v1/admin/recipes?${query}`);
  return { ...res, items: res.items.map(toRecipe) };
}

/**
 * 관리자 부분 수정 — PATCH /v1/admin/recipes/{id}. 보내지 않은 필드는 그대로, '' 은 지운다.
 * 유튜브 URL 을 그대로 보내도 서버가 11자 ID 로 바꿔 저장한다. 갱신된 레시피를 돌려준다.
 */
export async function updateAdminRecipe(recipeId: string, patch: RecipeAdminPatch): Promise<Recipe> {
  return toRecipe(
    await request<RecipeResponse>(`/v1/admin/recipes/${recipeId}`, {
      method: 'PATCH',
      body: JSON.stringify(patch),
    }),
  );
}

/**
 * 이 품목이 들어간 레시피 — 품목 상세의 연계 레시피. 서버가 좋아요 → 최신 글 순으로 준다.
 * 백엔드가 없으면 목업에서 재료 코드로 걸러 같은 모양으로 돌려준다.
 */
export async function fetchRecipesByItem(itemId: string, limit = 8): Promise<Recipe[]> {
  try {
    const params = new URLSearchParams({ itemId, page: '1', size: String(limit) });
    const res = await request<RecipePageResponse>(`/v1/recipes?${params}`);
    return res.items.map(toRecipe);
  } catch (err) {
    console.warn('[recipes] 백엔드 응답에 실패해 목업 데이터로 표시합니다.', err);
    return MOCK_RECIPES.filter((recipe) =>
      recipe.ingredients.some((ingredient) => ingredient.itemId === itemId),
    ).slice(0, limit);
  }
}
