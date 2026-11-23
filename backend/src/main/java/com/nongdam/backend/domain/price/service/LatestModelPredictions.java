package com.nongdam.backend.domain.price.service;

import com.nongdam.backend.domain.price.entity.ProductPrediction;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;

/**
 * 같은 기준일에 여러 모델의 예측이 쌓여 있으면 가장 최신 모델의 것만 남긴다.
 *
 * <p>유니크 키가 (품목, 기준일, 대상일, model_version) 이라 모델을 바꿔 다시 적재하면 두 모델의 결과가
 * 나란히 남는다. 실제로 운영 DB 에 catboost-20260917-v1 결과 161건이 catboost-20260923-v1 과 같은
 * 기준일로 남아, 23품목의 D+1~D+7 이 14건(날짜별 2개)으로 나오고 대표 행이 옛 모델로 잡힌 품목은
 * 정확도가 null 로 보였다. 옛 결과를 지우지 않고(재적재·감사에 필요하다) 읽을 때 고른다.
 *
 * <p>"최신 모델" 은 재학습 완료 시각(model_updated_at)이 가장 늦은 모델이다. 재학습 전 모델은 이 값이
 * 없으므로 뒤로 밀린다. 그래도 가를 수 없으면 나중에 적재된 쪽(created_at), 마지막으로 id 를 본다.
 * 모델 버전 이름을 설정에 적어 두지 않는다 — 재학습할 때마다 백엔드 설정을 바꿔야 해서다.
 */
final class LatestModelPredictions {

    private static final Comparator<ProductPrediction> NEWEST_LAST = Comparator
            .comparing(ProductPrediction::getModelUpdatedAt,
                    Comparator.nullsFirst(Comparator.comparing(OffsetDateTime::toInstant)))
            .thenComparing(ProductPrediction::getCreatedAt, Comparator.nullsFirst(Comparator.<LocalDateTime>naturalOrder()))
            .thenComparing(ProductPrediction::getId, Comparator.nullsFirst(Comparator.<Long>naturalOrder()));

    private LatestModelPredictions() {
    }

    /** 기준일마다 최신 모델의 행만 남긴다. 입력 순서는 유지한다. */
    static List<ProductPrediction> of(List<ProductPrediction> predictions) {
        Map<LocalDate, String> chosen = new LinkedHashMap<>();
        Map<LocalDate, ProductPrediction> newest = new LinkedHashMap<>();
        for (ProductPrediction prediction : predictions) {
            newest.merge(prediction.getBaseDate(), prediction,
                    (a, b) -> NEWEST_LAST.compare(a, b) >= 0 ? a : b);
        }
        newest.forEach((baseDate, prediction) -> chosen.put(baseDate, prediction.getModelVersion()));
        return predictions.stream()
                .filter(p -> Objects.equals(p.getModelVersion(), chosen.get(p.getBaseDate())))
                .toList();
    }
}
