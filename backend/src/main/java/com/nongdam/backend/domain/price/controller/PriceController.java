package com.nongdam.backend.domain.price.controller;

import com.nongdam.backend.domain.price.dto.PriceResponse;
import com.nongdam.backend.domain.price.dto.ProductResponse;
import com.nongdam.backend.domain.price.entity.MarketType;
import com.nongdam.backend.domain.price.service.PriceService;
import lombok.RequiredArgsConstructor;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

import java.time.LocalDate;
import java.util.List;

@RestController
@RequestMapping("/api/v1/products")
@RequiredArgsConstructor
public class PriceController {

    private final PriceService priceService;

    @GetMapping
    public ResponseEntity<List<ProductResponse>> getProducts() {
        return ResponseEntity.ok(priceService.getProducts());
    }

    @GetMapping("/{productId}/prices")
    public ResponseEntity<List<PriceResponse>> getPrices(
            @PathVariable Long productId,
            @RequestParam(required = false) String regionName,
            @RequestParam(required = false) MarketType marketType,
            @RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate from,
            @RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate to) {
        return ResponseEntity.ok(priceService.getPrices(productId, regionName, marketType, from, to));
    }

    @GetMapping("/{productId}/predictions")
    public ResponseEntity<List<com.nongdam.backend.domain.price.dto.PredictionResponse>> getPredictions(
            @PathVariable Long productId,
            @RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate baseDate,
            @RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate from,
            @RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate to) {
        return ResponseEntity.ok(priceService.getPredictions(productId, baseDate, from, to));
    }

    /**
     * 지역·시장 기본값은 여기서 박지 않고 서비스가 정한다.
     *
     * <p>예전에는 여기에 {@code defaultValue = "서울"} 이 있어서 서비스의 기본 지역이
     * 닿지 않는 죽은 코드였다. 파이프라인이 넣는 가격은 전국 대표값이라, 지역을
     * 생략하고 부르면 과거 그래프와 오늘 가격이 통째로 비어 보였다.
     */
    @GetMapping("/{productId}/forecast")
    public ResponseEntity<com.nongdam.backend.domain.price.dto.ForecastResponse> getForecast(
            @PathVariable Long productId,
            @RequestParam(required = false) String regionName,
            @RequestParam(required = false) MarketType marketType) {
        return ResponseEntity.ok(priceService.getForecast(productId, regionName, marketType));
    }
}
