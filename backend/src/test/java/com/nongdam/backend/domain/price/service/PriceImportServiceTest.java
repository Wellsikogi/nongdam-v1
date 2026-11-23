package com.nongdam.backend.domain.price.service;

import com.nongdam.backend.domain.price.dto.PriceBatchItemRequest;
import com.nongdam.backend.domain.price.dto.PriceBatchUpsertRequest;
import com.nongdam.backend.domain.price.entity.MarketType;
import com.nongdam.backend.domain.price.entity.Product;
import com.nongdam.backend.domain.price.entity.ProductPrice;
import com.nongdam.backend.domain.price.repository.ProductPriceRepository;
import com.nongdam.backend.domain.price.repository.ProductRepository;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

@ExtendWith(MockitoExtension.class)
class PriceImportServiceTest {

    @Mock
    private ProductRepository productRepository;

    @Mock
    private ProductPriceRepository productPriceRepository;

    @InjectMocks
    private PriceImportService priceImportService;

    @Test
    void oneKgUnitIsCanonicalizedBeforeSaving() {
        Product product = Product.builder()
                .id(1L)
                .productCode("onion_01")
                .name("양파")
                .unit("1kg")
                .build();
        given(productRepository.findByProductCode("onion_01")).willReturn(Optional.of(product));
        given(productPriceRepository.findSnapshot(
                "onion_01", MarketType.RETAIL, "서울", LocalDate.of(2026, 9, 9), "1kg", "상품"))
                .willReturn(Optional.empty());

        PriceBatchItemRequest item = priceItem(" 1 KG ");
        var result = priceImportService.upsert(new PriceBatchUpsertRequest(List.of(item)));

        assertThat(result.insertedCount()).isEqualTo(1);
        ArgumentCaptor<ProductPrice> captor = ArgumentCaptor.forClass(ProductPrice.class);
        verify(productPriceRepository).save(captor.capture());
        assertThat(captor.getValue().getPrice()).isEqualByComparingTo("2500");
        assertThat(captor.getValue().getUnit()).isEqualTo("1kg");
    }

    @Test
    void nonKgUnitIsRejectedBeforeProductLookup() {
        PriceBatchItemRequest item = new PriceBatchItemRequest(
                "onion_01", MarketType.RETAIL, "서울", LocalDate.of(2026, 9, 9),
                new BigDecimal("2500"), "100g", "상품", "KAMIS", null);

        assertThatThrownBy(() -> priceImportService.upsert(new PriceBatchUpsertRequest(List.of(item))))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessage("가격 단위는 1kg만 허용됩니다.");
        verify(productRepository, never()).findByProductCode(any());
    }

    private PriceBatchItemRequest priceItem(String unit) {
        return new PriceBatchItemRequest(
                "onion_01", MarketType.RETAIL, "서울", LocalDate.of(2026, 9, 9),
                new BigDecimal("2500"), unit, "상품", "KAMIS", null);
    }
}
