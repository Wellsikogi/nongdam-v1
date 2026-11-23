package com.nongdam.backend.domain.recipe.dto;

import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Getter;
import lombok.NoArgsConstructor;

import java.math.BigDecimal;

/**
 * 단가표 항목 만들기/고치기 — 전체 값을 한 번에 보낸다(PUT 성격).
 * 검수 화면의 PATCH 와 달리 필드가 다섯 개뿐이라 부분 수정 규칙을 둘 이유가 없다.
 * pricePerBasis · gramsPerPiece 는 null 이면 "미입력"이다.
 */
@Getter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class StapleItemRequest {
    @NotBlank(message = "이름은 비울 수 없습니다.")
    @Size(max = 50, message = "이름은 50자 이하여야 합니다.")
    private String name;

    @Size(max = 500, message = "별칭은 500자 이하여야 합니다.")
    private String aliases;

    @NotBlank
    @Pattern(regexp = "KG|L", message = "단가 기준은 KG 또는 L 이어야 합니다.")
    private String priceBasis;

    @Min(value = 0, message = "단가는 0 이상이어야 합니다.")
    private Integer pricePerBasis;

    @DecimalMin(value = "0.01", message = "개당 무게는 0 보다 커야 합니다.")
    private BigDecimal gramsPerPiece;
}
