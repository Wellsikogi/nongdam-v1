package com.nongdam.backend.domain.price.service;

import com.nongdam.backend.domain.price.dto.PredictionBatchItemRequest;
import com.nongdam.backend.domain.price.dto.PredictionBatchUpsertRequest;
import com.nongdam.backend.domain.price.dto.PredictionBatchUpsertResponse;
import com.nongdam.backend.domain.price.entity.Product;
import com.nongdam.backend.domain.price.entity.ProductPrediction;
import com.nongdam.backend.domain.price.repository.ProductPredictionRepository;
import com.nongdam.backend.domain.price.repository.ProductRepository;
import com.nongdam.backend.global.exception.ProductNotFoundException;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.util.StringUtils;

@Service
@RequiredArgsConstructor
public class PredictionImportService {

    private final ProductRepository productRepository;
    private final ProductPredictionRepository productPredictionRepository;

    @Transactional
    public PredictionBatchUpsertResponse upsert(PredictionBatchUpsertRequest request) {
        int inserted = 0;
        int updated = 0;

        for (PredictionBatchItemRequest item : request.items()) {
            Product product = productRepository.findByProductCode(item.productCode())
                    .orElseThrow(() -> new ProductNotFoundException(item.productCode()));
            String modelVersion = normalize(item.modelVersion());

            ProductPrediction existing = productPredictionRepository.findSnapshot(
                    item.productCode(), item.baseDate(), item.targetDate(), modelVersion
            ).orElse(null);

            if (existing == null) {
                productPredictionRepository.save(ProductPrediction.builder()
                        .product(product)
                        .baseDate(item.baseDate())
                        .targetDate(item.targetDate())
                        .predictedPrice(item.predictedPrice())
                        .signal(item.signal())
                        .confidence(item.confidence())
                        .reason(item.reason())
                        .modelVersion(modelVersion)
                        .sourceName(normalize(item.sourceName()))
                        .validationWapePercent(item.validationWapePercent())
                        .trainingDataStartDate(item.trainingDataStartDate())
                        .trainingDataEndDate(item.trainingDataEndDate())
                        .modelUpdatedAt(item.modelUpdatedAt())
                        .build());
                inserted++;
            } else {
                existing.updateSnapshot(
                        item.predictedPrice(),
                        item.signal(),
                        item.confidence(),
                        item.reason(),
                        normalize(item.sourceName())
                );
                existing.updateModelInfo(item.validationWapePercent(), item.trainingDataStartDate(),
                        item.trainingDataEndDate(), item.modelUpdatedAt());
                updated++;
            }
        }

        return new PredictionBatchUpsertResponse(inserted, updated, request.items().size());
    }

    private String normalize(String value) {
        return StringUtils.hasText(value) ? value.trim() : null;
    }
}

