package com.nongdam.backend.domain.recipe.repository;

import com.nongdam.backend.domain.recipe.entity.RecipeDefaultAmount;
import org.springframework.data.jpa.repository.JpaRepository;

/** 36종 기본 분량표 — 40줄 남짓이라 응답을 만들 때 통째로 읽어 품목 id 로 찾는다 */
public interface RecipeDefaultAmountRepository extends JpaRepository<RecipeDefaultAmount, Long> {
}
