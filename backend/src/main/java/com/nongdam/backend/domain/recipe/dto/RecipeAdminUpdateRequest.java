package com.nongdam.backend.domain.recipe.dto;

import jakarta.validation.constraints.Size;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Getter;
import lombok.NoArgsConstructor;

/**
 * 관리자 검수 수정 — 부분 수정(PATCH)이다.
 *
 * 규칙은 한 가지: <b>null(안 보냄) 은 그대로, 빈 문자열은 지운다.</b>
 *   - isActive       : null 그대로 / true·false 로 바꾼다
 *   - youtubeVideoId : null 그대로 / "" 영상 없음으로 / 11자 ID 또는 유튜브 URL (URL 은 서버가 ID 로 바꾼다)
 *   - title          : null 그대로 / 빈 문자열은 400 (제목 없는 레시피는 없다)
 *   - summary        : null 그대로 / "" 지운다
 *   - reviewNote     : null 그대로 / "" 지운다 (= 검수 완료)
 */
@Getter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class RecipeAdminUpdateRequest {
    private Boolean isActive;
    @Size(max = 500, message = "영상 ID 또는 URL 이 너무 깁니다.")
    private String youtubeVideoId;
    @Size(max = 200, message = "제목은 200자 이하여야 합니다.")
    private String title;
    @Size(max = 300, message = "소개는 300자 이하여야 합니다.")
    private String summary;
    @Size(max = 200, message = "검수 메모는 200자 이하여야 합니다.")
    private String reviewNote;
}
