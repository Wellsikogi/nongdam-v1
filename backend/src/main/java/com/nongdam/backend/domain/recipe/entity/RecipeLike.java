package com.nongdam.backend.domain.recipe.entity;

import com.nongdam.backend.domain.member.entity.Member;
import jakarta.persistence.*;
import lombok.*;

import java.time.LocalDateTime;

/**
 * 레시피 좋아요 — recipe_likes. free_board_post_likes 와 같은 구조다.
 * 한 회원이 한 레시피에 한 번만 누를 수 있으므로 (recipe_id, member_id) 가 UNIQUE 다.
 */
@Entity
@Table(name = "recipe_likes", uniqueConstraints = @UniqueConstraint(
        name = "uk_recipe_likes_recipe_member", columnNames = {"recipe_id", "member_id"}))
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor
@Builder
public class RecipeLike {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "recipe_like_id")
    private Long id;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "recipe_id", nullable = false)
    private Recipe recipe;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "member_id", nullable = false)
    private Member member;

    @Column(nullable = false, updatable = false)
    @Builder.Default
    private LocalDateTime createdAt = LocalDateTime.now();
}
