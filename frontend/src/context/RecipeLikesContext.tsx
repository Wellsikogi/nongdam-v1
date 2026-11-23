import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import type { Recipe } from '../types';
import { likeRecipe, unlikeRecipe } from '../api/recipes';
import { useAuth } from './AuthContext';

/** 누른 뒤 서버가 확정해 준 상태 */
export interface RecipeLikeState {
  liked: boolean;
  likes: number;
}

interface RecipeLikesContextValue {
  /** 이 레시피에 내가 좋아요를 눌러둔 상태인지 — 비로그인이면 항상 false */
  isLiked: (recipe: Recipe) => boolean;
  /** 화면에 보여줄 좋아요 수 — 누른 직후의 변화까지 반영한 값 */
  likeCount: (recipe: Recipe) => number;
  /**
   * 인기 순 정렬 — likeCount 와 같은 값(누른 직후의 변화 포함)으로 내림차순.
   * 동점은 제목 가나다순으로 묶어서 같은 목록이면 늘 같은 순서가 나오게 한다.
   */
  sortByLikes: (recipes: Recipe[]) => Recipe[];
  /**
   * 서버에 좋아요를 누르거나 취소한다. 성공하면 확정된 상태를 돌려주고 실패하면 throw 한다 —
   * 실패했는데 하트를 채워 두면 안 되므로 낙관적 갱신은 하지 않는다.
   */
  toggle: (recipe: Recipe) => Promise<RecipeLikeState>;
}

const RecipeLikesContext = createContext<RecipeLikesContextValue | null>(null);

/**
 * 레시피 좋아요 — 서버(recipe_likes)가 진실이다.
 *
 * 레시피를 받아올 때 서버가 liked · likes 를 함께 내려주므로 그게 기준값이고,
 * 이 화면에 머무는 동안 내가 누른 변화만 overrides 에 얹어 둔다. 예전에는
 * localStorage 에 눌린 id 를 저장했는데(좋아요 API 가 없던 때), 이제 그 저장소는 쓰지 않는다.
 *
 * 한 화면에 레시피 카드가 여러 장 동시에 떠 있으므로(메인 4장 + 레시피 마당 8장)
 * 상태를 Context 로 앱 전역에 하나만 둔다 — 카드마다 따로 들고 있으면 같은 레시피의
 * 하트가 카드마다 다르게 보인다.
 *
 * 인기 순 정렬(sortByLikes)도 이 값을 쓴다. 예전에는 받아온 시점의 recipe.likes 스냅샷으로만
 * 매겼는데 — 누르는 순간 카드가 자리를 옮기지 않게 하려던 것이다 — 카드에 보이는 숫자는
 * 올라가는데 순서는 그대로여서 "좋아요가 인기 레시피에 반영되지 않는다"로 읽혔다(QA 지적).
 * 숫자와 순서가 어긋나는 쪽이 더 큰 문제라, 지금은 둘 다 같은 값을 본다.
 */
export function RecipeLikesProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const [overrides, setOverrides] = useState<Record<string, RecipeLikeState>>({});

  // 로그아웃하거나 다른 계정으로 들어오면 이전 사용자가 누른 변화는 버린다.
  useEffect(() => {
    setOverrides({});
  }, [user?.id]);

  const isLiked = useCallback(
    (recipe: Recipe) => (user ? (overrides[recipe.id]?.liked ?? recipe.liked ?? false) : false),
    [overrides, user],
  );

  const likeCount = useCallback(
    (recipe: Recipe) => overrides[recipe.id]?.likes ?? recipe.likes,
    [overrides],
  );

  const sortByLikes = useCallback(
    (list: Recipe[]) =>
      [...list].sort((a, b) => {
        const diff = (overrides[b.id]?.likes ?? b.likes) - (overrides[a.id]?.likes ?? a.likes);
        return diff !== 0 ? diff : a.title.localeCompare(b.title, 'ko');
      }),
    [overrides],
  );

  const toggle = useCallback(
    async (recipe: Recipe) => {
      const currentlyLiked = overrides[recipe.id]?.liked ?? recipe.liked ?? false;
      const updated = currentlyLiked ? await unlikeRecipe(recipe.id) : await likeRecipe(recipe.id);
      const next: RecipeLikeState = { liked: updated.liked ?? !currentlyLiked, likes: updated.likes };
      setOverrides((prev) => ({ ...prev, [recipe.id]: next }));
      return next;
    },
    [overrides],
  );

  const value = useMemo<RecipeLikesContextValue>(
    () => ({ isLiked, likeCount, sortByLikes, toggle }),
    [isLiked, likeCount, sortByLikes, toggle],
  );

  return <RecipeLikesContext.Provider value={value}>{children}</RecipeLikesContext.Provider>;
}

export function useRecipeLikes(): RecipeLikesContextValue {
  const ctx = useContext(RecipeLikesContext);
  if (!ctx) {
    throw new Error('useRecipeLikes 는 RecipeLikesProvider 안에서만 사용할 수 있습니다.');
  }
  return ctx;
}
