package com.nongdam.backend.domain.community.dto;

import com.nongdam.backend.domain.community.entity.FreeBoardComment;
import lombok.Builder;
import lombok.Getter;
import java.time.LocalDateTime;

@Getter @Builder
public class FreeBoardCommentResponse {
    private String id; private String postId; private String authorId; private String authorNickname; private String content;
    private boolean postAuthor; private LocalDateTime createdAt; private LocalDateTime updatedAt;
    /**
     * 신고로 가려진 댓글인지 — 화면은 이 값이 true 면 본문 대신
     * "신고로 인해 숨김 처리된 댓글입니다" 안내를 그 자리에 놓는다.
     * 댓글을 목록에서 빼버리면 사용자에게는 삭제된 것처럼 보인다.
     */
    private boolean blinded;

    /** 작성·수정처럼 본인이 방금 만든 댓글을 돌려줄 때 — 자기 글이므로 가리지 않는다 */
    public static FreeBoardCommentResponse from(FreeBoardComment comment) {
        return from(comment, true);
    }

    /**
     * @param canSeeBlindedContent 가려진 댓글의 <b>원문까지</b> 볼 수 있는지. 관리자만 true 다.
     *
     * <p>false 인데 블라인드된 댓글이면 본문을 비워 내보낸다. 플래그만 주고 원문을 그대로
     * 실으면 브라우저 개발자도구나 curl 로 숨긴 내용이 그대로 읽혀, 숨김 처리가 화면에서만
     * 이뤄지는 셈이 된다. 가리는 주체는 응답을 만드는 이쪽이어야 한다.
     */
    public static FreeBoardCommentResponse from(FreeBoardComment comment, boolean canSeeBlindedContent) {
        boolean hidden = comment.isBlinded() && !canSeeBlindedContent;
        return builder().id(String.valueOf(comment.getId())).postId(String.valueOf(comment.getPost().getId()))
                .authorId(String.valueOf(comment.getMember().getId())).authorNickname(comment.getMember().getNickname())
                .content(hidden ? "" : comment.getContent())
                .blinded(comment.isBlinded())
                .postAuthor(comment.getMember().getId().equals(comment.getPost().getMember().getId()))
                .createdAt(comment.getCreatedAt()).updatedAt(comment.getUpdatedAt()).build();
    }
}
