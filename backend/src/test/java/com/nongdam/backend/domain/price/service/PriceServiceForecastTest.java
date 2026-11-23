package com.nongdam.backend.domain.price.service;

import com.nongdam.backend.domain.price.dto.ForecastPointResponse;
import com.nongdam.backend.domain.price.dto.ForecastResponse;
import com.nongdam.backend.domain.price.dto.PredictionResponse;
import com.nongdam.backend.domain.price.entity.MarketType;
import com.nongdam.backend.domain.price.entity.PredictionSignal;
import com.nongdam.backend.domain.price.entity.Product;
import com.nongdam.backend.domain.price.entity.ProductPrediction;
import com.nongdam.backend.domain.price.repository.ProductPredictionRepository;
import com.nongdam.backend.domain.price.repository.ProductPriceRepository;
import com.nongdam.backend.domain.price.repository.ProductRepository;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.stream.IntStream;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.BDDMockito.given;

/**
 * 같은 기준일에 옛 모델(catboost-20260917-v1) 결과가 남아 있어도 최신 모델 것만 내보내는가.
 * 운영에서 23품목의 D+1~D+7 이 14건으로 나오고 콩·녹두 정확도가 null 로 보였던 상황을 재현한다.
 */
@ExtendWith(MockitoExtension.class)
class PriceServiceForecastTest {

    private static final LocalDate BASE = LocalDate.now().minusDays(1);
    private static final String OLD = "catboost-20260917-v1";
    private static final String NEW = "catboost-20260923-v1";

    @Mock
    private ProductRepository productRepository;

    @Mock
    private ProductPriceRepository productPriceRepository;

    @Mock
    private ProductPredictionRepository productPredictionRepository;

    @InjectMocks
    private PriceService priceService;

    private final Product beans = Product.builder().id(19L).productCode("beans").name("콩").unit("1kg").build();

    @Test
    void 같은_기준일에_두_모델이_섞여도_최신_모델의_7건만_낸다() {
        // 옛 모델이 나중에 다시 적재돼도(created_at 이 더 늦어도) 재학습 시각이 있는 새 모델이 이긴다
        List<ProductPrediction> mixed = interleave(
                rows(OLD, null, null, LocalDateTime.now(), "5000"),
                rows(NEW, new BigDecimal("99.33"), OffsetDateTime.parse("2026-09-23T12:35:08+09:00"),
                        LocalDateTime.now().minusHours(1), "5100"));
        given(productPredictionRepository
                .findFirstByProductIdAndTargetDateGreaterThanEqualOrderByTargetDateDescBaseDateDesc(eq(19L), any()))
                .willReturn(Optional.of(mixed.getLast()));
        given(productPredictionRepository.findByProductIdAndBaseDateAndTargetDateBetweenOrderByTargetDateAsc(
                19L, BASE, BASE.plusDays(1), BASE.plusDays(7))).willReturn(mixed);
        given(productPriceRepository.findByProductIdAndRegionNameAndMarketTypeAndPriceDateBetweenOrderByPriceDateAsc(
                anyLong(), anyString(), any(), any(), any())).willReturn(List.of());
        given(productPriceRepository.findFirstByProductIdAndRegionNameAndMarketTypeAndPriceDateLessThanEqualOrderByPriceDateDesc(
                anyLong(), anyString(), any(), any())).willReturn(Optional.empty());

        ForecastResponse response = priceService.getForecast(19L, null, MarketType.RETAIL);

        assertThat(response.getForecast()).hasSize(7);
        assertThat(response.getForecast()).extracting(ForecastPointResponse::getDate)
                .doesNotHaveDuplicates();
        assertThat(response.getForecast()).extracting(ForecastPointResponse::getPrice)
                .allSatisfy(price -> assertThat(price).isEqualByComparingTo("5100"));
        assertThat(response.getModelVersion()).isEqualTo(NEW);
        assertThat(response.getConfidence()).isEqualByComparingTo("99.33");
        assertThat(response.getAccuracy()).isNotNull();
    }

    @Test
    void 예측_목록도_기준일마다_최신_모델만_낸다() {
        List<ProductPrediction> mixed = interleave(
                rows(OLD, null, null, LocalDateTime.now().minusDays(1), "5000"),
                rows(NEW, new BigDecimal("99.33"), OffsetDateTime.parse("2026-09-23T12:35:08+09:00"),
                        LocalDateTime.now(), "5100"));
        given(productRepository.existsById(19L)).willReturn(true);
        given(productPredictionRepository.findByProductIdAndBaseDateAndTargetDateBetweenOrderByTargetDateAsc(
                19L, BASE, BASE.plusDays(1), BASE.plusDays(7))).willReturn(mixed);

        List<PredictionResponse> response = priceService.getPredictions(19L, BASE, null, null);

        assertThat(response).hasSize(7).extracting(PredictionResponse::getModelVersion).containsOnly(NEW);
    }

    @Test
    void 두_모델_모두_재학습_시각이_없으면_나중에_적재된_모델을_고른다() {
        List<ProductPrediction> mixed = interleave(
                rows(OLD, null, null, LocalDateTime.now().minusDays(2), "5000"),
                rows("catboost-20260918-v1", null, null, LocalDateTime.now(), "5200"));

        assertThat(LatestModelPredictions.of(mixed)).hasSize(7)
                .extracting(ProductPrediction::getModelVersion).containsOnly("catboost-20260918-v1");
    }

    @Test
    void 모델이_하나뿐이면_그대로_둔다() {
        List<ProductPrediction> single = rows(NEW, new BigDecimal("99.33"),
                OffsetDateTime.parse("2026-09-23T12:35:08+09:00"), LocalDateTime.now(), "5100");

        assertThat(LatestModelPredictions.of(single)).containsExactlyElementsOf(single);
    }

    private List<ProductPrediction> rows(String model, BigDecimal confidence, OffsetDateTime updatedAt,
                                         LocalDateTime createdAt, String price) {
        return IntStream.rangeClosed(1, 7).mapToObj(h -> ProductPrediction.builder()
                .product(beans).baseDate(BASE).targetDate(BASE.plusDays(h))
                .predictedPrice(new BigDecimal(price)).signal(PredictionSignal.STABLE)
                .confidence(confidence).modelVersion(model).modelUpdatedAt(updatedAt)
                .createdAt(createdAt).build()).toList();
    }

    /** 리포지토리처럼 대상일 순으로 두 모델이 번갈아 나오게 한다 */
    private static List<ProductPrediction> interleave(List<ProductPrediction> a, List<ProductPrediction> b) {
        List<ProductPrediction> out = new ArrayList<>();
        for (int i = 0; i < a.size(); i++) {
            out.add(a.get(i));
            out.add(b.get(i));
        }
        return out;
    }
}
