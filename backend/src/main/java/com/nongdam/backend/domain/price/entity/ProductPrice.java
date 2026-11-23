package com.nongdam.backend.domain.price.entity;

import jakarta.persistence.*;
import lombok.*;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalDateTime;

@Entity
@Table(name = "product_prices", uniqueConstraints = @UniqueConstraint(
        name = "uq_product_prices_snapshot",
        columnNames = {"product_id", "market_type", "region_name", "price_date", "unit", "grade"}))
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor
@Builder
public class ProductPrice {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "product_price_id")
    private Long id;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "product_id", nullable = false)
    private Product product;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 20)
    private MarketType marketType;

    @Column(nullable = false, length = 100)
    private String regionName;

    @Column(nullable = false)
    private LocalDate priceDate;

    @Column(nullable = false, precision = 12, scale = 2)
    private BigDecimal price;

    @Column(nullable = false, length = 50)
    private String unit;

    @Column(length = 50)
    private String grade;

    @Column(nullable = false, length = 100)
    private String sourceName;

    @Column(nullable = false)
    @Builder.Default
    private LocalDateTime collectedAt = LocalDateTime.now();

    public void updateSnapshot(BigDecimal price, String sourceName, LocalDateTime collectedAt) {
        this.price = price;
        this.sourceName = sourceName;
        this.collectedAt = collectedAt == null ? LocalDateTime.now() : collectedAt;
    }
}
