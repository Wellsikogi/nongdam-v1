package com.nongdam.backend.domain.community.dto;

/**
 * 자유게시판 검색 카테고리.
 * TITLE_CONTENT 는 제목·본문 둘 중 하나라도 걸리면 결과에 포함한다.
 * 알 수 없는 값이 오면 예외 대신 기본값(TITLE)으로 떨어뜨린다 — 검색은 실패보다
 * "기본 조건으로라도 결과를 보여주는 쪽"이 사용자에게 낫다.
 */
public enum FreeBoardSearchField {
    TITLE, AUTHOR, CONTENT, TITLE_CONTENT;

    public static FreeBoardSearchField from(String value) {
        if (value == null || value.isBlank()) return TITLE;
        try {
            return valueOf(value.trim().toUpperCase());
        } catch (IllegalArgumentException e) {
            return TITLE;
        }
    }
}
