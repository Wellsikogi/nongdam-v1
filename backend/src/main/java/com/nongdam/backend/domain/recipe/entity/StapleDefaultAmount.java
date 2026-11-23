package com.nongdam.backend.domain.recipe.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Getter;
import lombok.NoArgsConstructor;

import java.math.BigDecimal;
import java.time.LocalDateTime;

/**
 * 분량 미표기 부재료의 기본 분량 — staple_default_amounts. 단가표 항목마다 한 줄.
 *
 * <p>원문(뚝딱이형 블로그)은 후추·식용유처럼 늘 쓰는 조미료의 양을 거의 적지 않는다.
 * 그런 줄은 recipe_ingredients.amount_gram 이 NULL 이라 재료비에서 통째로 빠졌다 —
 * 단가표에 붙은 7,897줄 중 1,484줄이 그랬다.
 *
 * <p>{@link RecipeDefaultAmount} 가 36종 품목에 하는 일을 부재료 쪽에서 한다. 원본 줄은
 * 건드리지 않고 읽을 때만 적용하며, 응답에 estimated = true 를 붙여 "추정"임을 알린다.
 *
 * <p>분량의 단위(g/ml)는 이 표가 아니라 단가표 항목의 기준에서 나온다
 * ({@link RecipeIngredient#unit()}). 식용유는 L 기준이라 15 가 15ml 로 보인다.
 */
@Entity
@Table(name = "staple_default_amounts")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor
@Builder
public class StapleDefaultAmount implements DefaultAmount {
    /** staple_items.staple_id — 단가표 항목이 곧 키다 */
    @Id
    @Column(name = "staple_id")
    private Long stapleId;

    /** 기본 분량. 뿌리는 조미료면 1~3g, 숟가락으로 넣는 것은 15, 개수가 있는 것은 한 개 무게. */
    @Column(nullable = false, precision = 8, scale = 2)
    private BigDecimal defaultGram;

    /** 정량 칸에 보여줄 표기 — "약간(1g)", "1숟가락", "1개" */
    @Column(nullable = false, length = 30)
    private String defaultText;

    /** 값을 그렇게 잡은 근거 (piece / sw / spoon / 약간) */
    @Column(length = 200)
    private String note;

    @Column(nullable = false, updatable = false)
    @Builder.Default
    private LocalDateTime createdAt = LocalDateTime.now();

    @Column(nullable = false)
    @Builder.Default
    private LocalDateTime updatedAt = LocalDateTime.now();
}
