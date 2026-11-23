package com.nongdam.backend.domain.community.dto;

import com.nongdam.backend.domain.community.entity.FreeBoardPost;
import com.nongdam.backend.domain.member.entity.MemberRole;
import lombok.Builder;
import lombok.Getter;
import java.time.LocalDateTime;
import java.util.List;

@Getter @Builder
public class FreeBoardPostResponse {
    private String id; private String title; private String content; private String authorId; private String authorNickname;
    private int likeCount; private LocalDateTime createdAt; private LocalDateTime updatedAt;
    /** 조회수 — 상세를 열 때마다 +1 (V26) */
    private int viewCount;
    /** 댓글 수 — 목록에서 제목 옆 [3] 표기용. 블라인드 댓글도 세는데, 자리는 차지하기 때문이다 */
    private long commentCount;
    /** 공지인지 — 관리자(ADMIN)가 쓴 글. 별도 컬럼 없이 작성자 역할로 판별한다 */
    private boolean notice;
    /** 조회한 회원이 이 글에 좋아요를 눌러둔 상태인지 — 비로그인이면 항상 false */
    private boolean liked;
    private List<String> imageUrls;
    /**
     * 신고로 가려진 글인지.
     *
     * 목록·상세는 일반 사용자에게 블라인드 글을 아예 내려주지 않으므로, 이 값이 true 인 글이
     * 응답에 실리는 건 <b>작성자 본인의 마이페이지</b>와 <b>관리자 시점 목록</b> 뿐이다.
     * 화면은 이 값으로 "신고 받아 숨김 처리된 게시글" 안내를 붙인다 — 안내가 없으면
     * 작성자는 자기 글이 게시판에서 사라진 이유를 알 수 없다.
     */
    private boolean blinded;

    public static FreeBoardPostResponse from(FreeBoardPost post) { return from(post, false); }

    /**
     * 작성 · 수정 · 좋아요 응답용 — 댓글 수는 연관 컬렉션 크기로 센다(트랜잭션 안에서 호출된다).
     * 상세 · 목록은 count 쿼리로 센 값을 아래 오버로드에 넘긴다.
     */
    public static FreeBoardPostResponse from(FreeBoardPost post, boolean liked) {
        return from(post, liked, post.getComments().size());
    }

    /** 댓글 수를 밖에서 센 경우 — 상세(countByPostId) · 목록(countByPostIds). */
    public static FreeBoardPostResponse from(FreeBoardPost post, boolean liked, long commentCount) {
        return builder().id(String.valueOf(post.getId())).title(post.getTitle()).content(post.getContent())
                .authorId(String.valueOf(post.getMember().getId())).authorNickname(post.getMember().getNickname())
                .likeCount(post.getLikeCount()).createdAt(post.getCreatedAt()).updatedAt(post.getUpdatedAt())
                .viewCount(post.getViewCount()).commentCount(commentCount)
                .notice(post.getMember().getRole() == MemberRole.ADMIN)
                .imageUrls(post.getImages().stream().map(image -> image.getUrl()).toList())
                .liked(liked).blinded(post.isBlinded()).build();
    }
}
