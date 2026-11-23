package com.nongdam.backend.domain.recipe.repository;

import com.nongdam.backend.domain.recipe.entity.Recipe;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface RecipeRepository extends JpaRepository<Recipe, Long> {
    /** 목록은 노출 중인 것만. 정렬은 서비스가 Pageable 에 실어 준다. */
    Page<Recipe> findAllByIsActiveTrue(Pageable pageable);

    /**
     * 이 품목이 들어간 노출 레시피 — 품목 상세의 연계 레시피 캐러셀(기획서 IA 2.3.5).
     * 정렬을 쿼리 안에 박아 둔 이유: 서비스의 기본 정렬(좋아요 → 원 글 최신 → id)과
     * 같게 하되, NULLS LAST 를 Pageable 의 Sort 로 넘기면 JPQL 변환이 공급자마다 달라서다.
     */
    @Query(value = """
            select r from Recipe r
            where r.isActive = true
              and exists (select 1 from RecipeIngredient i
                          where i.recipe = r and i.product.productCode = :productCode)
            order by r.likeCount desc, r.sourceDate desc nulls last, r.id desc
            """,
            countQuery = """
            select count(r) from Recipe r
            where r.isActive = true
              and exists (select 1 from RecipeIngredient i
                          where i.recipe = r and i.product.productCode = :productCode)
            """)
    Page<Recipe> findActiveByProductCode(@Param("productCode") String productCode, Pageable pageable);

    /**
     * 관리자 검수 목록 — 숨긴 것까지 전부 보이고, 필터로 좁힌다.
     *   ALL          전체
     *   NEEDS_REVIEW 검수 메모가 있거나 영상이 없는 것
     *   NO_VIDEO     영상이 없는 것
     *   INACTIVE     숨긴 것
     * q 는 소문자 %검색어% (없으면 빈 문자열). 순서는 id(= 원 글 번호 순)라 검수하며 위치를 잃지 않는다.
     */
    @Query(value = """
            select r from Recipe r
            where (:filter = 'ALL'
               or (:filter = 'NEEDS_REVIEW' and (r.reviewNote is not null or r.youtubeVideoId is null))
               or (:filter = 'NO_VIDEO' and r.youtubeVideoId is null)
               or (:filter = 'INACTIVE' and r.isActive = false))
              and (:q = '' or lower(r.title) like :q)
            order by r.id asc
            """,
            countQuery = """
            select count(r) from Recipe r
            where (:filter = 'ALL'
               or (:filter = 'NEEDS_REVIEW' and (r.reviewNote is not null or r.youtubeVideoId is null))
               or (:filter = 'NO_VIDEO' and r.youtubeVideoId is null)
               or (:filter = 'INACTIVE' and r.isActive = false))
              and (:q = '' or lower(r.title) like :q)
            """)
    Page<Recipe> findForAdmin(@Param("filter") String filter, @Param("q") String q, Pageable pageable);
}
