package com.nongdam.backend.domain.price.repository;

import com.nongdam.backend.domain.price.entity.ProductPrediction;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.time.LocalDate;
import java.util.List;
import java.util.Optional;

public interface ProductPredictionRepository extends JpaRepository<ProductPrediction, Long> {

    @Query("""
            select pp from ProductPrediction pp
            where pp.product.productCode = :productCode
              and pp.baseDate = :baseDate
              and pp.targetDate = :targetDate
              and ((:modelVersion is null and pp.modelVersion is null) or pp.modelVersion = :modelVersion)
            """)
    Optional<ProductPrediction> findSnapshot(
            @Param("productCode") String productCode,
            @Param("baseDate") LocalDate baseDate,
            @Param("targetDate") LocalDate targetDate,
            @Param("modelVersion") String modelVersion);

    List<ProductPrediction> findByProductIdAndBaseDateAndTargetDateBetweenOrderByTargetDateAsc(
            Long productId, LocalDate baseDate, LocalDate from, LocalDate to);

    List<ProductPrediction> findByProductIdAndTargetDateBetweenOrderByTargetDateAsc(
            Long productId, LocalDate from, LocalDate to);

    Optional<ProductPrediction> findFirstByProductIdOrderByTargetDateDescBaseDateDesc(Long productId);

    /**
     * 아직 지나지 않은 예측 중 가장 나중 것.
     *
     * <p>{@link #findFirstByProductIdOrderByTargetDateDescBaseDateDesc} 는 얼마나 오래된
     * 예측인지 보지 않아서, 파이프라인이 멈추면 몇 주 전 예측을 계속 내보낸다. 실제로
     * 추론이 53일 동안 실패하는 사이 화면에 8월 1~7일 예측이 9월 말까지 걸려 있었다.
     * 대상일이 오늘 이후인 것만 골라 그런 일이 다시 생기지 않게 한다.
     */
    Optional<ProductPrediction> findFirstByProductIdAndTargetDateGreaterThanEqualOrderByTargetDateDescBaseDateDesc(
            Long productId, LocalDate targetDate);
}

