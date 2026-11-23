package com.nongdam.backend.domain.notification.controller;

import com.nongdam.backend.domain.notification.service.NotificationSettingsService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

import java.util.Map;

/**
 * 알림 수신 설정 API.
 *
 * 응답 본문은 프론트 {@code NotificationSettings} 타입
 * ({@code Record<NotificationKind, boolean>}) 그대로입니다 — 별도 봉투 없이
 * {@code {"price-up": true, "board-like": false, ...}} 형태로 7종을 모두 담습니다.
 * 화면이 항목을 열거해 그리기 때문에 빠진 키가 있으면 안 됩니다.
 *
 * PATCH 는 부분 변경입니다. 요청에 담긴 종류만 바뀌고 나머지는 그대로입니다.
 */
@RestController
@RequestMapping("/api/v1/me/notification-settings")
@RequiredArgsConstructor
public class NotificationSettingsController {

    private final NotificationSettingsService settingsService;

    @GetMapping
    public ResponseEntity<Map<String, Boolean>> get(Authentication authentication) {
        return ResponseEntity.ok(settingsService.get(currentMemberId(authentication)));
    }

    @PatchMapping
    public ResponseEntity<Map<String, Boolean>> update(
            @RequestBody Map<String, Boolean> patch, Authentication authentication) {
        return ResponseEntity.ok(settingsService.update(currentMemberId(authentication), patch));
    }

    private Long currentMemberId(Authentication authentication) {
        if (authentication == null || !(authentication.getPrincipal() instanceof Long memberId)) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "로그인이 필요합니다.");
        }
        return memberId;
    }
}
