package com.nongdam.backend.domain.price.dto;

import com.nongdam.backend.domain.price.entity.PredictionSignal;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.OffsetDateTime;

public record PredictionBatchItemRequest(
        @NotBlank(message = "productCode는 필수입니다.")
        String productCode,

        @NotNull(message = "baseDate는 필수입니다.")
        LocalDate baseDate,

        @NotNull(message = "targetDate는 필수입니다.")
        LocalDate targetDate,

        @NotNull(message = "predictedPrice는 필수입니다.")
        @DecimalMin(value = "0.0", inclusive = true, message = "predictedPrice는 0 이상이어야 합니다.")
        BigDecimal predictedPrice,

        @NotNull(message = "signal은 필수입니다.")
        PredictionSignal signal,

        /** 예측 정확도(%) = max(0, 100 - validationWapePercent). 신뢰확률이 아니다. */
        @Min(value = 0, message = "confidence는 0 이상이어야 합니다.")
        @Max(value = 100, message = "confidence는 100 이하여야 합니다.")
        BigDecimal confidence,

        String reason,

        String modelVersion,

        String sourceName,

        /* 아래 네 값은 재학습된 모델(catboost-20260923-v1~)만 보낸다. 옛 모델 예측은 모두 null. */

        @DecimalMin(value = "0.0", inclusive = true, message = "validationWapePercent는 0 이상이어야 합니다.")
        BigDecimal validationWapePercent,

        LocalDate trainingDataStartDate,

        LocalDate trainingDataEndDate,

        OffsetDateTime modelUpdatedAt
) {
    public PredictionBatchItemRequest {
        if (baseDate != null && targetDate != null && targetDate.isBefore(baseDate)) {
            throw new IllegalArgumentException("targetDate는 baseDate보다 빠를 수 없습니다.");
        }
        if (trainingDataStartDate != null && trainingDataEndDate != null
                && trainingDataEndDate.isBefore(trainingDataStartDate)) {
            throw new IllegalArgumentException("trainingDataEndDate는 trainingDataStartDate보다 빠를 수 없습니다.");
        }
    }
}

