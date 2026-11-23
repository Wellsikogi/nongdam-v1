package com.nongdam.backend.domain.recipe.repository;

import com.nongdam.backend.domain.recipe.entity.StapleDefaultAmount;
import org.springframework.data.jpa.repository.JpaRepository;

/** 부재료 기본 분량표 — 110줄 남짓이라 응답을 만들 때 통째로 읽어 단가표 id 로 찾는다 */
public interface StapleDefaultAmountRepository extends JpaRepository<StapleDefaultAmount, Long> {
}
