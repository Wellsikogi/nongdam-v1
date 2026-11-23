package com.nongdam.backend.domain.auth.dto;

import com.nongdam.backend.domain.member.entity.Member;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Getter;

/**
 * 프론트엔드 User 타입과 1:1 매칭
 * { id: string, nickname: string, avatarUrl?: string, provider?: 'local' | 'kakao' | 'google', role: 'USER' | 'ADMIN' }
 */
@Getter
@AllArgsConstructor
@Builder
public class MemberResponse {

    private String id;         // email을 id로 사용 (프론트 User.id와 매칭)
    /**
     * 회원의 숫자 PK.
     *
     * <p>{@code id} 는 이메일이라 게시글·댓글의 {@code authorId}(= members.id 를 문자열로 담은 값)
     * 와 맞댈 수 없다. 그래서 화면이 "이 글을 쓴 사람이 나인가" 를 판별할 공통 키가 없었고,
     * 닉네임 비교로 우회하고 있었다 — 닉네임은 사용자가 바꿀 수 있어 소유권 판정 키로는 불안하다.
     *
     * <p>기존 {@code id}(이메일)는 여러 화면이 이미 쓰고 있어 그대로 두고 필드만 늘렸다.
     */
    private Long memberId;
    private String nickname;
    private String avatarUrl;  // 현재 null (추후 프로필 이미지 기능 추가 시 사용)

    /**
     * 로그인 수단 — "local" / "kakao" / "google".
     * 프론트는 이 값으로 소셜 계정의 이메일·비밀번호 변경을 잠그므로 표기를 반드시 맞춰야 한다.
     * Member.provider 는 "KAKAO" 처럼 대문자로 저장되고 일반 가입은 아예 null 이라,
     * 여기서 소문자로 정규화하고 null 은 "local" 로 채운다.
     */
    private String provider;
    private String role;

    public static MemberResponse from(Member member) {
        return MemberResponse.builder()
                .id(member.getEmail())
                .memberId(member.getId())
                .nickname(member.getNickname())
                .avatarUrl(member.getProfileImageUrl())
                .provider(normalizeProvider(member.getProvider()))
                .role(member.getRole().name())
                .build();
    }

    private static String normalizeProvider(String provider) {
        return provider == null || provider.isBlank() ? "local" : provider.toLowerCase();
    }
}
