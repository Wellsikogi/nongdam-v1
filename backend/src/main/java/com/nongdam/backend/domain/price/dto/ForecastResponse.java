package com.nongdam.backend.domain.price.dto;

import lombok.Builder;
import lombok.Getter;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.List;

@Getter
@Builder
public class ForecastResponse {

    private Long productId;
    private String productName;
    private BigDecimal todayPrice;
    private BigDecimal yesterdayPrice;
    private BigDecimal changePct;
    private String signal;
    private LocalDate minPriceDate;
    private BigDecimal minPrice;
    private LocalDate maxPriceDate;
    private BigDecimal maxPrice;
    private String reason;
    /** 예측 정확도(%) — accuracy.predictionAccuracyPercent 와 같은 값. 기존 필드라 이름을 유지한다. */
    private BigDecimal confidence;
    /** 예측을 낸 모델과 그 모델의 학습 기간. 재학습 전 모델이면 기간·갱신 시각이 null 이다. */
    private String modelVersion;
    private LocalDate trainingDataStartDate;
    private LocalDate trainingDataEndDate;
    private OffsetDateTime modelUpdatedAt;
    /** 정확도의 정의와 근거(검증 WAPE). 정확도가 없으면 null — 화면은 "산정 중". */
    private PredictionAccuracyResponse accuracy;
    private List<ForecastPointResponse> history;
    private List<ForecastPointResponse> forecast;
}

