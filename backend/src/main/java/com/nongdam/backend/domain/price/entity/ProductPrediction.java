package com.nongdam.backend.domain.price.entity;

import jakarta.persistence.*;
import lombok.*;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.time.ZoneId;

@Entity
@Table(name = "product_predictions", uniqueConstraints = @UniqueConstraint(
        name = "uq_product_predictions_snapshot",
        columnNames = {"product_id", "base_date", "target_date", "model_version"}))
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor
@Builder
public class ProductPrediction {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "prediction_id")
    private Long id;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "product_id", nullable = false)
    private Product product;

    @Column(nullable = false)
    private LocalDate baseDate;

    @Column(nullable = false)
    private LocalDate targetDate;

    @Column(nullable = false, precision = 12, scale = 2)
    private BigDecimal predictedPrice;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 20)
    private PredictionSignal signal;

    /**
     * 예측 정확도(%) — 품목별 `max(0, 100 - 검증 WAPE)`. 통계적 신뢰확률이 아니다
     * (catboost_price_forecaster/output.md). 재학습 전 모델로 낸 예측은 NULL 이다.
     */
    @Column(precision = 5, scale = 2)
    private BigDecimal confidence;

    /** confidence 의 근거인 품목별 검증 WAPE(%) */
    @Column(precision = 6, scale = 2)
    private BigDecimal validationWapePercent;

    /** 이 예측을 낸 모델이 학습한 타깃 날짜 범위와 재학습 완료 시각 — 모델 버전마다 같다 */
    private LocalDate trainingDataStartDate;

    private LocalDate trainingDataEndDate;

    private OffsetDateTime modelUpdatedAt;

    @Column(columnDefinition = "TEXT")
    private String reason;

    @Column(length = 100)
    private String modelVersion;

    @Column(length = 100)
    private String sourceName;

    @Column(nullable = false, updatable = false)
    @Builder.Default
    private LocalDateTime createdAt = LocalDateTime.now();

    private static final ZoneId KST = ZoneId.of("Asia/Seoul");

    /**
     * 재학습 완료 시각을 한국시간 오프셋(+09:00)으로. DB(TIMESTAMPTZ)에서 읽으면 UTC 로 오므로
     * 그대로 내보내면 규격(output.md 의 "2026-09-23T14:30:00+09:00")과 표기가 달라진다.
     */
    public OffsetDateTime getModelUpdatedAtKst() {
        return modelUpdatedAt == null ? null : modelUpdatedAt.atZoneSameInstant(KST).toOffsetDateTime();
    }

    public void updateSnapshot(BigDecimal predictedPrice, PredictionSignal signal,
                               BigDecimal confidence, String reason, String sourceName) {
        this.predictedPrice = predictedPrice;
        this.signal = signal;
        this.confidence = confidence;
        this.reason = reason;
        this.sourceName = sourceName;
    }

    /** 정확도 근거와 학습 기간. 같은 스냅숏을 다시 받으면 값이 비어 있어도 그대로 덮는다(재학습 전 모델). */
    public void updateModelInfo(BigDecimal validationWapePercent, LocalDate trainingDataStartDate,
                                LocalDate trainingDataEndDate, OffsetDateTime modelUpdatedAt) {
        this.validationWapePercent = validationWapePercent;
        this.trainingDataStartDate = trainingDataStartDate;
        this.trainingDataEndDate = trainingDataEndDate;
        this.modelUpdatedAt = modelUpdatedAt;
    }
}

