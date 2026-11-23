package com.nongdam.backend.global.security;

import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.member.repository.MemberRepository;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Component;
import org.springframework.util.StringUtils;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.util.Collections;
import java.util.Optional;

/**
 * JWT 인증 필터.
 *
 * 서명·만료만 보고 통과시키면 안 된다. 두 가지를 DB 로 한 번 더 확인한다.
 *  1) 탈퇴 회원(is_deleted = TRUE) 차단
 *     — 예전에는 MemberService.current() 에만 검사가 있어서, 탈퇴한 회원이 남은
 *       토큰으로 게시판·댓글·건의사항을 계속 쓸 수 있었다.
 *  2) tokenVersion 일치 확인
 *     — 비밀번호 변경/탈퇴 시 tokenVersion 이 올라간다. 이 대조가 없으면 기존
 *       토큰이 만료(24시간)까지 살아남아 계정 탈취 대응이 불가능하다.
 *
 * 토큰이 없는 요청(정적 리소스, 공개 API)은 DB 를 건드리지 않는다.
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class JwtAuthenticationFilter extends OncePerRequestFilter {

    private static final String AUTHORIZATION_HEADER = "Authorization";
    private static final String BEARER_PREFIX = "Bearer ";

    private final JwtTokenProvider jwtTokenProvider;
    private final MemberRepository memberRepository;

    @Override
    protected void doFilterInternal(HttpServletRequest request,
                                    HttpServletResponse response,
                                    FilterChain filterChain) throws ServletException, IOException {
        String token = resolveToken(request);

        if (StringUtils.hasText(token) && jwtTokenProvider.validateToken(token)) {
            authenticate(token).ifPresent(member -> {
                UsernamePasswordAuthenticationToken authentication =
                        new UsernamePasswordAuthenticationToken(
                                member.getId(),
                                null,
                                member.getRole() == null
                                        ? Collections.emptyList()
                                        : Collections.singletonList(
                                                new SimpleGrantedAuthority("ROLE_" + member.getRole().name())));
                SecurityContextHolder.getContext().setAuthentication(authentication);
            });
        }

        filterChain.doFilter(request, response);
    }

    /**
     * 토큰이 가리키는 활성 회원을 찾고 tokenVersion 까지 맞는지 확인한다.
     * 하나라도 어긋나면 빈 값을 돌려주어 인증을 세우지 않는다(→ 401).
     */
    private Optional<Member> authenticate(String token) {
        try {
            Long memberId = jwtTokenProvider.getMemberIdFromToken(token);
            Long tokenVersion = jwtTokenProvider.getTokenVersionFromToken(token);

            // tv 클레임이 없는 구버전 토큰은 거부한다. 배포 직후 한 번 재로그인이
            // 필요하지만, 무효화 대상 토큰을 통과시키는 쪽이 훨씬 위험하다.
            if (tokenVersion == null) {
                log.debug("tokenVersion 클레임이 없는 토큰 — 재로그인 필요: memberId={}", memberId);
                return Optional.empty();
            }

            return memberRepository.findByIdAndIsDeletedFalse(memberId)
                    .filter(member -> !member.isSuspended())
                    .filter(member -> tokenVersion.equals(
                            member.getTokenVersion() == null ? 1L : member.getTokenVersion()));
        } catch (Exception e) {
            log.debug("토큰 인증 처리 실패: {}", e.getMessage());
            return Optional.empty();
        }
    }

    /**
     * Authorization 헤더에서 "Bearer " 접두사를 제거하고 토큰 문자열만 추출
     */
    private String resolveToken(HttpServletRequest request) {
        String bearer = request.getHeader(AUTHORIZATION_HEADER);
        if (StringUtils.hasText(bearer) && bearer.startsWith(BEARER_PREFIX)) {
            return bearer.substring(BEARER_PREFIX.length());
        }
        return null;
    }
}
