package com.nongdam.backend.domain.notification.dto;

import com.nongdam.backend.domain.notification.entity.Notification;
import lombok.Builder;
import lombok.Getter;

import java.time.LocalDateTime;

/**
 * 프론트 {@code AppNotification} 과 1:1 로 맞춘 응답입니다
 * ({@code frontend/src/types/index.ts}).
 *
 * 한 가지만 다릅니다 — 프론트 타입의 {@code time} 은 '10분 전' 같은 상대 시각
 * 문자열인데, 서버는 {@code createdAt} 을 ISO 시각으로 내려주고 상대 표기는
 * 화면이 계산합니다. 서버가 '10분 전'을 만들어 두면 화면을 열어둔 채로 시간이
 * 흘렀을 때 틀린 값이 그대로 남습니다.
 *
 * id 를 문자열로 내려주는 것은 게시판 응답과 같은 규약입니다
 * ({@code FreeBoardCommentResponse}).
 */
@Getter
@Builder
public class NotificationResponse {

    private String id;
    /** 케밥케이스 — 'board-comment' */
    private String kind;
    private String target;
    private String message;
    private LocalDateTime createdAt;
    private boolean read;
    /** 클릭 시 이동할 프론트 경로 */
    private String to;

    public static NotificationResponse from(Notification notification) {
        return builder()
                .id(String.valueOf(notification.getId()))
                .kind(notification.getKind().code())
                .target(notification.getTarget())
                .message(notification.getMessage())
                .createdAt(notification.getCreatedAt())
                .read(notification.isRead())
                .to(notification.getLinkUrl())
                .build();
    }
}
