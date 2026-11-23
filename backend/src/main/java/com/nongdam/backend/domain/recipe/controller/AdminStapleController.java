package com.nongdam.backend.domain.recipe.controller;

import com.nongdam.backend.domain.recipe.dto.StapleItemRequest;
import com.nongdam.backend.domain.recipe.dto.StapleItemResponse;
import com.nongdam.backend.domain.recipe.service.StapleService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.Map;

/**
 * 공산품 단가표 — 관리자 전용. 36종 밖 재료(조미료·계란·두부 등)의 1kg/1L 단가를 넣는 곳.
 * 단가를 넣는 순간 레시피의 fixedCostKrw 에 반영된다.
 */
@RestController
@RequestMapping("/api/v1/admin/staples")
@RequiredArgsConstructor
public class AdminStapleController {

    private final StapleService service;

    /** 많이 쓰이는 항목부터 */
    @GetMapping
    public ResponseEntity<List<StapleItemResponse>> list() {
        return ResponseEntity.ok(service.list());
    }

    @PostMapping
    public ResponseEntity<StapleItemResponse> create(@Valid @RequestBody StapleItemRequest request) {
        return ResponseEntity.status(HttpStatus.CREATED).body(service.create(request));
    }

    @PutMapping("/{stapleId}")
    public ResponseEntity<StapleItemResponse> update(@PathVariable Long stapleId,
                                                     @Valid @RequestBody StapleItemRequest request) {
        return ResponseEntity.ok(service.update(stapleId, request));
    }

    /** 별칭을 고친 뒤 안 붙은 재료를 다시 훑는다. 새로 붙은 줄 수를 돌려준다. */
    @PostMapping("/remap")
    public ResponseEntity<Map<String, Integer>> remap() {
        return ResponseEntity.ok(Map.of("attached", service.remap()));
    }
}
