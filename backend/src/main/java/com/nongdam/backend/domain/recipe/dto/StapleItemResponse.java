package com.nongdam.backend.domain.recipe.dto;

import com.nongdam.backend.domain.recipe.entity.StapleItem;
import lombok.Builder;
import lombok.Getter;

import java.math.BigDecimal;

/** 공산품 단가표 한 줄 + 이 항목에 붙은 레시피 재료 줄 수(usageCount) */
@Getter @Builder
public class StapleItemResponse {
    private Long stapleId;
    private String name;
    private String aliases;
    /** 'KG' | 'L' */
    private String priceBasis;
    /** 1kg(1L) 당 원. null 이면 미입력 */
    private Integer pricePerBasis;
    private BigDecimal gramsPerPiece;
    private long usageCount;

    public static StapleItemResponse from(StapleItem item, long usageCount) {
        return builder()
                .stapleId(item.getId())
                .name(item.getName())
                .aliases(item.getAliases())
                .priceBasis(item.getPriceBasis())
                .pricePerBasis(item.getPricePerBasis())
                .gramsPerPiece(item.getGramsPerPiece())
                .usageCount(usageCount)
                .build();
    }
}
