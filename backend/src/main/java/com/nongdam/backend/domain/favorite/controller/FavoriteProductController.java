package com.nongdam.backend.domain.favorite.controller;

import com.nongdam.backend.domain.favorite.dto.FavoriteProductResponse;
import com.nongdam.backend.domain.favorite.service.FavoriteProductService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.*;

import java.util.List;

@RestController
@RequestMapping("/api/v1")
@RequiredArgsConstructor
public class FavoriteProductController {
    private final FavoriteProductService service;

    @GetMapping("/me/favorites")
    public ResponseEntity<List<FavoriteProductResponse>> list(Authentication authentication) {
        return ResponseEntity.ok(service.list(authentication));
    }

    @PostMapping("/favorites/{productId}")
    public ResponseEntity<FavoriteProductResponse> add(
            @PathVariable Long productId, Authentication authentication) {
        return ResponseEntity.status(HttpStatus.CREATED).body(service.add(productId, authentication));
    }

    @DeleteMapping("/favorites/{productId}")
    public ResponseEntity<Void> remove(
            @PathVariable Long productId, Authentication authentication) {
        service.remove(productId, authentication);
        return ResponseEntity.noContent().build();
    }

    @GetMapping("/favorites/{productId}/exists")
    public ResponseEntity<Boolean> exists(
            @PathVariable Long productId, Authentication authentication) {
        return ResponseEntity.ok(service.exists(productId, authentication));
    }
}
