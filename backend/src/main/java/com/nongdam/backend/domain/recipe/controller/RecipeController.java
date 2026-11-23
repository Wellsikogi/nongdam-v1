package com.nongdam.backend.domain.recipe.controller;

import com.nongdam.backend.domain.recipe.dto.RecipePageResponse;
import com.nongdam.backend.domain.recipe.dto.RecipeResponse;
import com.nongdam.backend.domain.recipe.service.RecipeService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.*;

/**
 * 레시피 조회·좋아요.
 * GET 은 공개다 (SecurityConfig 에서 /api/v1/recipes/** GET permitAll) — 로그인했으면
 * 응답의 liked 가 채워지고, 비로그인이면 false 다.
 * 좋아요(POST/DELETE)는 인증이 필요하다.
 */
@RestController
@RequestMapping("/api/v1/recipes")
@RequiredArgsConstructor
public class RecipeController {

    private final RecipeService service;

    /**
     * 노출 중인 레시피 목록. page 는 1부터, size 는 최대 200.
     * itemId 는 프론트 품목 코드(products.product_code) — 주면 그 품목이 들어간 레시피만.
     */
    @GetMapping
    public ResponseEntity<RecipePageResponse> list(
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "20") int size,
            @RequestParam(required = false) String itemId,
            Authentication authentication) {
        return ResponseEntity.ok(service.getRecipes(page, size, itemId, authentication));
    }

    @GetMapping("/{recipeId}")
    public ResponseEntity<RecipeResponse> get(@PathVariable Long recipeId, Authentication authentication) {
        return ResponseEntity.ok(service.getRecipe(recipeId, authentication));
    }

    @PostMapping("/{recipeId}/like")
    public ResponseEntity<RecipeResponse> like(@PathVariable Long recipeId, Authentication authentication) {
        return ResponseEntity.ok(service.like(recipeId, authentication));
    }

    @DeleteMapping("/{recipeId}/like")
    public ResponseEntity<RecipeResponse> unlike(@PathVariable Long recipeId, Authentication authentication) {
        return ResponseEntity.ok(service.unlike(recipeId, authentication));
    }
}
