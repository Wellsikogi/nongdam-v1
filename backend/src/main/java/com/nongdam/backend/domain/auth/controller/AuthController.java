package com.nongdam.backend.domain.auth.controller;

import com.nongdam.backend.domain.auth.dto.*;
import com.nongdam.backend.domain.auth.service.AuthService;
import com.nongdam.backend.domain.auth.service.EmailVerificationService;
import com.nongdam.backend.global.exception.ErrorResponse;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/auth")
@RequiredArgsConstructor
public class AuthController {

    private final AuthService authService;
    private final EmailVerificationService emailVerificationService;

    @PostMapping("/email-verification/send")
    public ResponseEntity<EmailVerificationResponse> sendEmailVerification(
            @Valid @RequestBody EmailVerificationRequest request) {
        return ResponseEntity.ok(emailVerificationService.send(request.getEmail()));
    }

    @PostMapping("/email-verification/confirm")
    public ResponseEntity<EmailVerificationConfirmResponse> confirmEmailVerification(
            @Valid @RequestBody EmailVerificationConfirmRequest request) {
        return ResponseEntity.ok(emailVerificationService.confirm(request.getEmail(), request.getCode()));
    }

    /**
     * 회원가입 → 성공 시 자동 로그인(JWT 발급)
     * POST /api/auth/signup
     */
    @PostMapping("/signup")
    public ResponseEntity<LoginResponse> signup(@Valid @RequestBody SignupRequest request) {
        LoginResponse response = authService.signup(request);
        return ResponseEntity.status(HttpStatus.CREATED).body(response);
    }

    /**
     * 일반 로그인
     * POST /api/auth/login
     */
    @PostMapping("/login")
    public ResponseEntity<LoginResponse> login(@Valid @RequestBody LoginRequest request) {
        LoginResponse response = authService.login(request);
        return ResponseEntity.ok(response);
    }

    /**
     * 비밀번호 재설정 요청 (토큰 발급)
     * POST /api/auth/password-reset
     */
    @PostMapping("/password-reset")
    public ResponseEntity<PasswordResetResponse> requestPasswordReset(
            @Valid @RequestBody PasswordResetRequest request) {
        PasswordResetResponse response = authService.requestPasswordReset(request);
        return ResponseEntity.ok(response);
    }

    /**
     * 비밀번호 재설정 확인 (새 비밀번호 설정)
     * POST /api/auth/password-reset/confirm
     */
    @PostMapping("/password-reset/confirm")
    public ResponseEntity<ErrorResponse> confirmPasswordReset(
            @Valid @RequestBody PasswordResetConfirmRequest request) {
        authService.confirmPasswordReset(request);
        return ResponseEntity.ok(new ErrorResponse("비밀번호가 성공적으로 변경되었습니다."));
    }
}
