package com.nongdam.backend.domain.notification.controller;

import com.nongdam.backend.domain.notification.dto.NotificationPageResponse;
import com.nongdam.backend.domain.notification.dto.NotificationResponse;
import com.nongdam.backend.domain.notification.service.NotificationService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.*;

/**
 * 알림 보관함 API. 전부 로그인 사용자 전용이며,
 * {@code SecurityConfig} 의 {@code anyRequest().authenticated()} 로 걸립니다.
 *
 * page 는 1부터 시작합니다(자유게시판 목록과 같은 규약).
 */
@RestController
@RequestMapping("/api/v1/notifications")
@RequiredArgsConstructor
public class NotificationController {

    private final NotificationService notificationService;

    @GetMapping
    public ResponseEntity<NotificationPageResponse> list(
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "20") int size,
            Authentication authentication) {
        return ResponseEntity.ok(notificationService.list(page, size, authentication));
    }

    @PatchMapping("/{notificationId}/read")
    public ResponseEntity<NotificationResponse> markRead(
            @PathVariable Long notificationId, Authentication authentication) {
        return ResponseEntity.ok(notificationService.markRead(notificationId, authentication));
    }

    /**
     * 모두 읽음 처리. 헤더 알림함의 '모두 읽음 표시' 버튼이 씁니다.
     * 수신을 꺼둔 종류는 건드리지 않습니다 — 화면에 안 보이는 알림까지
     * 읽음이 되면, 다시 켰을 때 읽지도 않은 알림이 읽은 상태로 나타납니다.
     */
    @PostMapping("/read-all")
    public ResponseEntity<Void> markAllRead(Authentication authentication) {
        notificationService.markAllRead(authentication);
        return ResponseEntity.noContent().build();
    }

    @DeleteMapping("/{notificationId}")
    public ResponseEntity<Void> delete(
            @PathVariable Long notificationId, Authentication authentication) {
        notificationService.delete(notificationId, authentication);
        return ResponseEntity.noContent().build();
    }

    /** 전체 삭제 — 읽음 처리와 같은 기준으로 '보이는 알림'만 지웁니다. */
    @DeleteMapping
    public ResponseEntity<Void> deleteAll(Authentication authentication) {
        notificationService.deleteAll(authentication);
        return ResponseEntity.noContent().build();
    }
}
