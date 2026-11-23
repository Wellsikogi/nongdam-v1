package com.nongdam.backend.domain.community.dto;

import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

/**
 * 자유게시판 목록 조회 파라미터 — `GET /api/v1/free-posts` 의 쿼리스트링을 그대로 받는다.
 * page 는 화면 표기와 맞추려고 **1부터** 시작한다(Spring Pageable 의 0-base 변환은 서비스가 한다).
 * limit 은 sort=popular(인기 게시글 상위 N) 전용이라 페이징과 무관하다.
 */
@Getter @Setter @NoArgsConstructor
public class FreeBoardPostSearchRequest {
    private String sort = "latest";
    private int page = 1;
    private int size = 10;
    private int limit = 20;
    /** title | author | content | title_content (대소문자 무관) */
    private String field;
    /** 검색어 — 비어 있으면 필터 없이 전체 목록 */
    private String q;
}
