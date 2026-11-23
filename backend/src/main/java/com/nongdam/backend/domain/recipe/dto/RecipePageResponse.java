package com.nongdam.backend.domain.recipe.dto;

import lombok.Builder;
import lombok.Getter;

import java.util.List;

/** 목록 응답 봉투 — 자유게시판(FreeBoardPostPageResponse)과 같은 모양. page 는 1부터 시작한다. */
@Getter @Builder
public class RecipePageResponse {
    private List<RecipeResponse> items;
    private int page;
    private int size;
    private long totalElements;
    private int totalPages;
}
