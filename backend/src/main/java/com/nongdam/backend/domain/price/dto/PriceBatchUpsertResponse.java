package com.nongdam.backend.domain.price.dto;

public record PriceBatchUpsertResponse(
        int insertedCount,
        int updatedCount,
        int totalCount
) {
}
