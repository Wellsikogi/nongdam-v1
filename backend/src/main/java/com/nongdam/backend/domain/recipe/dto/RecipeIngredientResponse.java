package com.nongdam.backend.domain.recipe.dto;

import com.nongdam.backend.domain.recipe.entity.DefaultAmount;
import com.nongdam.backend.domain.recipe.entity.RecipeIngredient;
import lombok.Builder;
import lombok.Getter;

import java.math.BigDecimal;

/**
 * 재료 한 줄. 필드 이름은 프론트 계약(frontend/src/api/recipes.ts 의 RecipeIngredientResponse)과 같다.
 *
 *  - itemId      : products.product_code — 시세 예측 36종에만 있다. 프론트가 가격 매칭·아이콘·/prices 링크에 쓴다.
 *  - stapleName  : 공산품 단가표 항목 이름 — 조미료 등 고정가 재료에만 있다.
 *  - fixedCostKrw: 고정가 재료비(원). 단가가 입력되고 그램이 있을 때만. 시세 품목은 항상 null 이다
 *                  (그쪽은 프론트가 시계열로 계산한다).
 *  - amountGram  : 그램 그대로. 36종의 kg 환산(/1000)은 프론트 한 곳에서만 한다.
 *  - estimated   : 원문에 그램을 낼 분량이 없어 36종 기본 분량표(recipe_default_amounts)로 amountGram 을
 *                  채웠는가. 원문 표기가 있으면("약간") 그대로 두고, 없으면 기본값 표기("약간(3g)")를 넣는다.
 *  - unit        : "g" 또는 "ml" — 액체(단가표 기준 L)면 ml. 프론트가 숟가락·컵 표기를 이 단위로 바꿔 보인다.
 */
@Getter @Builder
public class RecipeIngredientResponse {
    private String itemId;
    private String label;
    private String section;
    private String amountText;
    private BigDecimal amountGram;
    private String unit;
    private boolean estimated;
    private int sortOrder;
    private Long stapleId;
    private String stapleName;
    private Integer fixedCostKrw;

    public static RecipeIngredientResponse from(RecipeIngredient ingredient) {
        return from(ingredient, null);
    }

    /**
     * @param fallback 이 재료의 기본 분량(없으면 null). 36종 품목은 recipe_default_amounts,
     *                 단가표 부재료는 staple_default_amounts 에서 온다. 어느 쪽을 줄지는
     *                 호출부가 정하고, 여기서는 그램이 없는 줄에만 쓴다.
     */
    public static RecipeIngredientResponse from(RecipeIngredient ingredient, DefaultAmount fallback) {
        boolean staple = ingredient.getStaple() != null;
        boolean estimated = fallback != null && ingredient.getAmountGram() == null;
        String amountText = ingredient.getAmountText();
        if (estimated && amountText == null) {
            amountText = fallback.getDefaultText();
        }
        BigDecimal effectiveGram = estimated ? fallback.getDefaultGram() : ingredient.getAmountGram();
        return builder()
                .itemId(ingredient.isTracked() ? ingredient.getProduct().getProductCode() : null)
                .label(ingredient.getLabel())
                .section(ingredient.getSection())
                .amountText(amountText)
                .amountGram(effectiveGram)
                .unit(ingredient.unit())
                .estimated(estimated)
                .sortOrder(ingredient.getSortOrder())
                .stapleId(staple ? ingredient.getStaple().getId() : null)
                .stapleName(staple ? ingredient.getStaple().getName() : null)
                .fixedCostKrw(ingredient.fixedCostKrw(effectiveGram))
                .build();
    }
}
