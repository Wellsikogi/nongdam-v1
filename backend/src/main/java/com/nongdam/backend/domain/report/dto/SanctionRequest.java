package com.nongdam.backend.domain.report.dto;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.Size;

public record SanctionRequest(
        @NotNull(message = "제재 기간을 입력해주세요.")
        @Positive(message = "제재 기간은 1일 이상이어야 합니다.")
        @Max(value = 365, message = "제재 기간은 최대 365일까지 설정할 수 있습니다.")
        Integer suspensionDays,
        @jakarta.validation.constraints.Min(value = 0, message = "콘텐츠 삭제 기간은 0일 이상이어야 합니다.")
        @Max(value = 365, message = "콘텐츠 삭제 기간은 최대 365일까지 설정할 수 있습니다.")
        Integer contentDeletionDays,
        Boolean deletePosts,
        Boolean deleteComments,
        @Size(max = 500, message = "제재 사유는 500자 이하로 입력해주세요.")
        String reason
) {
}
