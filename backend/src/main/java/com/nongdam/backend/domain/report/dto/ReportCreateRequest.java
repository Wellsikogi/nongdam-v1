package com.nongdam.backend.domain.report.dto;

import com.nongdam.backend.domain.report.entity.ReportReason;
import com.nongdam.backend.domain.report.entity.ReportTargetType;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.Size;

public record ReportCreateRequest(
        @NotNull(message = "신고 대상 유형은 필수입니다.")
        ReportTargetType targetType,

        @NotNull(message = "신고 대상 ID는 필수입니다.")
        @Positive(message = "신고 대상 ID는 양수여야 합니다.")
        Long targetId,

        @NotNull(message = "신고 사유는 필수입니다.")
        ReportReason reason,

        @Size(max = 500, message = "신고 상세 내용은 500자 이하로 입력해주세요.")
        String detail
) {
}
