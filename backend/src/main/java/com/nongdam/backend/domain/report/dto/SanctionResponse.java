package com.nongdam.backend.domain.report.dto;

import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.report.entity.PostReport;
import lombok.Builder;

import java.time.LocalDateTime;

@Builder
public record SanctionResponse(
        Long reportId,
        Long memberId,
        String targetType,
        Long targetId,
        boolean targetDeleted,
        LocalDateTime suspendedUntil,
        String reportStatus,
        int deletedPostCount,
        int deletedCommentCount
) {
    public static SanctionResponse from(PostReport report, Member member, SanctionResult result) {
        return SanctionResponse.builder()
                .reportId(report.getId())
                .memberId(member.getId())
                .targetType(report.getTargetType().name())
                .targetId(report.getTargetId())
                .targetDeleted(result.reportedTargetDeleted())
                .suspendedUntil(member.getSuspendedUntil())
                .reportStatus(report.getStatus().name())
                .deletedPostCount(result.deletedPostCount())
                .deletedCommentCount(result.deletedCommentCount())
                .build();
    }
}
