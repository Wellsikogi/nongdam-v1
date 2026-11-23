package com.nongdam.backend.domain.report.dto;

public record SanctionResult(
        int contentDeletionDays,
        boolean deletePosts,
        boolean deleteComments,
        int deletedPostCount,
        int deletedCommentCount,
        boolean reportedTargetDeleted
) {
}
