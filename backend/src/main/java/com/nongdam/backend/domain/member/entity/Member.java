package com.nongdam.backend.domain.member.entity;

import jakarta.persistence.*;
import lombok.*;
import org.hibernate.annotations.CreationTimestamp;
import org.hibernate.annotations.UpdateTimestamp;

import java.time.LocalDateTime;

@Entity
@Table(name = "members")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor
@Builder
public class Member {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    // email·nickname 의 중복 방지는 DB 의 부분 유니크 인덱스가 맡는다.
    //   uk_members_email_active    ON members(email)    WHERE is_deleted = FALSE
    //   uk_members_nickname_active ON members(nickname) WHERE is_deleted = FALSE
    // 여기에 unique = true 를 되살리면 ddl-auto=update 환경에서 Hibernate 가
    // 전역 유니크 제약을 다시 만들고, 두 번째 탈퇴 회원의 nickname '(탈퇴한 회원)' 에서
    // 충돌이 난다. (V6 마이그레이션이 전역 제약을 일부러 제거했다.)
    @Column(nullable = false, length = 100)
    private String email;

    @Column(nullable = false)
    private String password;

    @Column(nullable = false, length = 30)
    private String nickname;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 20)
    @Builder.Default
    private MemberRole role = MemberRole.USER;

    @Column(length = 20)
    private String provider; // "LOCAL", "KAKAO", "GOOGLE"

    @Column(length = 100)
    private String providerId; // 소셜 식별자


    @Column(nullable = false)
    @Builder.Default
    private boolean pushEnabled = true;

    @Column(length = 500)
    private String profileImageUrl;

    @Column(nullable = false)
    @Builder.Default
    private boolean isDeleted = false;

    private LocalDateTime deletedAt;

    @Column(name = "suspended_until")
    private LocalDateTime suspendedUntil;

    @Column(name = "suspension_reason", length = 500)
    private String suspensionReason;

    @Column(nullable = false)
    @Builder.Default
    private Long tokenVersion = 1L;

    @CreationTimestamp
    @Column(updatable = false)
    private LocalDateTime createdAt;

    @UpdateTimestamp
    private LocalDateTime updatedAt;

    public void changePassword(String encodedPassword) {
        this.password = encodedPassword;
        this.tokenVersion++;
    }

    public void changeNickname(String nickname) {
        this.nickname = nickname;
    }

    public void updateProfileImage(String profileImageUrl) {
        this.profileImageUrl = profileImageUrl;
    }

    /** 관리자 제재. 기간이 끝날 때까지 로그인과 기존 토큰 사용을 막는다. */
    public void suspend(LocalDateTime until, String reason) {
        this.suspendedUntil = until;
        this.suspensionReason = reason;
        this.tokenVersion++;
    }

    public boolean isSuspended() {
        return suspendedUntil != null && LocalDateTime.now().isBefore(suspendedUntil);
    }

    /**
     * 회원 탈퇴 (Soft Delete).
     *
     * email·nickname 을 마스킹해 활성 회원 인덱스에서 비워주고, tokenVersion 을 올려
     * 이미 발급된 JWT 를 무효화한다. 게시글·댓글은 남겨 커뮤니티 맥락을 보존한다.
     *
     * provider / providerId 는 이력 확인을 위해 일부러 지우지 않는다.
     * 대신 조회하는 쪽에서 is_deleted 를 반드시 걸러야 한다
     * (MemberRepository 는 활성 회원 전용 메서드만 노출한다).
     */
    public void withdraw() {
        this.isDeleted = true;
        this.deletedAt = LocalDateTime.now();
        this.email = "deleted_" + this.id + "@deleted.local";
        this.nickname = "(탈퇴한 회원)";
        this.profileImageUrl = null;
        this.tokenVersion++;
    }
}
