package com.nongdam.backend.domain.community.repository;

import com.nongdam.backend.domain.community.entity.FreeBoardPost;
import com.nongdam.backend.domain.member.entity.MemberRole;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.Collection;
import java.util.List;
import java.time.LocalDateTime;

public interface FreeBoardPostRepository extends JpaRepository<FreeBoardPost, Long> {
    Page<FreeBoardPost> findAllByMemberIdOrderByUpdatedAtDesc(Long memberId, Pageable pageable);
    Page<FreeBoardPost> findAllByOrderByCreatedAtDesc(Pageable pageable);
    Page<FreeBoardPost> findAllByOrderByUpdatedAtDesc(Pageable pageable);
    List<FreeBoardPost> findAllByOrderByLikeCountDescUpdatedAtDesc(Pageable pageable);
    Page<FreeBoardPost> findAllByIsBlindedFalseOrderByUpdatedAtDesc(Pageable pageable);
    List<FreeBoardPost> findAllByIsBlindedFalseOrderByLikeCountDescUpdatedAtDesc(Pageable pageable);
    Page<FreeBoardPost> findAllByIsBlindedFalseOrderByCreatedAtDesc(Pageable pageable);
    List<FreeBoardPost> findAllByMemberIdAndCreatedAtGreaterThanEqual(Long memberId, LocalDateTime from);

    /*
     * 공지 = 관리자(ROLE ADMIN)가 쓴 글. 별도 플래그 없이 작성자 역할로 가른다.
     * 최신 · 인기 목록은 공지를 빼고(공지 섹션이 따로 있다), 검색은 공지도 찾히게 그대로 둔다.
     * 블라인드 글은 관리자 시점 목록에만 남는다 — 기존 파생 메서드와 같은 규칙.
     */
    @Query("select p from FreeBoardPost p join fetch p.member m where m.role = :role and p.isBlinded = false order by p.updatedAt desc")
    List<FreeBoardPost> findNotices(@Param("role") MemberRole role, Pageable pageable);

    @Query("select p from FreeBoardPost p where p.member.role <> :role order by p.updatedAt desc")
    Page<FreeBoardPost> findAllExcludingRoleOrderByUpdatedAtDesc(@Param("role") MemberRole role, Pageable pageable);

    @Query("select p from FreeBoardPost p where p.member.role <> :role and p.isBlinded = false order by p.updatedAt desc")
    Page<FreeBoardPost> findVisibleExcludingRoleOrderByUpdatedAtDesc(@Param("role") MemberRole role, Pageable pageable);

    @Query("select p from FreeBoardPost p where p.member.role <> :role order by p.likeCount desc, p.updatedAt desc")
    List<FreeBoardPost> findAllExcludingRoleOrderByLikeCountDesc(@Param("role") MemberRole role, Pageable pageable);

    @Query("select p from FreeBoardPost p where p.member.role <> :role and p.isBlinded = false order by p.likeCount desc, p.updatedAt desc")
    List<FreeBoardPost> findVisibleExcludingRoleOrderByLikeCountDesc(@Param("role") MemberRole role, Pageable pageable);

    /**
     * 관리자 신고 목록이 게시글 대상을 한 번에 채울 때 쓴다.
     * 작성자 닉네임까지 필요해 fetch join 한다 (member 는 LAZY).
     */
    @Query("select p from FreeBoardPost p join fetch p.member where p.id in :ids")
    List<FreeBoardPost> findAllWithMemberByIdIn(@Param("ids") Collection<Long> ids);

    /**
     * 검색어가 있는 목록 조회. 카테고리(field)에 따라 대조 대상만 달라지고 정렬·페이징은 동일하다.
     * keyword 는 소문자 + %...% (부분 일치), exact 는 소문자 원문(완전 일치)이다.
     * 작성자만 완전 일치인 이유: "testuser" 를 찾을 때 "testuser2" 까지 걸리면
     * 특정 사람의 글만 모아보려는 목적이 깨진다.
     */
    @Query(value = """
            select p from FreeBoardPost p
            where (:field = 'TITLE'         and lower(p.title) like :keyword)
               or (:field = 'AUTHOR'        and lower(p.member.nickname) = :exact)
               or (:field = 'CONTENT'       and lower(p.content) like :keyword)
               or (:field = 'TITLE_CONTENT' and (lower(p.title) like :keyword or lower(p.content) like :keyword))
            order by p.updatedAt desc
            """,
            countQuery = """
            select count(p) from FreeBoardPost p
            where (:field = 'TITLE'         and lower(p.title) like :keyword)
               or (:field = 'AUTHOR'        and lower(p.member.nickname) = :exact)
               or (:field = 'CONTENT'       and lower(p.content) like :keyword)
               or (:field = 'TITLE_CONTENT' and (lower(p.title) like :keyword or lower(p.content) like :keyword))
            """)
    Page<FreeBoardPost> search(@Param("field") String field,
                               @Param("keyword") String keyword,
                               @Param("exact") String exact,
                               Pageable pageable);

    @Query(value = """
            select p from FreeBoardPost p
            where p.isBlinded = false
              and ((:field = 'TITLE'         and lower(p.title) like :keyword)
               or (:field = 'AUTHOR'        and lower(p.member.nickname) = :exact)
               or (:field = 'CONTENT'       and lower(p.content) like :keyword)
               or (:field = 'TITLE_CONTENT' and (lower(p.title) like :keyword or lower(p.content) like :keyword)))
            order by p.updatedAt desc
            """,
            countQuery = """
            select count(p) from FreeBoardPost p
            where p.isBlinded = false
              and ((:field = 'TITLE'         and lower(p.title) like :keyword)
               or (:field = 'AUTHOR'        and lower(p.member.nickname) = :exact)
               or (:field = 'CONTENT'       and lower(p.content) like :keyword)
               or (:field = 'TITLE_CONTENT' and (lower(p.title) like :keyword or lower(p.content) like :keyword)))
            """)
    Page<FreeBoardPost> searchVisible(@Param("field") String field,
                                      @Param("keyword") String keyword,
                                      @Param("exact") String exact,
                                      Pageable pageable);
}
