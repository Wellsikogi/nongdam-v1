package com.nongdam.backend.domain.price.dto;

import com.nongdam.backend.domain.price.entity.ProductPrice;
import lombok.Builder;
import lombok.Getter;

import java.math.BigDecimal;
import java.time.LocalDate;

@Getter
@Builder
public class PriceResponse {

    private Long priceId;
    private Long productId;
    private String productName;
    private String marketType;
    private String regionName;
    private LocalDate priceDate;
    /** 서비스 가격 Projection은 항상 1kg 기준 금액입니다. */
    private BigDecimal price;
    private String unit;
    private String grade;
    private String sourceName;

    public static PriceResponse from(ProductPrice productPrice) {
        return PriceResponse.builder()
                .priceId(productPrice.getId())
                .productId(productPrice.getProduct().getId())
                .productName(productPrice.getProduct().getName())
                .marketType(productPrice.getMarketType().name())
                .regionName(productPrice.getRegionName())
                .priceDate(productPrice.getPriceDate())
                .price(productPrice.getPrice())
                .unit(productPrice.getUnit())
                .grade(productPrice.getGrade())
                .sourceName(productPrice.getSourceName())
                .build();
    }
}
