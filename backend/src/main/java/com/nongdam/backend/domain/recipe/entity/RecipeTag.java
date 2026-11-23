package com.nongdam.backend.domain.recipe.entity;

import jakarta.persistence.*;
import lombok.*;

/**
 * 레시피 태그 — recipe_tags. DB 에는 '#' 없이 저장한다(V12 의 CHECK 가 막는다).
 * 프론트 목업이 '#자취요리' 형태라 응답 DTO 가 '#' 을 붙여 내려준다.
 */
@Entity
@Table(name = "recipe_tags")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor
@Builder
public class RecipeTag {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "recipe_tag_id")
    private Long id;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "recipe_id", nullable = false)
    private Recipe recipe;

    @Column(nullable = false, length = 30)
    private String tag;

    @Column(nullable = false)
    @Builder.Default
    private int sortOrder = 0;
}
