package com.nongdam.backend.domain.favorite.dto;

import com.nongdam.backend.domain.favorite.entity.FavoriteProduct;
import lombok.Builder;
import lombok.Getter;

import java.time.LocalDateTime;

@Getter
@Builder
public class FavoriteProductResponse {
    private Long favoriteProductId;
    private Long productId;
    private String productCode;
    private String name;
    private LocalDateTime createdAt;

    public static FavoriteProductResponse from(FavoriteProduct favorite) {
        return builder()
                .favoriteProductId(favorite.getId())
                .productId(favorite.getProduct().getId())
                .productCode(favorite.getProduct().getProductCode())
                .name(favorite.getProduct().getName())
                .createdAt(favorite.getCreatedAt())
                .build();
    }
}
