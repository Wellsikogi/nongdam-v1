package com.nongdam.backend.domain.notification.dto;

import lombok.Builder;
import lombok.Getter;

import java.util.List;

/**
 * 자유게시판 목록과 같은 페이지 봉투에 {@code unreadCount} 만 더했습니다
 * ({@code FreeBoardPostPageResponse} 와 같은 규약 — page 는 1부터).
 *
 * unreadCount 를 함께 내려주는 이유는 헤더 종 아이콘의 뱃지 때문입니다.
 * 뱃지는 "현재 페이지의 안 읽은 개수"가 아니라 "전체 안 읽은 개수"여야 하는데,
 * 목록만으로는 그 값을 알 수 없어 매번 두 번 호출하게 됩니다.
 */
@Getter
@Builder
public class NotificationPageResponse {
    private List<NotificationResponse> items;
    private int page;
    private int size;
    private long totalElements;
    private int totalPages;
    /** 수신 설정이 켜진 종류 중 안 읽은 알림 수 — 목록 페이지와 무관한 전체 값 */
    private long unreadCount;
}
