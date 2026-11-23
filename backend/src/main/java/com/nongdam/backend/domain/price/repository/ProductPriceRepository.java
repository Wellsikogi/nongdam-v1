package com.nongdam.backend.domain.price.repository;

import com.nongdam.backend.domain.price.entity.MarketType;
import com.nongdam.backend.domain.price.entity.ProductPrice;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.time.LocalDate;
import java.util.List;
import java.util.Optional;

public interface ProductPriceRepository extends JpaRepository<ProductPrice, Long> {

    List<ProductPrice> findByProductIdAndPriceDateBetweenOrderByPriceDateAsc(
            Long productId, LocalDate from, LocalDate to);

    List<ProductPrice> findByProductIdAndRegionNameAndMarketTypeAndPriceDateBetweenOrderByPriceDateAsc(
            Long productId, String regionName, MarketType marketType,
            LocalDate from, LocalDate to);

    Optional<ProductPrice> findFirstByProductIdAndRegionNameAndMarketTypeAndPriceDateLessThanEqualOrderByPriceDateDesc(
            Long productId, String regionName, MarketType marketType, LocalDate priceDate);

    Optional<ProductPrice> findFirstByProductIdAndRegionNameAndMarketTypeAndPriceDateLessThanOrderByPriceDateDesc(
            Long productId, String regionName, MarketType marketType, LocalDate priceDate);

    /**
     * 이 날짜보다 뒤의 가격이 이미 있는지. 과거 데이터를 뒤늦게 채워 넣는
     * 백필(backfill) 적재에서 "오늘 가격이 올랐다" 알림이 나가는 것을 막는 데 쓴다.
     */
    boolean existsByProductIdAndRegionNameAndMarketTypeAndPriceDateGreaterThan(
            Long productId, String regionName, MarketType marketType, LocalDate priceDate);

    @Query("""
            select pp from ProductPrice pp
            where pp.product.productCode = :productCode
              and pp.marketType = :marketType
              and pp.regionName = :regionName
              and pp.priceDate = :priceDate
              and pp.unit = :unit
              and ((:grade is null and pp.grade is null) or pp.grade = :grade)
            """)
    Optional<ProductPrice> findSnapshot(
            @Param("productCode") String productCode,
            @Param("marketType") MarketType marketType,
            @Param("regionName") String regionName,
            @Param("priceDate") LocalDate priceDate,
            @Param("unit") String unit,
            @Param("grade") String grade);
}
