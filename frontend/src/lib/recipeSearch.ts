import type { Recipe } from '../types';

/**
 * 레시피 검색 — 레시피 마당과 전체 레시피 화면이 같은 규칙을 쓴다.
 *
 * 제목·태그·재료 이름을 보고, 공백과 대소문자는 무시한다 — "김치 찌개" 로도 "김치찌개" 를 찾고,
 * "돼지고기 앞다리살" 처럼 여러 단어를 띄어 쓰면 전부 들어 있는 레시피만 남긴다.
 * 목록이 782개뿐이라 서버에 묻지 않고 받아둔 목록에서 바로 거른다.
 */

/** 비교용 문자열 — 공백을 빼고 소문자로 */
export function normalizeSearchText(text: string): string {
  return text.replace(/\s+/g, '').toLowerCase();
}

function termsOf(query: string): string[] {
  return query.trim().split(/\s+/).filter(Boolean).map(normalizeSearchText);
}

/** 필드 사이에 '|' 를 두어 "…파" + "스타…" 가 "파스타" 로 이어 붙는 일을 막는다 */
function haystackOf(recipe: Recipe): string {
  return normalizeSearchText(
    [recipe.title, ...recipe.tags, ...recipe.ingredients.map((ingredient) => ingredient.label)].join('|'),
  );
}

export function matchesRecipe(recipe: Recipe, query: string): boolean {
  const terms = termsOf(query);
  if (terms.length === 0) return true;
  const haystack = haystackOf(recipe);
  return terms.every((term) => haystack.includes(term));
}

/**
 * 검색 결과 순서 — 제목에 검색어가 있는 레시피를 재료에만 있는 것보다 앞에 둔다.
 * 그 안에서는 넘겨받은 순서(좋아요 순)를 그대로 지킨다 (sort 는 안정 정렬).
 */
export function rankSearchResults(recipes: Recipe[], query: string): Recipe[] {
  const terms = termsOf(query);
  if (terms.length === 0) return recipes;
  const inTitle = (recipe: Recipe) => {
    const title = normalizeSearchText(recipe.title);
    return terms.some((term) => title.includes(term));
  };
  return [...recipes].sort((a, b) => Number(inTitle(b)) - Number(inTitle(a)));
}
