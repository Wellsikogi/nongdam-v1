package com.nongdam.backend.global.security;

import io.jsonwebtoken.*;
import io.jsonwebtoken.security.Keys;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import javax.crypto.SecretKey;
import java.nio.charset.StandardCharsets;
import java.util.Date;
import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.member.entity.MemberRole;

@Component
public class JwtTokenProvider {

    /** 토큰 버전 클레임 이름 — 비밀번호 변경/탈퇴 시 기존 토큰을 끊는 데 쓴다. */
    public static final String CLAIM_TOKEN_VERSION = "tv";

    private final SecretKey key;
    private final long expirationMs;

    public JwtTokenProvider(
            @Value("${jwt.secret}") String secret,
            @Value("${jwt.expiration-ms}") long expirationMs) {
        this.key = Keys.hmacShaKeyFor(secret.getBytes(StandardCharsets.UTF_8));
        this.expirationMs = expirationMs;
    }

    /**
     * JWT 토큰 생성 — 회원 엔티티를 그대로 받는 단일 진입점.
     *
     * tokenVersion 을 반드시 실어야 세션 무효화가 동작하므로, 개별 필드를 받는
     * 오버로드를 두지 않는다. (예전에는 필드를 하나씩 받다가 tokenVersion 을
     * 빼먹어 비밀번호를 바꿔도 기존 토큰이 만료까지 살아 있었다.)
     */
    public String createToken(Member member) {
        Date now = new Date();
        Date expiry = new Date(now.getTime() + expirationMs);

        MemberRole role = member.getRole() == null ? MemberRole.USER : member.getRole();
        long tokenVersion = member.getTokenVersion() == null ? 1L : member.getTokenVersion();

        return Jwts.builder()
                .subject(String.valueOf(member.getId()))
                .claim("email", member.getEmail())
                .claim("nickname", member.getNickname())
                .claim("role", role.name())
                .claim(CLAIM_TOKEN_VERSION, tokenVersion)
                .issuedAt(now)
                .expiration(expiry)
                .signWith(key)
                .compact();
    }

    /**
     * 토큰에서 memberId 추출
     */
    public Long getMemberIdFromToken(String token) {
        Claims claims = parseClaims(token);
        return Long.parseLong(claims.getSubject());
    }

    public String getEmailFromToken(String token) {
        Claims claims = parseClaims(token);
        return claims.get("email", String.class);
    }

    public String getNicknameFromToken(String token) {
        Claims claims = parseClaims(token);
        return claims.get("nickname", String.class);
    }

    public String getRoleFromToken(String token) {
        return parseClaims(token).get("role", String.class);
    }

    /**
     * 토큰에 실린 tokenVersion. 클레임이 없는 구버전 토큰이면 null 을 돌려주고,
     * 그 경우 인증 필터가 거부한다(재로그인 유도).
     *
     * JJWT 는 작은 정수를 Integer 로 담을 수 있어 Long.class 로 직접 꺼내면 깨진다.
     */
    public Long getTokenVersionFromToken(String token) {
        Object value = parseClaims(token).get(CLAIM_TOKEN_VERSION);
        return value instanceof Number number ? number.longValue() : null;
    }

    /**
     * 토큰 유효성 검증 (서명·만료)
     */
    public boolean validateToken(String token) {
        try {
            parseClaims(token);
            return true;
        } catch (JwtException | IllegalArgumentException e) {
            return false;
        }
    }

    private Claims parseClaims(String token) {
        return Jwts.parser()
                .verifyWith(key)
                .build()
                .parseSignedClaims(token)
                .getPayload();
    }
}
