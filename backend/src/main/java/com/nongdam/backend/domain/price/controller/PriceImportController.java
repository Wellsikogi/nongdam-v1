package com.nongdam.backend.domain.price.controller;

import com.nongdam.backend.domain.price.dto.PriceBatchUpsertRequest;
import com.nongdam.backend.domain.price.dto.PriceBatchUpsertResponse;
import com.nongdam.backend.domain.price.service.PriceImportService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1/internal/products/prices")
@RequiredArgsConstructor
public class PriceImportController {

    private final PriceImportService priceImportService;

    /**
     * 데이터 파이프라인이 검증한 서비스용 가격 Projection을 적재한다.
     * 공개 API가 아니며 관리자 JWT가 있는 요청만 허용한다.
     */
    @PostMapping("/batch")
    public ResponseEntity<PriceBatchUpsertResponse> upsert(
            @Valid @RequestBody PriceBatchUpsertRequest request) {
        return ResponseEntity.ok(priceImportService.upsert(request));
    }
}
