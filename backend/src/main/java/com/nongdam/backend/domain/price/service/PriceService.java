package com.nongdam.backend.domain.price.service;

import com.nongdam.backend.domain.price.dto.PriceResponse;
import com.nongdam.backend.domain.price.dto.ProductResponse;
import com.nongdam.backend.domain.price.dto.ForecastPointResponse;
import com.nongdam.backend.domain.price.dto.ForecastResponse;
import com.nongdam.backend.domain.price.dto.PredictionAccuracyResponse;
import com.nongdam.backend.domain.price.dto.PredictionResponse;
import com.nongdam.backend.domain.price.entity.MarketType;
import com.nongdam.backend.domain.price.entity.ProductPrediction;
import com.nongdam.backend.domain.price.repository.ProductPriceRepository;
import com.nongdam.backend.domain.price.repository.ProductPredictionRepository;
import com.nongdam.backend.domain.price.repository.ProductRepository;
import com.nongdam.backend.global.exception.ProductNotFoundException;
import com.nongdam.backend.global.exception.PredictionNotFoundException;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.util.StringUtils;

import java.time.LocalDate;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.Comparator;
import java.util.List;

@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class PriceService {

    /**
     * 지역을 지정하지 않았을 때 쓸 기본 지역.
     *
     * <p>데이터 파이프라인이 넣는 가격은 주산지 생산량으로 가중평균한 전국
     * 대표값이지 특정 도시 가격이 아니다(docs/price/PRICE_DATA_CONTRACT.md).
     * 예전 기본값이던 "서울"로 조회하면 파이프라인 가격이 하나도 잡히지 않아
     * 과거 그래프와 오늘 가격이 통째로 비어 보인다.
     */
    private static final String DEFAULT_REGION_NAME = "전국";

    private final ProductRepository productRepository;
    private final ProductPriceRepository productPriceRepository;
    private final ProductPredictionRepository productPredictionRepository;

    public List<ProductResponse> getProducts() {
        return productRepository.findAllByIsActiveTrueOrderByNameAsc()
                .stream()
                .map(ProductResponse::from)
                .toList();
    }

    public List<PriceResponse> getPrices(Long productId, String regionName,
                                         MarketType marketType, LocalDate from, LocalDate to) {
        if (!productRepository.existsById(productId)) {
            throw new ProductNotFoundException(productId);
        }

        LocalDate end = to == null ? LocalDate.now() : to;
        LocalDate start = from == null ? end.minusDays(30) : from;
        if (start.isAfter(end)) {
            throw new IllegalArgumentException("from 날짜는 to 날짜보다 늦을 수 없습니다.");
        }

        List<com.nongdam.backend.domain.price.entity.ProductPrice> prices;
        if (StringUtils.hasText(regionName) && marketType != null) {
            prices = productPriceRepository
                    .findByProductIdAndRegionNameAndMarketTypeAndPriceDateBetweenOrderByPriceDateAsc(
                            productId, regionName, marketType, start, end);
        } else if (!StringUtils.hasText(regionName) && marketType == null) {
            prices = productPriceRepository
                    .findByProductIdAndPriceDateBetweenOrderByPriceDateAsc(productId, start, end);
        } else {
            throw new IllegalArgumentException("regionName과 marketType은 함께 지정해야 합니다.");
        }

        return prices.stream().map(PriceResponse::from).toList();
    }

    public List<PredictionResponse> getPredictions(Long productId, LocalDate baseDate,
                                                    LocalDate from, LocalDate to) {
        if (!productRepository.existsById(productId)) {
            throw new ProductNotFoundException(productId);
        }

        if (from != null && to != null && from.isAfter(to)) {
            throw new IllegalArgumentException("from 날짜는 to 날짜보다 늦을 수 없습니다.");
        }

        List<ProductPrediction> predictions;
        if (baseDate != null) {
            LocalDate start = from == null ? baseDate.plusDays(1) : from;
            LocalDate end = to == null ? baseDate.plusDays(7) : to;
            predictions = productPredictionRepository
                    .findByProductIdAndBaseDateAndTargetDateBetweenOrderByTargetDateAsc(
                            productId, baseDate, start, end);
        } else {
            LocalDate start = from == null ? LocalDate.now() : from;
            LocalDate end = to == null ? start.plusDays(7) : to;
            predictions = productPredictionRepository
                    .findByProductIdAndTargetDateBetweenOrderByTargetDateAsc(productId, start, end);
        }

        // 같은 기준일에 옛 모델 결과가 남아 있어도 최신 모델 것만 낸다(LatestModelPredictions)
        return LatestModelPredictions.of(predictions).stream().map(PredictionResponse::from).toList();
    }

    public ForecastResponse getForecast(Long productId, String regionName, MarketType marketType) {
        // 지나간 예측은 내보내지 않는다. 대상일을 안 보면 파이프라인이 멈춘 동안
        // 몇 주 전 예측이 그대로 화면에 걸린다(실제로 8월 예측이 9월 말까지 걸려 있었다).
        LocalDate baseDate = productPredictionRepository
                .findFirstByProductIdAndTargetDateGreaterThanEqualOrderByTargetDateDescBaseDateDesc(
                        productId, LocalDate.now())
                .orElseThrow(() -> new PredictionNotFoundException(productId))
                .getBaseDate();
        // 같은 기준일에 여러 모델 결과가 있으면 최신 모델 것만 쓴다. 섞으면 날짜마다 점이 두 개가 되고,
        // 정확도·사유를 옛 모델(정확도 null) 행에서 읽게 된다.
        List<ProductPrediction> predictions = LatestModelPredictions.of(productPredictionRepository
                .findByProductIdAndBaseDateAndTargetDateBetweenOrderByTargetDateAsc(
                        productId, baseDate, baseDate.plusDays(1), baseDate.plusDays(7)));
        if (predictions.isEmpty()) {
            throw new PredictionNotFoundException(productId);
        }
        // 대표 행(신호·사유·정확도)은 예전처럼 가장 먼 대상일(D+7) 행이다
        ProductPrediction latest = predictions.getLast();
        String resolvedRegion = StringUtils.hasText(regionName) ? regionName : DEFAULT_REGION_NAME;
        MarketType resolvedMarketType = marketType == null ? MarketType.RETAIL : marketType;

        List<ForecastPointResponse> history = productPriceRepository
                .findByProductIdAndRegionNameAndMarketTypeAndPriceDateBetweenOrderByPriceDateAsc(
                        productId, resolvedRegion, resolvedMarketType,
                        baseDate.minusDays(7), baseDate)
                .stream()
                .map(price -> ForecastPointResponse.actual(price.getPriceDate(), price.getPrice()))
                .toList();

        List<ForecastPointResponse> forecast = predictions
                .stream()
                .map(prediction -> ForecastPointResponse.prediction(
                        prediction.getTargetDate(), prediction.getPredictedPrice()))
                .toList();

        var today = productPriceRepository
                .findFirstByProductIdAndRegionNameAndMarketTypeAndPriceDateLessThanEqualOrderByPriceDateDesc(
                        productId, resolvedRegion, resolvedMarketType, baseDate);
        var yesterday = today.flatMap(price -> productPriceRepository
                .findFirstByProductIdAndRegionNameAndMarketTypeAndPriceDateLessThanOrderByPriceDateDesc(
                        productId, resolvedRegion, resolvedMarketType, price.getPriceDate()));

        BigDecimal changePct = today.isPresent() && yesterday.isPresent()
                && yesterday.get().getPrice().compareTo(BigDecimal.ZERO) > 0
                ? today.get().getPrice().subtract(yesterday.get().getPrice())
                .multiply(BigDecimal.valueOf(100))
                .divide(yesterday.get().getPrice(), 2, RoundingMode.HALF_UP)
                : null;

        List<ForecastPointResponse> allPoints = new java.util.ArrayList<>();
        allPoints.addAll(history);
        allPoints.addAll(forecast);
        ForecastPointResponse min = allPoints.stream()
                .min(Comparator.comparing(ForecastPointResponse::getPrice)).orElse(null);
        ForecastPointResponse max = allPoints.stream()
                .max(Comparator.comparing(ForecastPointResponse::getPrice)).orElse(null);

        return ForecastResponse.builder()
                .productId(latest.getProduct().getId())
                .productName(latest.getProduct().getName())
                .todayPrice(today.map(price -> price.getPrice()).orElse(null))
                .yesterdayPrice(yesterday.map(price -> price.getPrice()).orElse(null))
                .changePct(changePct)
                .signal(latest.getSignal().name())
                .minPriceDate(min == null ? null : min.getDate())
                .minPrice(min == null ? null : min.getPrice())
                .maxPriceDate(max == null ? null : max.getDate())
                .maxPrice(max == null ? null : max.getPrice())
                .reason(latest.getReason())
                .confidence(latest.getConfidence())
                .modelVersion(latest.getModelVersion())
                .trainingDataStartDate(latest.getTrainingDataStartDate())
                .trainingDataEndDate(latest.getTrainingDataEndDate())
                .modelUpdatedAt(latest.getModelUpdatedAtKst())
                .accuracy(PredictionAccuracyResponse.from(latest))
                .history(history)
                .forecast(forecast)
                .build();
    }
}
