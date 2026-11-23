package com.nongdam.backend.domain.favorite.repository;

import com.nongdam.backend.domain.favorite.entity.FavoriteProduct;
import com.nongdam.backend.domain.member.entity.Member;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.List;
import java.util.Optional;

public interface FavoriteProductRepository extends JpaRepository<FavoriteProduct, Long> {
    List<FavoriteProduct> findAllByMemberIdOrderByCreatedAtDesc(Long memberId);
    Optional<FavoriteProduct> findByMemberIdAndProductId(Long memberId, Long productId);
    boolean existsByMemberIdAndProductId(Long memberId, Long productId);

    /**
     * 이 품목을 관심 등록한 활성 회원들 — 가격 변동 알림을 보낼 대상.
     *
     * FavoriteProduct 를 받아 와서 getMember() 를 하나씩 호출하면 회원 수만큼
     * 추가 쿼리가 나가므로(LAZY), 처음부터 회원만 뽑는다.
     */
    @Query("""
            select f.member from FavoriteProduct f
             where f.product.id = :productId
               and f.member.isDeleted = false
            """)
    List<Member> findNotifiableMembersByProductId(@Param("productId") Long productId);
}
