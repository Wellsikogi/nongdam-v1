package com.nongdam.backend.domain.price.dto;

import com.nongdam.backend.domain.price.entity.Product;
import lombok.Builder;
import lombok.Getter;

@Getter
@Builder
public class ProductResponse {

    private Long productId;
    private String productCode;
    private String name;
    private String unit;
    private String grade;
    private String imageUrl;

    public static ProductResponse from(Product product) {
        return ProductResponse.builder()
                .productId(product.getId())
                .productCode(product.getProductCode())
                .name(product.getName())
                .unit(product.getUnit())
                .grade(product.getGrade())
                .imageUrl(product.getImageUrl())
                .build();
    }
}
