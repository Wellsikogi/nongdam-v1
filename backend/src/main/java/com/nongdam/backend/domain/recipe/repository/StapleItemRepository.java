package com.nongdam.backend.domain.recipe.repository;

import com.nongdam.backend.domain.recipe.entity.StapleItem;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.Optional;

public interface StapleItemRepository extends JpaRepository<StapleItem, Long> {
    Optional<StapleItem> findByName(String name);
    boolean existsByName(String name);
}
