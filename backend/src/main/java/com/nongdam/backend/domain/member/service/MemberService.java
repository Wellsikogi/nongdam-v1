package com.nongdam.backend.domain.member.service;

import com.nongdam.backend.domain.auth.dto.MemberResponse;
import com.nongdam.backend.domain.member.dto.MemberProfileUpdateRequest;
import com.nongdam.backend.domain.member.dto.PasswordChangeRequest;
import com.nongdam.backend.domain.member.dto.WithdrawRequest;
import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.member.repository.MemberRepository;
import com.nongdam.backend.domain.member.repository.PasswordResetTokenRepository;
import com.nongdam.backend.global.exception.DuplicateNicknameException;
import com.nongdam.backend.global.storage.FileStorageService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.springframework.util.StringUtils;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.server.ResponseStatusException;

@Slf4j
@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class MemberService {

    private final MemberRepository memberRepository;
    private final PasswordResetTokenRepository resetTokenRepository;
    private final PasswordEncoder passwordEncoder;
    private final FileStorageService fileStorageService;

    public MemberResponse getMe(Authentication authentication) {
        return MemberResponse.from(current(authentication));
    }

    /**
     * 닉네임 변경 — 중복 검증 후 변경
     */
    @Transactional
    public MemberResponse updateProfile(MemberProfileUpdateRequest request,
                                        Authentication authentication) {
        Member member = current(authentication);

        if (!member.getNickname().equals(request.getNickname())
                && memberRepository.existsByNicknameAndIsDeletedFalse(request.getNickname())) {
            throw new DuplicateNicknameException();
        }

        member.changeNickname(request.getNickname());
        return MemberResponse.from(member);
    }

    /**
     * 프로필 사진 업로드
     * - 파일 저장 후 DB 반영
     * - 트랜잭션 성공 시 기존 파일 삭제, 롤백 시 신규 파일 즉시 삭제 (고아 파일 방지)
     */
    @Transactional
    public MemberResponse uploadProfileImage(MultipartFile file, Authentication authentication) {
        Member member = current(authentication);

        String oldProfileImageUrl = member.getProfileImageUrl();
        String newProfileImageUrl = fileStorageService.storeFile(file, "avatars");

        if (TransactionSynchronizationManager.isSynchronizationActive()) {
            TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
                @Override
                public void afterCommit() {
                    if (StringUtils.hasText(oldProfileImageUrl)) {
                        fileStorageService.deleteFile(oldProfileImageUrl);
                    }
                }

                @Override
                public void afterCompletion(int status) {
                    if (status == TransactionSynchronization.STATUS_ROLLED_BACK) {
                        log.warn("프로필 이미지 업데이트 롤백 감지 -> 신규 저장 파일 정리: {}", newProfileImageUrl);
                        fileStorageService.deleteFile(newProfileImageUrl);
                    }
                }
            });
        }

        member.updateProfileImage(newProfileImageUrl);
        return MemberResponse.from(member);
    }

    /**
     * 프로필 사진 삭제 (기본 이미지로 초기화)
     */
    @Transactional
    public MemberResponse deleteProfileImage(Authentication authentication) {
        Member member = current(authentication);

        String oldProfileImageUrl = member.getProfileImageUrl();
        if (StringUtils.hasText(oldProfileImageUrl)) {
            if (TransactionSynchronizationManager.isSynchronizationActive()) {
                TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
                    @Override
                    public void afterCommit() {
                        fileStorageService.deleteFile(oldProfileImageUrl);
                    }
                });
            }
        }

        member.updateProfileImage(null);
        return MemberResponse.from(member);
    }

    /**
     * 로그인 상태 비밀번호 변경
     * - 소셜 로그인 계정 차단
     * - 현재 비밀번호 일치 확인
     * - 새 비밀번호 기존과 동일 여부 확인
     * - 비밀번호 암호화 저장 및 tokenVersion 증가
     */
    @Transactional
    public void changePassword(PasswordChangeRequest request, Authentication authentication) {
        Member member = current(authentication);

        if (isSocialAccount(member)) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "소셜 로그인 회원은 비밀번호를 변경할 수 없습니다.");
        }

        if (!passwordEncoder.matches(request.currentPassword(), member.getPassword())) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "현재 비밀번호가 일치하지 않습니다.");
        }

        if (passwordEncoder.matches(request.newPassword(), member.getPassword())) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "새 비밀번호는 현재 비밀번호와 달라야 합니다.");
        }

        member.changePassword(passwordEncoder.encode(request.newPassword()));
        resetTokenRepository.deleteByMemberId(member.getId());
        log.info("회원 비밀번호 변경 완료: memberId={}", member.getId());
    }

    /**
     * 회원 탈퇴 (Soft Delete)
     * - 로컬 계정: 비밀번호 재확인 필수
     * - 소셜 계정: 비밀번호 확인 생략
     * - 프로필 이미지 디스크 정리
     * - isDeleted=true, email 마스킹, nickname 탈퇴 표시
     */
    @Transactional
    public void withdraw(WithdrawRequest request, Authentication authentication) {
        Member member = current(authentication);

        if (!isSocialAccount(member)) {
            if (request == null || !StringUtils.hasText(request.password())
                    || !passwordEncoder.matches(request.password(), member.getPassword())) {
                throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "비밀번호가 일치하지 않습니다.");
            }
        }

        String profileImageUrl = member.getProfileImageUrl();
        if (StringUtils.hasText(profileImageUrl)) {
            if (TransactionSynchronizationManager.isSynchronizationActive()) {
                TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
                    @Override
                    public void afterCommit() {
                        fileStorageService.deleteFile(profileImageUrl);
                    }
                });
            }
        }

        member.withdraw();
        resetTokenRepository.deleteByMemberId(member.getId());
        log.info("회원 탈퇴(Soft Delete) 완료: memberId={}", member.getId());
    }

    private boolean isSocialAccount(Member member) {
        return member.getProvider() != null && !member.getProvider().equalsIgnoreCase("LOCAL");
    }

    public Member current(Authentication authentication) {
        if (authentication == null || !(authentication.getPrincipal() instanceof Long memberId)) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "로그인이 필요합니다.");
        }
        Member member = memberRepository.findById(memberId)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.UNAUTHORIZED, "회원 정보를 찾을 수 없습니다."));

        if (member.isDeleted()) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "탈퇴한 회원입니다.");
        }
        return member;
    }
}
