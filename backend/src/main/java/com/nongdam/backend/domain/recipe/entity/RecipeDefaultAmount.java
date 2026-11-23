package com.nongdam.backend.domain.recipe.entity;

import jakarta.persistence.*;
import lombok.*;

import java.math.BigDecimal;
import java.time.LocalDateTime;

/**
 * 분량 미표기 재료의 기본 분량 — recipe_default_amounts. 36종 품목마다 한 줄.
 *
 * 원문(뚝딱이형 블로그)은 참깨·대파 같은 고명이나 곁들임 채소의 양을 적지 않는 경우가 많아
 * recipe_ingredients.amount_gram 이 NULL 인 줄이 36종 2,496줄 중 364줄이다. 그 줄은 이 표의
 * 기본 분량으로 재료비를 계산하고 응답에 estimated = true 를 붙여 "추정"임을 알린다.
 *
 * 원본 줄은 건드리지 않고 읽을 때만 적용한다 — 값을 고치면 모든 레시피에 바로 반영되고,
 * 어느 줄이 원문 그대로인지도 남는다.
 */
@Entity
@Table(name = "recipe_default_amounts")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor
@Builder
public class RecipeDefaultAmount implements DefaultAmount {

    /** products.product_id — 품목이 곧 키다 */
    @Id
    @Column(name = "product_id")
    private Long productId;

    /** 기본 분량(그램). 고명이면 "약간" 수준(참깨 3g), 곁들임 채소면 ½개 정도로 잡았다. */
    @Column(nullable = false, precision = 8, scale = 2)
    private BigDecimal defaultGram;

    /** 정량 칸에 보여줄 표기 — "약간(3g)", "½개", "5장" */
    @Column(nullable = false, length = 30)
    private String defaultText;

    /** 값을 그렇게 잡은 근거 (한 개 무게 등) */
    @Column(length = 200)
    private String note;

    @Column(nullable = false, updatable = false)
    @Builder.Default
    private LocalDateTime createdAt = LocalDateTime.now();

    @Column(nullable = false)
    @Builder.Default
    private LocalDateTime updatedAt = LocalDateTime.now();
}
