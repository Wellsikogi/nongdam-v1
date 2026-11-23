package com.nongdam.backend.domain.price.service;

import com.nongdam.backend.domain.favorite.repository.FavoriteProductRepository;
import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.notification.entity.NotificationKind;
import com.nongdam.backend.domain.notification.service.NotificationService;
import com.nongdam.backend.domain.price.dto.PriceBatchItemRequest;
import com.nongdam.backend.domain.price.dto.PriceBatchUpsertRequest;
import com.nongdam.backend.domain.price.dto.PriceBatchUpsertResponse;
import com.nongdam.backend.domain.price.entity.MarketType;
import com.nongdam.backend.domain.price.entity.Product;
import com.nongdam.backend.domain.price.entity.ProductPrice;
import com.nongdam.backend.domain.price.entity.PriceUnit;
import com.nongdam.backend.domain.price.repository.ProductPriceRepository;
import com.nongdam.backend.domain.price.repository.ProductRepository;
import com.nongdam.backend.global.exception.ProductNotFoundException;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDateTime;
import java.util.List;

@Service
@RequiredArgsConstructor
public class PriceImportService {

    /**
     * 관심 품목 가격 알림 임계치 — 전일 대비 ±10%.
     * 정보구조도 2.3.6 "가격 변동 알림 신청 토글 (±10% 도달 시 발송)" 기준이다.
     */
    private static final BigDecimal ALERT_THRESHOLD_PCT = BigDecimal.valueOf(10);

    /**
     * 알림은 소매가에만 건다. 화면이 소매가를 보여주고 있어
     * (frontend/src/api/prices.ts 가 marketType=RETAIL 로 조회한다),
     * 도매가까지 알리면 같은 품목으로 하루 두 번 알림이 간다.
     */
    private static final MarketType ALERT_MARKET_TYPE = MarketType.RETAIL;

    private final ProductRepository productRepository;
    private final ProductPriceRepository productPriceRepository;
    private final FavoriteProductRepository favoriteProductRepository;
    private final NotificationService notificationService;

    @Transactional
    public PriceBatchUpsertResponse upsert(PriceBatchUpsertRequest request) {
        int inserted = 0;
        int updated = 0;

        for (PriceBatchItemRequest item : request.items()) {
            String normalizedUnit = PriceUnit.normalize(item.unit());
            Product product = productRepository.findByProductCode(item.productCode())
                    .orElseThrow(() -> new ProductNotFoundException(item.productCode()));

            ProductPrice existing = productPriceRepository.findSnapshot(
                    item.productCode(),
                    item.marketType(),
                    item.regionName(),
                    item.priceDate(),
                    normalizedUnit,
                    item.grade()
            ).orElse(null);

            LocalDateTime collectedAt = item.collectedAt() == null
                    ? LocalDateTime.now()
                    : item.collectedAt();

            if (existing == null) {
                productPriceRepository.save(ProductPrice.builder()
                        .product(product)
                        .marketType(item.marketType())
                        .regionName(item.regionName())
                        .priceDate(item.priceDate())
                        .price(item.price())
                        .unit(normalizedUnit)
                        .grade(item.grade())
                        .sourceName(item.sourceName())
                        .collectedAt(collectedAt)
                        .build());
                inserted++;
                // 재적재(update)에서는 알리지 않는다 — 같은 날 배치를 두 번 돌리면
                // 같은 알림이 두 번 가기 때문이다.
                notifyFavoriteMembersIfSignificant(product, item);
            } else {
                existing.updateSnapshot(item.price(), item.sourceName(), collectedAt);
                updated++;
            }
        }

        return new PriceBatchUpsertResponse(inserted, updated, request.items().size());
    }

    /**
     * 전일 대비 ±10% 이상 움직였으면 이 품목을 관심 등록한 회원들에게 알린다.
     *
     * 보내지 않는 경우:
     * <ul>
     *   <li>소매가가 아닐 때 — 도매가까지 알리면 하루 두 번 간다</li>
     *   <li>이 날짜보다 뒤의 가격이 이미 있을 때 — 과거 데이터를 뒤늦게 채우는
     *       백필 적재라 "오늘 올랐다"가 거짓이 된다</li>
     *   <li>비교할 이전 가격이 없거나 0일 때 — 변동률을 계산할 수 없다</li>
     * </ul>
     */
    private void notifyFavoriteMembersIfSignificant(Product product, PriceBatchItemRequest item) {
        if (item.marketType() != ALERT_MARKET_TYPE) return;

        if (productPriceRepository.existsByProductIdAndRegionNameAndMarketTypeAndPriceDateGreaterThan(
                product.getId(), item.regionName(), item.marketType(), item.priceDate())) {
            return;
        }

        BigDecimal previousPrice = productPriceRepository
                .findFirstByProductIdAndRegionNameAndMarketTypeAndPriceDateLessThanOrderByPriceDateDesc(
                        product.getId(), item.regionName(), item.marketType(), item.priceDate())
                .map(ProductPrice::getPrice)
                .orElse(null);
        if (previousPrice == null || previousPrice.signum() <= 0) return;

        BigDecimal changePct = item.price().subtract(previousPrice)
                .multiply(BigDecimal.valueOf(100))
                .divide(previousPrice, 1, RoundingMode.HALF_UP);
        if (changePct.abs().compareTo(ALERT_THRESHOLD_PCT) < 0) return;

        boolean rising = changePct.signum() > 0;
        String message = rising
                ? "가격이 " + changePct.abs().toPlainString() + "% 올랐어요"
                : "가격이 " + changePct.abs().toPlainString() + "% 내렸어요. 지금이 살 때!";
        String link = "/prices/" + product.getProductCode();

        List<Member> members = favoriteProductRepository.findNotifiableMembersByProductId(product.getId());
        for (Member member : members) {
            notificationService.notify(member,
                    rising ? NotificationKind.PRICE_UP : NotificationKind.PRICE_DOWN,
                    product.getName(), message, link);
        }
    }
}
