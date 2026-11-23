package com.nongdam.backend.domain.recipe.entity;

import com.nongdam.backend.domain.price.entity.Product;
import jakarta.persistence.*;
import lombok.*;

import java.math.BigDecimal;
import java.math.RoundingMode;

/**
 * 레시피 재료 — recipe_ingredients. 원문의 재료를 조미료까지 전부 담는다.
 *
 * 가격은 두 갈래다.
 *  - product 가 있는 재료(시세를 예측하는 36종): 프론트가 product_prices 시계열로 재료비를 낸다.
 *  - staple 이 있는 재료(공산품): 관리자가 넣은 고정 단가 × 그램으로 여기서 fixedCostKrw 를 낸다.
 *  - 둘 다 없는 재료: 이름과 분량만 보인다.
 * 한 재료가 둘 다일 수는 없다(V12 의 CHECK).
 *
 * (recipe_id, product_id) 가 UNIQUE 다 — 프론트가 재료를 품목 코드로 키잡기 때문에
 * 한 레시피에 같은 품목은 한 줄이어야 하고, 시드가 중복을 합쳐서 넣는다.
 * (recipe_id, sort_order) 도 UNIQUE 다 — 한 레시피 안에서 순서는 유일하다.
 */
@Entity
@Table(name = "recipe_ingredients")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor
@Builder
public class RecipeIngredient {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "recipe_ingredient_id")
    private Long id;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "recipe_id", nullable = false)
    private Recipe recipe;

    /** 시세 예측 36종일 때만. 조미료 등은 null 이다. */
    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "product_id")
    private Product product;

    /** 공산품 단가표 항목. 시드가 이름·별칭으로 붙이고, 관리자가 '다시 매핑'으로 보충한다. */
    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "staple_id")
    private StapleItem staple;

    /** 화면에 보이는 이름 — products.name 이 '마늘'이어도 레시피는 '깐마늘'로 부른다. */
    @Column(nullable = false, length = 100)
    private String label;

    /** 원문의 소제목([닭발 삶기] [계란찜] …). 재료가 묶여 있는 글에서만 값이 있다. */
    @Column(length = 50)
    private String section;

    /** 원문 표기 ("1/2통 (500g)"). 화면의 "정량" 열이 그대로 보여준다. */
    @Column(length = 100)
    private String amountText;

    /**
     * 그램(액체는 ml — 1숟가락 = 15g = 15ml 규칙이라 같은 값이다). 원문에 분량이 없거나
     * 환산할 수 없는 재료는 NULL 이다 (0 은 "모름"과 구분이 안 된다).
     * NUMERIC(8,2) 라 BigDecimal 이어야 validate 를 통과한다.
     * 36종의 kg 환산은 프론트(api/recipes.ts)가 한 곳에서만 한다 — 여기서는 그램 그대로 내려준다.
     */
    @Column(precision = 8, scale = 2)
    private BigDecimal amountGram;

    /** 시드에서는 "시세 예측 품목인가"(= product != null)로 채운다. */
    @Column(nullable = false)
    @Builder.Default
    private boolean isMain = true;

    /** 원문에 적힌 순서(줄 번호). 카드가 앞의 네 개만 칩으로 보여줘서 순서가 화면에 드러난다. */
    @Column(nullable = false)
    @Builder.Default
    private int sortOrder = 0;

    /** 시세 예측 품목인가 — 응답의 itemId 유무와 같다 */
    public boolean isTracked() {
        return product != null;
    }

    /**
     * 고정가 재료비(원). 단가표에 붙어 있고, 단가가 입력돼 있고, 그램이 있을 때만 값이 있다.
     * (그램 또는 ml) / 1000 × 1kg(1L) 단가. 반올림해 정수 원으로.
     */
    /**
     * 분량의 단위 — 액체면 "ml", 아니면 "g". 액체 여부는 단가표 항목의 단가 기준(L)에서 온다.
     * 36종 농산물과 단가표에 없는 재료는 g 다. 화면이 "1 숟가락" 같은 표기를 15ml / 15g 로 바꿔 보일 때 쓴다.
     */
    public String unit() {
        return staple != null && "L".equals(staple.getPriceBasis()) ? "ml" : "g";
    }

    public Integer fixedCostKrw() {
        return fixedCostKrw(amountGram);
    }

    /**
     * 원문에 분량이 없어 기본 분량표로 채운 줄의 재료비.
     *
     * <p>{@link #fixedCostKrw()} 는 원본 그램만 보므로, 분량 미표기 줄은 늘 null 이 된다.
     * 응답을 만들 때는 기본 분량이 들어간 값으로 계산해야 재료비에 들어간다. 36종은
     * 프론트가 시세로 따로 계산해서 이 문제가 드러나지 않았고, 부재료에서만 나온다.
     *
     * @param effectiveGram 실제로 쓸 그램 — 원본이 있으면 원본, 없으면 기본 분량
     */
    public Integer fixedCostKrw(BigDecimal effectiveGram) {
        if (staple == null || !staple.isPriced() || effectiveGram == null) {
            return null;
        }
        return effectiveGram.multiply(BigDecimal.valueOf(staple.getPricePerBasis()))
                .divide(BigDecimal.valueOf(1000), 0, RoundingMode.HALF_UP)
                .intValue();
    }

    /** '다시 매핑'이 붙여 준다 */
    public void attachStaple(StapleItem staple) {
        this.staple = staple;
    }
}
