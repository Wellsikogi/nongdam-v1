package com.nongdam.backend.domain.notification.entity;

import java.util.Arrays;
import java.util.Locale;

/**
 * 알림 종류 7종.
 *
 * DB·자바 쪽은 {@code BOARD_COMMENT} 처럼 대문자를 쓰지만, 프론트 계약
 * ({@code frontend/src/types/index.ts} 의 {@code NotificationKind})은
 * {@code 'board-comment'} 같은 케밥케이스 문자열입니다. 화면과 설정 저장소가
 * 이미 그 문자열로 짜여 있어서, 바꾸는 대신 여기서 두 표기를 이어줍니다.
 *
 * 응답에 실려 나가는 값은 항상 {@link #code()} 입니다.
 */
public enum NotificationKind {

    /** 관심 농산물의 가격 상승 */
    PRICE_UP("price-up"),
    /** 관심 농산물의 가격 하락 */
    PRICE_DOWN("price-down"),
    /** 내 자유게시판 글이 좋아요를 받음 */
    BOARD_LIKE("board-like"),
    /** 내 자유게시판 글에 댓글이 달림 */
    BOARD_COMMENT("board-comment"),
    /** 내 건의글에 운영진 답변이 달림 */
    SUGGESTION_COMMENT("suggestion-comment"),
    /** 관리자에게 새 건의사항이 등록됨 */
    SUGGESTION_NEW("suggestion-new"),
    /**
     * 관심 태그와 관련된 레시피 숏폼 업로드.
     *
     * 레시피 도메인이 아직 없어 이 종류를 발행하는 트리거는 없습니다.
     * 설정 화면·필터는 7종을 모두 다루므로 값 자체는 미리 정의해 둡니다.
     */
    RECIPE_SHORT("recipe-short");

    private final String code;

    NotificationKind(String code) {
        this.code = code;
    }

    /** 프론트로 나가는 표기 — 'board-comment' */
    public String code() {
        return code;
    }

    /**
     * 케밥케이스({@code board-comment})와 enum 이름({@code BOARD_COMMENT})을
     * 모두 받습니다. 설정 PATCH 의 요청 본문 키가 프론트 표기로 들어오는데,
     * 관리 도구나 테스트에서는 enum 이름을 쓰는 편이 자연스러워서 둘 다 허용합니다.
     *
     * @throws IllegalArgumentException 모르는 값일 때
     */
    public static NotificationKind from(String raw) {
        if (raw == null || raw.isBlank()) {
            throw new IllegalArgumentException("알림 종류가 비어 있습니다.");
        }
        String normalized = raw.trim().toLowerCase(Locale.ROOT).replace('_', '-');
        return Arrays.stream(values())
                .filter(kind -> kind.code.equals(normalized))
                .findFirst()
                .orElseThrow(() -> new IllegalArgumentException("알 수 없는 알림 종류입니다: " + raw));
    }
}
