package com.nongdam.backend.domain.recipe.repository;

import com.nongdam.backend.domain.recipe.entity.Recipe;
import com.nongdam.backend.domain.recipe.entity.RecipeLike;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.Collection;
import java.util.List;

public interface RecipeLikeRepository extends JpaRepository<RecipeLike, Long> {
    boolean existsByRecipeIdAndMemberId(Long recipeId, Long memberId);
    void deleteByRecipeIdAndMemberId(Long recipeId, Long memberId);

    /** 목록 응답의 liked 계산용 — 레시피 하나씩 조회하지 않도록 한 번에 걸러온다 */
    @Query("select l.recipe.id from RecipeLike l "
            + "where l.member.id = :memberId and l.recipe.id in :recipeIds")
    List<Long> findLikedRecipeIds(@Param("memberId") Long memberId,
                                  @Param("recipeIds") Collection<Long> recipeIds);

    /**
     * 회원이 좋아요한 레시피 — 마이페이지 '좋아하는 콘텐츠 > 레시피' 탭.
     * 자유게시판은 글 작성일순이지만 레시피는 시드가 한 번에 들어와 created_at 이 전부
     * 같으므로, <b>좋아요를 누른 시각 최신순</b>으로 준다.
     */
    @Query(value = "select l.recipe from RecipeLike l "
            + "where l.member.id = :memberId order by l.createdAt desc, l.id desc",
            countQuery = "select count(l) from RecipeLike l where l.member.id = :memberId")
    Page<Recipe> findLikedRecipesByMemberId(@Param("memberId") Long memberId, Pageable pageable);
}
