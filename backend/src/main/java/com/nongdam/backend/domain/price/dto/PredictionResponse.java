package com.nongdam.backend.domain.price.dto;

import com.nongdam.backend.domain.price.entity.ProductPrediction;
import lombok.Builder;
import lombok.Getter;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.OffsetDateTime;

@Getter
@Builder
public class PredictionResponse {

    private Long predictionId;
    private Long productId;
    private String productCode;
    private String productName;
    private LocalDate baseDate;
    private LocalDate targetDate;
    private BigDecimal predictedPrice;
    private String signal;
    private BigDecimal confidence;
    private String reason;
    private String modelVersion;
    private String sourceName;
    private LocalDate trainingDataStartDate;
    private LocalDate trainingDataEndDate;
    private OffsetDateTime modelUpdatedAt;
    private PredictionAccuracyResponse accuracy;

    public static PredictionResponse from(ProductPrediction prediction) {
        return PredictionResponse.builder()
                .predictionId(prediction.getId())
                .productId(prediction.getProduct().getId())
                .productCode(prediction.getProduct().getProductCode())
                .productName(prediction.getProduct().getName())
                .baseDate(prediction.getBaseDate())
                .targetDate(prediction.getTargetDate())
                .predictedPrice(prediction.getPredictedPrice())
                .signal(prediction.getSignal().name())
                .confidence(prediction.getConfidence())
                .reason(prediction.getReason())
                .modelVersion(prediction.getModelVersion())
                .sourceName(prediction.getSourceName())
                .trainingDataStartDate(prediction.getTrainingDataStartDate())
                .trainingDataEndDate(prediction.getTrainingDataEndDate())
                .modelUpdatedAt(prediction.getModelUpdatedAtKst())
                .accuracy(PredictionAccuracyResponse.from(prediction))
                .build();
    }
}

