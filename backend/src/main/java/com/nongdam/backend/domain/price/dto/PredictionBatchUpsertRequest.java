package com.nongdam.backend.domain.price.dto;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotEmpty;

import java.util.List;

public record PredictionBatchUpsertRequest(
        @NotEmpty(message = "적재할 예측 데이터가 없습니다.")
        List<@Valid PredictionBatchItemRequest> items
) {
}

