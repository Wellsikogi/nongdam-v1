package com.nongdam.backend.domain.recipe.entity;

import jakarta.persistence.*;
import lombok.*;

import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.util.Arrays;
import java.util.List;

/**
 * 공산품 단가표 — staple_items. 시세를 예측하는 36종 밖의 재료(조미료·계란·두부 등)에
 * 붙는 고정가다. 관리자가 1kg 또는 1L 당 단가를 손으로 넣는다.
 *
 * 분량 환산은 단순 규칙(1숟가락 = 15g = 15ml, 1티스푼 = 5, 종이컵 = 180)이라 밀도표가 없다.
 * priceBasis(KG/L)는 관리자가 단가를 어느 단위로 생각했는지를 남기는 정보이고, 계산은
 * 어느 쪽이든 (그램 또는 ml) / 1000 × 단가 다.
 */
@Entity
@Table(name = "staple_items")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor
@Builder
public class StapleItem {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "staple_id")
    private Long id;

    /** 대표 이름 — 화면에 보이는 이름이자 매핑의 기준 */
    @Column(nullable = false, unique = true, length = 50)
    private String name;

    /** 레시피 원문의 다른 표기, 쉼표 구분 ("간장, 양조간장"). 이 이름들도 이 항목으로 묶인다. */
    @Column(length = 500)
    private String aliases;

    /** 'KG' 또는 'L' — 단가를 어느 단위로 적었는가 */
    @Column(nullable = false, length = 2)
    @Builder.Default
    private String priceBasis = "KG";

    /** 1kg(또는 1L) 당 원. null 이면 미입력이라 재료비에 안 들어간다. 물처럼 공짜면 0. */
    private Integer pricePerBasis;

    /** '1개'로 적힌 재료(계란 55g, 두부 1모 300g)의 개당 무게. 숟가락·컵은 공통 규칙이라 여기 없다. */
    @Column(precision = 8, scale = 2)
    private BigDecimal gramsPerPiece;

    @Column(nullable = false, updatable = false)
    @Builder.Default
    private LocalDateTime createdAt = LocalDateTime.now();

    @Column(nullable = false)
    @Builder.Default
    private LocalDateTime updatedAt = LocalDateTime.now();

    /** 단가가 들어와 재료비에 쓸 수 있는가 */
    public boolean isPriced() {
        return pricePerBasis != null;
    }

    /** 매핑에 쓰는 이름 목록 — 대표 이름 + 별칭, 공백을 뺀 형태 */
    public List<String> matchKeys() {
        java.util.ArrayList<String> keys = new java.util.ArrayList<>();
        keys.add(normalize(name));
        if (aliases != null) {
            Arrays.stream(aliases.split("[,，]"))
                    .map(StapleItem::normalize)
                    .filter(s -> !s.isEmpty())
                    .forEach(keys::add);
        }
        return keys;
    }

    /** 원문 재료명 비교용 — 공백만 뺀다. "멸치 액젓" 과 "멸치액젓" 은 같은 것이다. */
    public static String normalize(String text) {
        return text == null ? "" : text.replaceAll("\\s+", "");
    }

    public void update(String name, String aliases, String priceBasis, Integer pricePerBasis, BigDecimal gramsPerPiece) {
        this.name = name;
        this.aliases = aliases;
        this.priceBasis = priceBasis;
        this.pricePerBasis = pricePerBasis;
        this.gramsPerPiece = gramsPerPiece;
        this.updatedAt = LocalDateTime.now();
    }
}
