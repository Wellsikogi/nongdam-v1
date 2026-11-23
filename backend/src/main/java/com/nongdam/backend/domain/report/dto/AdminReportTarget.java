package com.nongdam.backend.domain.report.dto;

import com.nongdam.backend.domain.community.entity.FreeBoardComment;
import com.nongdam.backend.domain.community.entity.FreeBoardPost;

/**
 * 신고 목록 한 행이 가리키는 대상을 관리자 화면이 쓸 형태로 추린 것.
 *
 * <p>신고 테이블은 {@code target_type} + {@code target_id} 만 들고 있고 대상 테이블로 가는 FK 가
 * 없다. 그래서 관리자 화면이 "무슨 글/댓글인지"를 알려면 대상을 따로 읽어야 하는데, 댓글은
 * 단건 조회 API 조차 없어 화면에서는 해결할 수 없다. 서버가 목록을 만들 때 함께 채워 보낸다.
 *
 * <p>대상이 이미 삭제됐으면 {@link #deleted()} 만 true 이고 나머지는 비어 있다.
 * 신고 행에는 FK 가 없어 대상이 지워져도 그대로 남기 때문에 흔히 발생하는 상태다.
 */
public record AdminReportTarget(
        Long postId,
        String title,
        String contentPreview,
        String authorNickname,
        boolean blinded,
        boolean deleted
) {
    /**
     * 본문 미리보기 상한. 댓글 입력 상한(300자)에 맞춰 두어 <b>댓글은 항상 전문이 실리고</b>
     * 길이 제한이 없는 게시글 본문만 잘린다. 신고 판단은 대개 문장 끝에 달려 있어서,
     * 댓글을 중간에 자르면 정작 문제되는 대목이 빠질 수 있다.
     */
    private static final int MAX_PREVIEW_LENGTH = 300;

    /**
     * 대상이 이미 삭제돼 조회되지 않는 경우.
     * (레코드 컴포넌트 접근자 {@code deleted()} 와 이름이 겹치지 않도록 ofDeleted 로 둔다)
     */
    public static AdminReportTarget ofDeleted() {
        return new AdminReportTarget(null, null, null, null, false, true);
    }

    /** 게시글 신고 — 대상 글이 곧 소속 글이다 */
    public static AdminReportTarget of(FreeBoardPost post) {
        return new AdminReportTarget(
                post.getId(),
                post.getTitle(),
                preview(post.getContent()),
                post.getMember().getNickname(),
                post.isBlinded(),
                false);
    }

    /**
     * 댓글 신고 — 제목은 <b>소속 게시글</b> 것을, 본문과 작성자는 <b>댓글</b> 것을 싣는다.
     * 관리자가 "어느 글에 달린 무슨 댓글인지"를 한 줄로 파악해야 하기 때문이다.
     */
    public static AdminReportTarget of(FreeBoardComment comment) {
        return new AdminReportTarget(
                comment.getPost().getId(),
                comment.getPost().getTitle(),
                preview(comment.getContent()),
                comment.getMember().getNickname(),
                comment.isBlinded(),
                false);
    }

    private static String preview(String content) {
        if (content == null) return null;
        String normalized = content.strip();
        return normalized.length() <= MAX_PREVIEW_LENGTH
                ? normalized
                : normalized.substring(0, MAX_PREVIEW_LENGTH) + "…";
    }
}
