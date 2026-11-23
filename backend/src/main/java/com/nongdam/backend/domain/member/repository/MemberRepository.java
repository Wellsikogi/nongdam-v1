package com.nongdam.backend.domain.member.repository;

import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.member.entity.MemberRole;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.Optional;

/**
 * 회원 조회는 전부 "활성 회원(is_deleted = FALSE)" 기준으로만 노출한다.
 *
 * 예전에는 findByEmail / findByProviderAndProviderId / existsByNickname 처럼
 * is_deleted 를 보지 않는 메서드가 함께 있었고, 소셜 로그인이 그것을 써서
 * 탈퇴한 회원 레코드를 찾아 토큰을 다시 발급하는 문제가 있었다.
 * 탈퇴 회원까지 봐야 하는 요구가 생기면 그때 이름에 의도를 담아
 * (예: findByEmailIncludingDeleted) 따로 추가한다.
 */
public interface MemberRepository extends JpaRepository<Member, Long> {

    Optional<Member> findByEmailAndIsDeletedFalse(String email);

    Optional<Member> findByIdAndIsDeletedFalse(Long id);

    Optional<Member> findByProviderAndProviderIdAndIsDeletedFalse(String provider, String providerId);

    boolean existsByEmailAndIsDeletedFalse(String email);

    boolean existsByNicknameAndIsDeletedFalse(String nickname);

    List<Member> findAllByRoleAndIsDeletedFalse(MemberRole role);
}
