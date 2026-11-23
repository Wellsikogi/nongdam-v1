package com.nongdam.backend.domain.community.repository;

import com.nongdam.backend.domain.community.entity.FreeBoardPost;
import com.nongdam.backend.domain.community.entity.FreeBoardPostLike;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.Collection;
import java.util.List;

public interface FreeBoardPostLikeRepository extends JpaRepository<FreeBoardPostLike, Long> {
    boolean existsByPostIdAndMemberId(Long postId, Long memberId);
    void deleteByPostIdAndMemberId(Long postId, Long memberId);
    void deleteAllByPostId(Long postId);

    /** 목록 응답의 liked 계산용 — 글 하나씩 조회하지 않도록 한 번에 걸러온다 */
    @Query("select l.post.id from FreeBoardPostLike l "
            + "where l.member.id = :memberId and l.post.id in :postIds")
    List<Long> findLikedPostIds(@Param("memberId") Long memberId,
                                @Param("postIds") Collection<Long> postIds);

    /**
     * 회원이 좋아요한 글 목록 — 마이페이지 '좋아하는 콘텐츠' 탭.
     * 정렬은 좋아요를 누른 시각이 아니라 **글 작성일 최신순**이다(게시판 목록과 같은 기준).
     */
    @Query(value = "select l.post from FreeBoardPostLike l "
            + "where l.member.id = :memberId order by l.post.createdAt desc",
            countQuery = "select count(l) from FreeBoardPostLike l where l.member.id = :memberId")
    Page<FreeBoardPost> findLikedPostsByMemberId(@Param("memberId") Long memberId,
                                                 Pageable pageable);

    @Query(value = "select l.post from FreeBoardPostLike l "
            + "where l.member.id = :memberId and l.post.isBlinded = false "
            + "order by l.post.createdAt desc",
            countQuery = "select count(l) from FreeBoardPostLike l "
                    + "where l.member.id = :memberId and l.post.isBlinded = false")
    Page<FreeBoardPost> findVisibleLikedPostsByMemberId(@Param("memberId") Long memberId,
                                                        Pageable pageable);
}
