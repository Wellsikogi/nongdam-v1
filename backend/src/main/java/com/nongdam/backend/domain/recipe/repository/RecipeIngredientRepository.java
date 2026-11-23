package com.nongdam.backend.domain.recipe.repository;

import com.nongdam.backend.domain.recipe.entity.RecipeIngredient;
import org.springframework.data.jpa.repository.EntityGraph;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.Collection;
import java.util.List;

public interface RecipeIngredientRepository extends JpaRepository<RecipeIngredient, Long> {
    /**
     * 한 페이지의 레시피 재료를 한 번에 읽는다. product(품목 코드)와 staple(고정 단가)을
     * 같이 가져오는 이유는 응답이 둘 다 필요해서다 — 없으면 재료 줄마다 또 읽는다.
     */
    @EntityGraph(attributePaths = {"product", "staple"})
    List<RecipeIngredient> findAllByRecipeIdInOrderBySortOrderAsc(Collection<Long> recipeIds);

    /** 시세 품목도 단가표 항목도 아닌 재료 — '다시 매핑'이 훑는 대상 */
    List<RecipeIngredient> findAllByProductIsNullAndStapleIsNull();

    /** 단가표 항목별 사용 줄 수 — 관리자 화면이 많이 쓰이는 것부터 보여준다 */
    @Query("select i.staple.id, count(i) from RecipeIngredient i where i.staple is not null group by i.staple.id")
    List<Object[]> countByStaple();

    /** 다시 매핑에서 사용 — 이름·별칭 정규화는 자바에서 하므로 라벨만 가져와 비교한다 */
    @Query("select i from RecipeIngredient i where i.product is null and i.staple is null and i.label in :labels")
    List<RecipeIngredient> findUnmappedByLabelIn(@Param("labels") Collection<String> labels);
}
