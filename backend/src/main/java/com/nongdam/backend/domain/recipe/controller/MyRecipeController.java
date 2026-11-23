package com.nongdam.backend.domain.recipe.controller;

import com.nongdam.backend.domain.recipe.dto.RecipePageResponse;
import com.nongdam.backend.domain.recipe.service.RecipeService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.*;

/**
 * 마이페이지 — 내가 좋아요한 레시피. 자유게시판의 /api/v1/me/liked-free-posts 와 같은 자리다.
 * /api/v1/me/** 는 permitAll 에 없으므로 인증이 필요하다.
 */
@RestController
@RequestMapping("/api/v1/me")
@RequiredArgsConstructor
public class MyRecipeController {

    private final RecipeService service;

    @GetMapping("/liked-recipes")
    public ResponseEntity<RecipePageResponse> likedRecipes(
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "20") int size,
            Authentication authentication) {
        return ResponseEntity.ok(service.getLikedRecipes(page, size, authentication));
    }
}
