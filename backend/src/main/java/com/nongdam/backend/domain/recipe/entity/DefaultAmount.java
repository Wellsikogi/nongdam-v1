package com.nongdam.backend.domain.recipe.entity;

import java.math.BigDecimal;

/**
 * 원문에 분량이 없는 재료에 쓰는 기본 분량.
 *
 * <p>가격 추적 36종은 {@link RecipeDefaultAmount}, 단가표 부재료는
 * {@link StapleDefaultAmount} 가 들고 있다. 응답을 만들 때 어느 쪽이든 같은 방식으로
 * 읽으면 되므로 그 두 가지를 이 계약으로 묶는다.
 */
public interface DefaultAmount {
    BigDecimal getDefaultGram();

    /** 정량 칸에 보여줄 표기 — "약간(3g)", "1숟가락", "1개" */
    String getDefaultText();
}
