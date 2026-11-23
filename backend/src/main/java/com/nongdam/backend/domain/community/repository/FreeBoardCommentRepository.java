package com.nongdam.backend.domain.community.repository;

import com.nongdam.backend.domain.community.entity.FreeBoardComment;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import java.util.Collection;
import java.util.List;
import java.time.LocalDateTime;

public interface FreeBoardCommentRepository extends JpaRepository<FreeBoardComment, Long> {
    List<FreeBoardComment> findAllByPostIdOrderByCreatedAtAsc(Long postId);

    /** 글 하나의 댓글 수 — 상세 응답용. 댓글 컬렉션을 통째로 읽지 않고 count 만 한다. */
    long countByPostId(Long postId);

    /**
     * 목록 한 페이지의 댓글 수를 한 번에 센다 — [게시글 id, 건수] 행.
     * 글마다 comments 컬렉션을 읽으면 페이지당 글 수만큼 쿼리가 더 나간다.
     */
    @Query("select c.post.id, count(c) from FreeBoardComment c where c.post.id in :postIds group by c.post.id")
    List<Object[]> countByPostIds(@Param("postIds") Collection<Long> postIds);
    List<FreeBoardComment> findAllByMemberIdOrderByCreatedAtDesc(Long memberId);
    List<FreeBoardComment> findAllByMemberIdAndCreatedAtGreaterThanEqual(Long memberId, LocalDateTime from);

    /**
     * 관리자 신고 목록이 댓글 대상을 한 번에 채울 때 쓴다.
     * 소속 게시글(제목)과 작성자(닉네임)를 함께 끌어와야 해서 fetch join 한다 —
     * 둘 다 LAZY 라 그냥 조회하면 행마다 쿼리가 두 번씩 더 나간다.
     */
    @Query("select c from FreeBoardComment c join fetch c.post join fetch c.member where c.id in :ids")
    List<FreeBoardComment> findAllWithPostAndMemberByIdIn(@Param("ids") Collection<Long> ids);
}
