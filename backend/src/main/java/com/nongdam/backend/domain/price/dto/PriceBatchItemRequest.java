package com.nongdam.backend.domain.price.dto;

import com.nongdam.backend.domain.price.entity.MarketType;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalDateTime;

public record PriceBatchItemRequest(
        @NotBlank(message = "productCode는 필수입니다.")
        String productCode,

        @NotNull(message = "marketType은 필수입니다.")
        MarketType marketType,

        @NotBlank(message = "regionName은 필수입니다.")
        String regionName,

        @NotNull(message = "priceDate는 필수입니다.")
        LocalDate priceDate,

        @NotNull(message = "price는 필수입니다.")
        @DecimalMin(value = "0.0", inclusive = true, message = "price는 0 이상이어야 합니다.")
        // price는 데이터 파이프라인에서 이미 1kg 기준으로 정규화된 금액입니다.
        BigDecimal price,

        @NotBlank(message = "unit은 필수입니다.")
        @Pattern(regexp = "(?i)^\\s*1\\s*kg\\s*$", message = "unit은 1kg만 허용됩니다.")
        String unit,

        String grade,

        @NotBlank(message = "sourceName은 필수입니다.")
        String sourceName,

        LocalDateTime collectedAt
) {
}
