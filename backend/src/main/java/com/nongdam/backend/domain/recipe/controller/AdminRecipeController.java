package com.nongdam.backend.domain.recipe.controller;

import com.nongdam.backend.domain.recipe.dto.RecipeAdminUpdateRequest;
import com.nongdam.backend.domain.recipe.dto.RecipePageResponse;
import com.nongdam.backend.domain.recipe.dto.RecipeResponse;
import com.nongdam.backend.domain.recipe.service.RecipeService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.*;

/**
 * 레시피 검수 — 관리자 전용. SecurityConfig 가 /api/v1/admin/** 를 ROLE_ADMIN 으로 막는다
 * (AdminMemberController · AdminReportController 와 같은 자리).
 *
 * 검수 화면이 하는 일: '검수 필요'(메모 있음 또는 영상 없음)부터 훑고, 영상 ID 를 넣거나
 * 바꾸고, 노출(is_active)을 켜고 끄고, 확인이 끝나면 메모를 지운다.
 */
@RestController
@RequestMapping("/api/v1/admin/recipes")
@RequiredArgsConstructor
public class AdminRecipeController {

    private final RecipeService service;

    /** filter: all · needs-review(기본) · no-video · inactive. q 는 제목 부분 일치. */
    @GetMapping
    public ResponseEntity<RecipePageResponse> list(
            @RequestParam(defaultValue = "needs-review") String filter,
            @RequestParam(required = false) String q,
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "20") int size,
            Authentication authentication) {
        return ResponseEntity.ok(service.getRecipesForAdmin(filter, q, page, size, authentication));
    }

    @PatchMapping("/{recipeId}")
    public ResponseEntity<RecipeResponse> update(
            @PathVariable Long recipeId,
            @Valid @RequestBody RecipeAdminUpdateRequest request,
            Authentication authentication) {
        return ResponseEntity.ok(service.updateForAdmin(recipeId, request, authentication));
    }
}
