package com.nongdam.backend.domain.community.dto;

import lombok.Builder;
import lombok.Getter;

import java.util.List;

/**
 * 목록 응답 봉투. 페이지네이션이 붙으면서 배열 대신 총 개수·총 페이지 수를 함께 내려준다.
 * page 는 1부터 시작한다(요청 파라미터와 동일 기준).
 */
@Getter @Builder
public class FreeBoardPostPageResponse {
    private List<FreeBoardPostResponse> items;
    private int page;
    private int size;
    private long totalElements;
    private int totalPages;
}
