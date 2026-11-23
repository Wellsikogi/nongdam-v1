package com.nongdam.backend.domain.auth.service;

import com.nongdam.backend.domain.auth.dto.*;
import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.member.entity.PasswordResetToken;
import com.nongdam.backend.domain.member.repository.MemberRepository;
import com.nongdam.backend.domain.member.repository.PasswordResetTokenRepository;
import com.nongdam.backend.global.exception.*;
import com.nongdam.backend.global.security.JwtTokenProvider;
import lombok.RequiredArgsConstructor;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.UUID;

@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class AuthService {

    private final MemberRepository memberRepository;
    private final PasswordResetTokenRepository resetTokenRepository;
    private final PasswordEncoder passwordEncoder;
    private final JwtTokenProvider jwtTokenProvider;
    private final EmailService emailService;
    private final EmailVerificationService emailVerificationService;

    // ──────────────────────────────────────────────
    // 1. 회원가입
    // ──────────────────────────────────────────────
    @Transactional
    public LoginResponse signup(SignupRequest request) {
        String email = emailVerificationService.normalizeEmail(request.getEmail());
        // 이메일 중복 검사 (활성 회원 기준)
        if (memberRepository.existsByEmailAndIsDeletedFalse(email)) {
            throw new DuplicateEmailException();
        }

        // 닉네임 중복 검사 (활성 회원 기준)
        if (memberRepository.existsByNicknameAndIsDeletedFalse(request.getNickname())) {
            throw new DuplicateNicknameException();
        }

        emailVerificationService.consumeForSignup(email, request.getEmailVerificationToken());

        // 비밀번호 BCrypt 해싱 후 저장
        // provider 를 비워두면 "자체 가입"이 null 과 "LOCAL" 두 가지로 갈려 분기마다 실수가 난다.
        // (시드 계정은 'LOCAL', 가입 계정은 null 이었다) 가입 시점에 못박아 한 가지로 만든다.
        Member member = Member.builder()
                .email(email)
                .password(passwordEncoder.encode(request.getPassword()))
                .nickname(request.getNickname().trim())
                .provider("LOCAL")
                .build();

        memberRepository.save(member);

        // 회원가입 후 자동 로그인 (JWT 발급)
        String token = jwtTokenProvider.createToken(member);

        return LoginResponse.builder()
                .accessToken(token)
                .user(MemberResponse.from(member))
                .build();
    }

    // ──────────────────────────────────────────────
    // 2. 일반 로그인
    // ──────────────────────────────────────────────
    public LoginResponse login(LoginRequest request) {
        // 활성 회원만 로그인 허용
        Member member = memberRepository.findByEmailAndIsDeletedFalse(request.getEmail())
                .orElseThrow(InvalidCredentialsException::new);

        // 비밀번호 검증
        if (!passwordEncoder.matches(request.getPassword(), member.getPassword())) {
            throw new InvalidCredentialsException();
        }

        if (member.isSuspended()) {
            throw new MemberSuspendedException(member.getSuspendedUntil());
        }

        // JWT 발급
        String token = jwtTokenProvider.createToken(member);

        return LoginResponse.builder()
                .accessToken(token)
                .user(MemberResponse.from(member))
                .build();
    }

    // ──────────────────────────────────────────────
    // 3. 비밀번호 재설정 요청 (토큰 발급)
    // ──────────────────────────────────────────────
    @Transactional
    public PasswordResetResponse requestPasswordReset(PasswordResetRequest request) {
        Member member = memberRepository.findByEmailAndIsDeletedFalse(request.getEmail())
                .orElseThrow(() -> new InvalidTokenException("해당 이메일로 가입된 계정이 없습니다."));

        // UUID 기반 1회용 토큰 생성 (30분 만료)
        String resetToken = UUID.randomUUID().toString();

        PasswordResetToken tokenEntity = PasswordResetToken.builder()
                .token(resetToken)
                .member(member)
                .expiresAt(LocalDateTime.now().plusMinutes(30))
                .build();

        resetTokenRepository.save(tokenEntity);

        // 이메일 발송
        emailService.sendPasswordResetEmail(member.getEmail(), resetToken);

        return PasswordResetResponse.builder()
                .resetToken("") // 프론트에 직접 반환하지 않고 이메일로 전송됨
                .message("이메일로 비밀번호 재설정 링크가 전송되었습니다. 이메일을 확인해 주세요.")
                .build();
    }

    // ──────────────────────────────────────────────
    // 4. 비밀번호 재설정 확인 (새 비밀번호 설정)
    // ──────────────────────────────────────────────
    @Transactional
    public void confirmPasswordReset(PasswordResetConfirmRequest request) {
        // 토큰 유효성 확인
        PasswordResetToken resetToken = resetTokenRepository
                .findByTokenAndUsedFalse(request.getToken())
                .orElseThrow(() -> new InvalidTokenException("유효하지 않은 재설정 토큰입니다."));

        // 만료 확인
        if (resetToken.isExpired()) {
            throw new InvalidTokenException("재설정 토큰이 만료되었습니다. 다시 요청해주세요.");
        }

        // 새 비밀번호로 변경
        Member member = resetToken.getMember();
        member.changePassword(passwordEncoder.encode(request.getNewPassword()));

        // 토큰 사용 처리
        resetToken.markUsed();
    }
}
