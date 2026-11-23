package com.nongdam.backend.domain.price.service;

import com.nongdam.backend.domain.price.dto.PredictionAccuracyResponse;
import com.nongdam.backend.domain.price.dto.PredictionBatchItemRequest;
import com.nongdam.backend.domain.price.dto.PredictionBatchUpsertRequest;
import com.nongdam.backend.domain.price.entity.PredictionSignal;
import com.nongdam.backend.domain.price.entity.Product;
import com.nongdam.backend.domain.price.entity.ProductPrediction;
import com.nongdam.backend.domain.price.repository.ProductPredictionRepository;
import com.nongdam.backend.domain.price.repository.ProductRepository;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.verify;

/**
 * 예측 적재 — catboost_price_forecaster/output.md 의 정확도·학습 기간 규격.
 */
@ExtendWith(MockitoExtension.class)
class PredictionImportServiceTest {

    private static final LocalDate BASE = LocalDate.of(2026, 9, 22);
    private static final LocalDate TARGET = LocalDate.of(2026, 9, 23);
    private static final String MODEL = "catboost-20260923-v1";
    private static final OffsetDateTime UPDATED_AT = OffsetDateTime.parse("2026-09-23T12:35:08+09:00");

    @Mock
    private ProductRepository productRepository;

    @Mock
    private ProductPredictionRepository productPredictionRepository;

    @InjectMocks
    private PredictionImportService predictionImportService;

    private final Product ginger = Product.builder().id(27L).productCode("ginger").name("생강").unit("1kg").build();

    @Test
    void 새_예측은_정확도_근거와_학습_기간을_함께_저장한다() {
        given(productRepository.findByProductCode("ginger")).willReturn(Optional.of(ginger));
        given(productPredictionRepository.findSnapshot("ginger", BASE, TARGET, MODEL)).willReturn(Optional.empty());

        var result = predictionImportService.upsert(new PredictionBatchUpsertRequest(List.of(
                item(new BigDecimal("97.82"), new BigDecimal("2.18"),
                        LocalDate.of(2023, 8, 3), LocalDate.of(2026, 8, 31), UPDATED_AT))));

        assertThat(result.inserted()).isEqualTo(1);
        ArgumentCaptor<ProductPrediction> captor = ArgumentCaptor.forClass(ProductPrediction.class);
        verify(productPredictionRepository).save(captor.capture());
        ProductPrediction saved = captor.getValue();
        assertThat(saved.getConfidence()).isEqualByComparingTo("97.82");
        assertThat(saved.getValidationWapePercent()).isEqualByComparingTo("2.18");
        assertThat(saved.getTrainingDataStartDate()).isEqualTo(LocalDate.of(2023, 8, 3));
        assertThat(saved.getTrainingDataEndDate()).isEqualTo(LocalDate.of(2026, 8, 31));
        assertThat(saved.getModelUpdatedAt()).isEqualTo(UPDATED_AT);

        PredictionAccuracyResponse accuracy = PredictionAccuracyResponse.from(saved);
        assertThat(accuracy.metric()).isEqualTo("ONE_MINUS_WAPE");
        assertThat(accuracy.basis()).isEqualTo("TRAIN_VALIDATION");
        assertThat(accuracy.predictionAccuracyPercent()).isEqualByComparingTo("97.82");
        assertThat(accuracy.validationWapePercent()).isEqualByComparingTo("2.18");
    }

    @Test
    void 같은_스냅숏을_다시_받으면_정확도_근거도_덮어쓴다() {
        ProductPrediction existing = ProductPrediction.builder()
                .product(ginger).baseDate(BASE).targetDate(TARGET)
                .predictedPrice(new BigDecimal("9000")).signal(PredictionSignal.UP)
                .modelVersion(MODEL).build();
        given(productRepository.findByProductCode("ginger")).willReturn(Optional.of(ginger));
        given(productPredictionRepository.findSnapshot("ginger", BASE, TARGET, MODEL)).willReturn(Optional.of(existing));

        var result = predictionImportService.upsert(new PredictionBatchUpsertRequest(List.of(
                item(new BigDecimal("97.82"), new BigDecimal("2.18"),
                        LocalDate.of(2023, 8, 3), LocalDate.of(2026, 8, 31), UPDATED_AT))));

        assertThat(result.updated()).isEqualTo(1);
        assertThat(existing.getValidationWapePercent()).isEqualByComparingTo("2.18");
        assertThat(existing.getTrainingDataEndDate()).isEqualTo(LocalDate.of(2026, 8, 31));
        assertThat(existing.getModelUpdatedAt()).isEqualTo(UPDATED_AT);
    }

    @Test
    void 갱신_시각은_DB가_UTC로_돌려줘도_한국시간으로_내보낸다() {
        ProductPrediction fromDb = ProductPrediction.builder()
                .product(ginger).baseDate(BASE).targetDate(TARGET)
                .predictedPrice(new BigDecimal("9000")).signal(PredictionSignal.UP)
                .modelUpdatedAt(OffsetDateTime.parse("2026-09-23T03:35:08Z")).build();

        assertThat(fromDb.getModelUpdatedAtKst().toString()).isEqualTo("2026-09-23T12:35:08+09:00");
    }

    @Test
    void 재학습_전_모델의_예측은_정확도가_없고_응답도_null이다() {
        given(productRepository.findByProductCode("ginger")).willReturn(Optional.of(ginger));
        given(productPredictionRepository.findSnapshot("ginger", BASE, TARGET, MODEL)).willReturn(Optional.empty());

        predictionImportService.upsert(new PredictionBatchUpsertRequest(List.of(item(null, null, null, null, null))));

        ArgumentCaptor<ProductPrediction> captor = ArgumentCaptor.forClass(ProductPrediction.class);
        verify(productPredictionRepository).save(captor.capture());
        assertThat(captor.getValue().getConfidence()).isNull();
        assertThat(PredictionAccuracyResponse.from(captor.getValue())).isNull();
    }

    @Test
    void 학습_기간이_뒤집히면_거부한다() {
        assertThatThrownBy(() -> item(new BigDecimal("97.82"), new BigDecimal("2.18"),
                LocalDate.of(2026, 8, 31), LocalDate.of(2023, 8, 3), UPDATED_AT))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("trainingDataEndDate");
    }

    private PredictionBatchItemRequest item(BigDecimal confidence, BigDecimal wape, LocalDate start,
                                            LocalDate end, OffsetDateTime updatedAt) {
        return new PredictionBatchItemRequest(
                "ginger", BASE, TARGET, new BigDecimal("9100"), PredictionSignal.UP,
                confidence, "단기적으로 …", MODEL, "catboost", wape, start, end, updatedAt);
    }
}
