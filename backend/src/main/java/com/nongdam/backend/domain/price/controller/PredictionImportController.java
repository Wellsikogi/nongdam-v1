package com.nongdam.backend.domain.price.controller;

import com.nongdam.backend.domain.price.dto.PredictionBatchUpsertRequest;
import com.nongdam.backend.domain.price.dto.PredictionBatchUpsertResponse;
import com.nongdam.backend.domain.price.service.PredictionImportService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/internal/products/predictions")
@RequiredArgsConstructor
public class PredictionImportController {

    private final PredictionImportService predictionImportService;

    /**
     * AI 파이프라인이 검증한 서비스용 예측 결과를 적재한다.
     * 공개 API가 아니며 관리자 JWT가 있는 요청만 허용한다.
     */
    @PostMapping("/batch")
    public ResponseEntity<PredictionBatchUpsertResponse> upsert(
            @Valid @RequestBody PredictionBatchUpsertRequest request) {
        return ResponseEntity.ok(predictionImportService.upsert(request));
    }
}

