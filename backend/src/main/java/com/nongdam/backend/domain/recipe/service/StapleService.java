package com.nongdam.backend.domain.recipe.service;

import com.nongdam.backend.domain.recipe.dto.StapleItemRequest;
import com.nongdam.backend.domain.recipe.dto.StapleItemResponse;
import com.nongdam.backend.domain.recipe.entity.RecipeIngredient;
import com.nongdam.backend.domain.recipe.entity.StapleItem;
import com.nongdam.backend.domain.recipe.repository.RecipeIngredientRepository;
import com.nongdam.backend.domain.recipe.repository.StapleItemRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * 공산품 단가표 관리 — 관리자 전용(권한은 SecurityConfig 의 /api/v1/admin/** 규칙).
 * 단가를 고치면 그 순간부터 레시피 응답의 fixedCostKrw 가 바뀐다 — 저장된 값이 아니라
 * 읽을 때 (그램 / 1000 × 단가) 로 계산하기 때문이다.
 */
@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class StapleService {

    private final StapleItemRepository staples;
    private final RecipeIngredientRepository ingredients;

    /** 많이 쓰이는 항목부터 — 단가를 넣을 우선순위가 그대로 보인다 */
    public List<StapleItemResponse> list() {
        Map<Long, Long> usage = usageByStaple();
        return staples.findAll().stream()
                .map(item -> StapleItemResponse.from(item, usage.getOrDefault(item.getId(), 0L)))
                .sorted(Comparator.comparingLong(StapleItemResponse::getUsageCount).reversed()
                        .thenComparing(StapleItemResponse::getName))
                .toList();
    }

    @Transactional
    public StapleItemResponse create(StapleItemRequest request) {
        String name = request.getName().trim();
        if (staples.existsByName(name)) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "이미 있는 항목입니다: " + name);
        }
        StapleItem saved = staples.save(StapleItem.builder()
                .name(name)
                .aliases(blankToNull(request.getAliases()))
                .priceBasis(request.getPriceBasis())
                .pricePerBasis(request.getPricePerBasis())
                .gramsPerPiece(request.getGramsPerPiece())
                .build());
        // 새 항목은 곧바로 안 붙은 재료를 훑어 붙인다 — 만든 김에 매핑까지 되어야 화면에 반영된다
        remap();
        return StapleItemResponse.from(saved, usageByStaple().getOrDefault(saved.getId(), 0L));
    }

    @Transactional
    public StapleItemResponse update(Long stapleId, StapleItemRequest request) {
        StapleItem item = find(stapleId);
        String name = request.getName().trim();
        if (!name.equals(item.getName()) && staples.existsByName(name)) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "이미 있는 항목입니다: " + name);
        }
        item.update(name, blankToNull(request.getAliases()), request.getPriceBasis(),
                request.getPricePerBasis(), request.getGramsPerPiece());
        return StapleItemResponse.from(item, usageByStaple().getOrDefault(item.getId(), 0L));
    }

    /**
     * 시세 품목도 단가표 항목도 아닌 재료를 이름·별칭으로 다시 훑어 붙인다.
     * 비교는 공백을 뺀 완전 일치다 — '간장'을 '국간장'에 붙이는 식의 부분 일치는 하지 않는다.
     * (진간장과 국간장은 다른 값이다.) 돌려주는 값은 이번에 새로 붙은 줄 수.
     */
    @Transactional
    public int remap() {
        Map<String, StapleItem> byKey = new HashMap<>();
        for (StapleItem item : staples.findAll()) {
            for (String key : item.matchKeys()) {
                byKey.putIfAbsent(key, item);
            }
        }
        int attached = 0;
        for (RecipeIngredient ingredient : ingredients.findAllByProductIsNullAndStapleIsNull()) {
            StapleItem match = byKey.get(StapleItem.normalize(ingredient.getLabel()));
            if (match != null) {
                ingredient.attachStaple(match);
                attached++;
            }
        }
        return attached;
    }

    private Map<Long, Long> usageByStaple() {
        Map<Long, Long> usage = new HashMap<>();
        for (Object[] row : ingredients.countByStaple()) {
            usage.put((Long) row[0], (Long) row[1]);
        }
        return usage;
    }

    private StapleItem find(Long stapleId) {
        return staples.findById(stapleId).orElseThrow(() ->
                new ResponseStatusException(HttpStatus.NOT_FOUND, "단가표 항목을 찾을 수 없습니다. stapleId=" + stapleId));
    }

    private static String blankToNull(String value) {
        return value == null || value.isBlank() ? null : value.trim();
    }
}
