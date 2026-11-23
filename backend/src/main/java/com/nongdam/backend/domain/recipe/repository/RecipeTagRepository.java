package com.nongdam.backend.domain.recipe.repository;

import com.nongdam.backend.domain.recipe.entity.RecipeTag;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.Collection;
import java.util.List;

public interface RecipeTagRepository extends JpaRepository<RecipeTag, Long> {
    List<RecipeTag> findAllByRecipeIdInOrderBySortOrderAsc(Collection<Long> recipeIds);
}
