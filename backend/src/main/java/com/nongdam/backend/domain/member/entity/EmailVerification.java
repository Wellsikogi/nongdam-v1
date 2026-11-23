package com.nongdam.backend.domain.member.entity;

import jakarta.persistence.*;
import lombok.*;
import org.hibernate.annotations.CreationTimestamp;
import org.hibernate.annotations.UpdateTimestamp;

import java.time.LocalDateTime;

@Entity
@Table(name = "email_verifications", uniqueConstraints = @UniqueConstraint(
        name = "uk_email_verifications_email", columnNames = "email"))
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor
@Builder
public class EmailVerification {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false, length = 100)
    private String email;

    /** 인증번호 원문은 저장하지 않고 SHA-256 해시만 보관합니다. */
    @Column(nullable = false, length = 64)
    private String codeHash;

    /** 인증번호 확인 뒤 회원가입 요청에 사용할 임시 토큰의 해시 */
    @Column(length = 64)
    private String verificationTokenHash;

    @Column
    private LocalDateTime verificationTokenExpiresAt;

    @Column(nullable = false)
    @Builder.Default
    private boolean verified = false;

    @Column(nullable = false)
    private LocalDateTime expiresAt;

    @Column(nullable = false)
    private LocalDateTime lastSentAt;

    @Column(nullable = false)
    @Builder.Default
    private boolean used = false;

    @CreationTimestamp
    @Column(nullable = false, updatable = false)
    private LocalDateTime createdAt;

    @UpdateTimestamp
    @Column(nullable = false)
    private LocalDateTime updatedAt;

    public void issue(String codeHash, LocalDateTime expiresAt, LocalDateTime sentAt) {
        this.codeHash = codeHash;
        this.verificationTokenHash = null;
        this.verificationTokenExpiresAt = null;
        this.expiresAt = expiresAt;
        this.lastSentAt = sentAt;
        this.used = false;
        this.verified = false;
    }

    public boolean canResendAt(LocalDateTime now) {
        return !now.isBefore(lastSentAt.plusSeconds(10));
    }

    public boolean isExpiredAt(LocalDateTime now) {
        return now.isAfter(expiresAt);
    }

    public boolean matches(String codeHash) {
        return !verified && this.codeHash.equals(codeHash);
    }

    public void markVerified(String tokenHash, LocalDateTime tokenExpiresAt) {
        this.verificationTokenHash = tokenHash;
        this.verificationTokenExpiresAt = tokenExpiresAt;
        this.verified = true;
    }

    public boolean matchesVerificationToken(String tokenHash) {
        return verified && verificationTokenHash != null && verificationTokenHash.equals(tokenHash);
    }

    public boolean isVerificationTokenExpiredAt(LocalDateTime now) {
        return verificationTokenExpiresAt == null || now.isAfter(verificationTokenExpiresAt);
    }

    public void markUsed() {
        this.used = true;
    }
}
