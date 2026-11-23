package com.nongdam.backend.domain.member.controller;

import com.nongdam.backend.domain.auth.dto.MemberResponse;
import com.nongdam.backend.domain.member.dto.MemberProfileUpdateRequest;
import com.nongdam.backend.domain.member.dto.PasswordChangeRequest;
import com.nongdam.backend.domain.member.dto.WithdrawRequest;
import com.nongdam.backend.domain.member.service.MemberService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;

@RestController
@RequestMapping("/api/v1/me")
@RequiredArgsConstructor
public class MemberController {

    private final MemberService memberService;

    @GetMapping
    public ResponseEntity<MemberResponse> getMe(Authentication authentication) {
        return ResponseEntity.ok(memberService.getMe(authentication));
    }

    @PatchMapping
    public ResponseEntity<MemberResponse> updateProfile(
            @Valid @RequestBody MemberProfileUpdateRequest request,
            Authentication authentication) {
        return ResponseEntity.ok(memberService.updateProfile(request, authentication));
    }

    @PostMapping(value = "/avatar", consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    public ResponseEntity<MemberResponse> uploadAvatar(
            @RequestParam("file") MultipartFile file,
            Authentication authentication) {
        return ResponseEntity.ok(memberService.uploadProfileImage(file, authentication));
    }

    @DeleteMapping("/avatar")
    public ResponseEntity<MemberResponse> deleteAvatar(Authentication authentication) {
        return ResponseEntity.ok(memberService.deleteProfileImage(authentication));
    }

    @PatchMapping("/password")
    public ResponseEntity<Void> changePassword(
            @Valid @RequestBody PasswordChangeRequest request,
            Authentication authentication) {
        memberService.changePassword(request, authentication);
        return ResponseEntity.noContent().build();
    }

    /**
     * 회원 탈퇴 (POST 표준 규격 — 프록시/CDN Request Body 유실 방어)
     */
    @PostMapping("/withdraw")
    public ResponseEntity<Void> withdraw(
            @RequestBody(required = false) WithdrawRequest request,
            Authentication authentication) {
        memberService.withdraw(request, authentication);
        return ResponseEntity.noContent().build();
    }

    /**
     * HTTP DELETE /api/v1/me 호환 지원
     */
    @DeleteMapping
    public ResponseEntity<Void> withdrawLegacy(
            @RequestBody(required = false) WithdrawRequest request,
            Authentication authentication) {
        memberService.withdraw(request, authentication);
        return ResponseEntity.noContent().build();
    }
}
