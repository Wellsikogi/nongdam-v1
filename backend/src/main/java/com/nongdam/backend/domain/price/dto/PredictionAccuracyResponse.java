package com.nongdam.backend.domain.price.dto;

import com.nongdam.backend.domain.price.entity.ProductPrediction;

import java.math.BigDecimal;

/**
 * 예측 정확도의 정의와 근거 — catboost_price_forecaster/output.md 의 {@code accuracy} 객체와 같은 모양.
 *
 * <p>화면 표기는 "예측 정확도" 다. {@code predictionAccuracyPercent = max(0, 100 - validationWapePercent)}
 * 이고, 학습 시 품목별 시간 순서 검증 데이터의 WAPE 에서 나온다. 통계적 신뢰확률이나 예측구간 포함
 * 확률이 아니므로 "95.8% 확률로 맞는다" 로 설명하면 안 된다.
 *
 * <p>metric·basis 는 AI 규격이 정한 상수라 DB 에 두지 않는다. 계산식이 바뀌면 AI 가 새 모델 버전과
 * 함께 규격을 올리고, 그때 이 값도 바꾼다.
 */
public record PredictionAccuracyResponse(
        String metric,
        String basis,
        BigDecimal validationWapePercent,
        BigDecimal predictionAccuracyPercent
) {
    public static final String METRIC = "ONE_MINUS_WAPE";
    public static final String BASIS = "TRAIN_VALIDATION";

    /** 재학습 전 모델로 낸 예측은 정확도가 없다 — null 을 돌려주고, 화면은 "산정 중" 으로 보인다. */
    public static PredictionAccuracyResponse from(ProductPrediction prediction) {
        if (prediction.getConfidence() == null && prediction.getValidationWapePercent() == null) {
            return null;
        }
        return new PredictionAccuracyResponse(
                METRIC, BASIS, prediction.getValidationWapePercent(), prediction.getConfidence());
    }
}
