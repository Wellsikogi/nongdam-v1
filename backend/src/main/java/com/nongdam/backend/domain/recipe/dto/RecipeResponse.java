package com.nongdam.backend.domain.recipe.dto;

import com.nongdam.backend.domain.recipe.entity.Recipe;
import com.nongdam.backend.domain.recipe.entity.DefaultAmount;
import com.nongdam.backend.domain.recipe.entity.RecipeDefaultAmount;
import com.nongdam.backend.domain.recipe.entity.StapleDefaultAmount;
import com.nongdam.backend.domain.recipe.entity.RecipeIngredient;
import com.nongdam.backend.domain.recipe.entity.RecipeTag;
import lombok.Builder;
import lombok.Getter;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;

/**
 * 레시피 한 건. 필드 이름은 프론트 계약(frontend/src/api/recipes.ts 의 RecipeResponse)과 같다.
 */
@Getter @Builder
public class RecipeResponse {
    private Long recipeId;
    private String title;
    private String summary;
    /** '#자취요리' 형태 — DB 에는 '#' 없이 있고 여기서 붙인다 */
    private List<String> tags;
    private int likeCount;
    private int viewCount;
    /** 조회한 회원이 이 레시피에 좋아요를 눌러둔 상태인지 — 비로그인이면 항상 false */
    private boolean liked;
    /** 유튜브 영상 ID(11자). 영상을 못 찾은 레시피는 null 이고 프론트가 자리표시를 그린다 */
    private String youtubeVideoId;
    private Integer videoDurationSec;
    private String sourceUrl;
    private LocalDate sourceDate;
    private boolean active;
    /** 검수 메모 — 관리자 화면용. 사람이 봐야 할 이유가 있을 때만 값이 있고, 확인하면 지운다 */
    private String reviewNote;
    private List<RecipeIngredientResponse> ingredients;

    public static RecipeResponse from(Recipe recipe, List<RecipeIngredient> ingredients, List<RecipeTag> tags) {
        return from(recipe, ingredients, tags, false);
    }

    public static RecipeResponse from(Recipe recipe, List<RecipeIngredient> ingredients,
                                      List<RecipeTag> tags, boolean liked) {
        return from(recipe, ingredients, tags, liked, Map.of(), Map.of());
    }

    /**
     * @param productDefaults 품목 id → 기본 분량(recipe_default_amounts). 36종 재료에 쓴다.
     * @param stapleDefaults  단가표 id → 기본 분량(staple_default_amounts). 조미료 등 부재료에 쓴다.
     *
     * <p>둘 다 그램이 없는 줄에만 적용하고 estimated 를 켠다. 비어 있으면 그런 줄은
     * amountGram null 로 나가 재료비에서 빠진다.
     */
    public static RecipeResponse from(Recipe recipe, List<RecipeIngredient> ingredients,
                                      List<RecipeTag> tags, boolean liked,
                                      Map<Long, RecipeDefaultAmount> productDefaults,
                                      Map<Long, StapleDefaultAmount> stapleDefaults) {
        return builder()
                .recipeId(recipe.getId())
                .title(recipe.getTitle())
                .summary(recipe.getSummary())
                .tags(tags.stream().map(tag -> "#" + tag.getTag()).toList())
                .likeCount(recipe.getLikeCount())
                .viewCount(recipe.getViewCount())
                .liked(liked)
                .youtubeVideoId(recipe.getYoutubeVideoId())
                .videoDurationSec(recipe.getVideoDurationSec())
                .sourceUrl(recipe.getSourceUrl())
                .sourceDate(recipe.getSourceDate())
                .active(recipe.isActive())
                .reviewNote(recipe.getReviewNote())
                .ingredients(ingredients.stream()
                        .map(ingredient -> RecipeIngredientResponse.from(
                                ingredient, fallbackFor(ingredient, productDefaults, stapleDefaults)))
                        .toList())
                .build();
    }

    /**
     * 이 재료에 맞는 기본 분량을 고른다. 36종이면 품목 표, 단가표에 붙었으면 부재료 표,
     * 둘 다 아니면 없다(이름과 분량만 보이는 줄).
     */
    private static DefaultAmount fallbackFor(RecipeIngredient ingredient,
                                             Map<Long, RecipeDefaultAmount> productDefaults,
                                             Map<Long, StapleDefaultAmount> stapleDefaults) {
        if (ingredient.isTracked()) {
            return productDefaults.get(ingredient.getProduct().getId());
        }
        if (ingredient.getStaple() != null) {
            return stapleDefaults.get(ingredient.getStaple().getId());
        }
        return null;
    }
}
