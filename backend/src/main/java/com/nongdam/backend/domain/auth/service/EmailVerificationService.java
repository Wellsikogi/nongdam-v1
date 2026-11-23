package com.nongdam.backend.domain.auth.service;

import com.nongdam.backend.domain.auth.dto.EmailVerificationConfirmResponse;
import com.nongdam.backend.domain.auth.dto.EmailVerificationResponse;
import com.nongdam.backend.domain.member.entity.EmailVerification;
import com.nongdam.backend.domain.member.repository.EmailVerificationRepository;
import com.nongdam.backend.domain.member.repository.MemberRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.time.Duration;
import java.time.LocalDateTime;
import java.util.HexFormat;
import java.util.Locale;
import java.util.UUID;

@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class EmailVerificationService {

    private static final int CODE_LENGTH = 6;
    private static final int CODE_EXPIRE_MINUTES = 10;
    private static final int RESEND_WAIT_SECONDS = 10;
    private static final SecureRandom RANDOM = new SecureRandom();

    private final EmailVerificationRepository verificationRepository;
    private final MemberRepository memberRepository;
    private final EmailService emailService;

    @Transactional
    public EmailVerificationResponse send(String rawEmail) {
        String email = normalizeEmail(rawEmail);
        if (memberRepository.existsByEmailAndIsDeletedFalse(email)) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "이미 가입된 이메일입니다.");
        }

        LocalDateTime now = LocalDateTime.now();
        EmailVerification verification = verificationRepository.findByEmail(email).orElse(null);
        if (verification != null && !verification.canResendAt(now)) {
            long elapsed = Duration.between(verification.getLastSentAt(), now).getSeconds();
            int remaining = Math.max(1, RESEND_WAIT_SECONDS - (int) elapsed);
            throw new ResponseStatusException(
                    HttpStatus.TOO_MANY_REQUESTS,
                    "인증번호는 " + remaining + "초 후에 다시 요청할 수 있습니다.");
        }

        String code = String.format("%0" + CODE_LENGTH + "d", RANDOM.nextInt(1_000_000));
        if (verification == null) {
            verification = EmailVerification.builder()
                    .email(email)
                    .codeHash(hash(code))
                    .expiresAt(now.plusMinutes(CODE_EXPIRE_MINUTES))
                    .lastSentAt(now)
                    .build();
        } else {
            // 재발송하면 이전 인증번호는 즉시 폐기하고 새 번호만 유효하게 둡니다.
            verification.issue(hash(code), now.plusMinutes(CODE_EXPIRE_MINUTES), now);
        }
        verificationRepository.save(verification);
        emailService.sendEmailVerificationCode(email, code);

        return new EmailVerificationResponse(
                "인증번호를 이메일로 전송했습니다.", RESEND_WAIT_SECONDS);
    }

    @Transactional
    public EmailVerificationConfirmResponse confirm(String rawEmail, String code) {
        String email = normalizeEmail(rawEmail);
        EmailVerification verification = verificationRepository.findByEmail(email)
                .orElseThrow(this::invalidCode);
        LocalDateTime now = LocalDateTime.now();
        if (verification.isUsed() || verification.isExpiredAt(now) || !verification.matches(hash(code))) {
            throw invalidCode();
        }
        String token = UUID.randomUUID().toString();
        verification.markVerified(hash(token), verification.getExpiresAt());
        return new EmailVerificationConfirmResponse("이메일 인증이 완료되었습니다.", token);
    }

    @Transactional
    public void consumeForSignup(String rawEmail, String verificationToken) {
        String email = normalizeEmail(rawEmail);
        EmailVerification verification = verificationRepository.findByEmail(email)
                .orElseThrow(this::invalidCode);
        LocalDateTime now = LocalDateTime.now();
        if (verification.isUsed()
                || !verification.matchesVerificationToken(hash(verificationToken))
                || verification.isVerificationTokenExpiredAt(now)) {
            throw invalidCode();
        }
        verification.markUsed();
    }

    public String normalizeEmail(String rawEmail) {
        return rawEmail == null ? "" : rawEmail.trim().toLowerCase(Locale.ROOT);
    }

    private ResponseStatusException invalidCode() {
        return new ResponseStatusException(
                HttpStatus.BAD_REQUEST, "인증번호가 올바르지 않거나 만료되었습니다.");
    }

    public static String hash(String value) {
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            return HexFormat.of().formatHex(digest.digest(value.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("인증번호 암호화에 실패했습니다.", e);
        }
    }
}
