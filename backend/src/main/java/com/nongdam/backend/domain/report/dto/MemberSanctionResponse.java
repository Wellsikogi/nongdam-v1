package com.nongdam.backend.domain.report.dto;

import com.nongdam.backend.domain.member.entity.Member;
import lombok.Builder;

import java.time.LocalDateTime;

@Builder
public record MemberSanctionResponse(
        Long memberId,
        LocalDateTime suspendedUntil,
        Integer contentDeletionDays,
        boolean deletePosts,
        boolean deleteComments,
        int deletedPostCount,
        int deletedCommentCount
) {
    public static MemberSanctionResponse from(Member member, SanctionResult result) {
        return MemberSanctionResponse.builder()
                .memberId(member.getId())
                .suspendedUntil(member.getSuspendedUntil())
                .contentDeletionDays(result.contentDeletionDays())
                .deletePosts(result.deletePosts())
                .deleteComments(result.deleteComments())
                .deletedPostCount(result.deletedPostCount())
                .deletedCommentCount(result.deletedCommentCount())
                .build();
    }
}
