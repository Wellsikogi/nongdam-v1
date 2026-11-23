package com.nongdam.backend.global.security;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Component;
import org.springframework.util.StringUtils;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.List;

/**
 * 데이터 파이프라인 전용 서비스 계정 인증 필터.
 *
 * <p>데이터 서버(Airflow/AI)가 예측 결과를 넘길 때 쓰는 {@code /api/v1/internal/**} 는
 * 사람이 로그인해서 호출하는 API 가 아니다. 사용자 JWT 를 그대로 쓰면
 * 만료(24시간)마다 사람이 토큰을 다시 발급해 넣어줘야 해서 무인 배치에 맞지 않는다.
 * 그래서 이 경로에 한해 고정 API 키 헤더를 서비스 계정 자격증명으로 인정한다.
 *
 * <p>설계상 지킨 것
 * <ul>
 *   <li>{@code internal.api-key} 가 비어 있으면 필터 자체가 동작하지 않는다.
 *       로컬 개발과 기존 테스트는 관리자 JWT 경로를 그대로 쓴다.</li>
 *   <li>{@code /api/v1/internal/} 이외의 경로는 건드리지 않는다.
 *       키가 새더라도 관리자 API({@code /api/v1/admin/**})까지 열리지 않는다.</li>
 *   <li>키 비교는 {@link MessageDigest#isEqual}로 한다. 길이·내용이 앞에서부터
 *       얼마나 일치하는지가 응답시간에 드러나지 않게 하기 위해서다.</li>
 *   <li>이미 인증이 선 요청은 덮어쓰지 않는다.</li>
 * </ul>
 */
@Slf4j
@Component
public class InternalApiKeyFilter extends OncePerRequestFilter {

    public static final String HEADER_NAME = "PORTFOLIO_REDACTED_API_KEY_HEADER";

    private static final String INTERNAL_PATH_PREFIX = "/api/v1/internal/";
    private static final String SERVICE_ACCOUNT = "internal-pipeline";
    private static final int RECOMMENDED_MIN_LENGTH = 32;

    private final byte[] configuredKey;

    public InternalApiKeyFilter(@Value("${internal.api-key:}") String apiKey) {
        String trimmed = StringUtils.hasText(apiKey) ? apiKey.trim() : null;
        this.configuredKey = trimmed == null ? null : trimmed.getBytes(StandardCharsets.UTF_8);

        if (trimmed == null) {
            log.info("internal.api-key 미설정 — {} 는 관리자 JWT 로만 호출할 수 있습니다.",
                    INTERNAL_PATH_PREFIX);
        } else if (trimmed.length() < RECOMMENDED_MIN_LENGTH) {
            log.warn("internal.api-key 가 {}자 미만입니다. 추측 가능한 키는 관리자 권한 노출로 이어집니다.",
                    RECOMMENDED_MIN_LENGTH);
        }
    }

    /** 키가 없거나 내부 경로가 아니면 아무 일도 하지 않는다. */
    @Override
    protected boolean shouldNotFilter(HttpServletRequest request) {
        return configuredKey == null
                || !request.getRequestURI().startsWith(INTERNAL_PATH_PREFIX);
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request,
                                    HttpServletResponse response,
                                    FilterChain filterChain) throws ServletException, IOException {
        String presented = request.getHeader(HEADER_NAME);

        if (StringUtils.hasText(presented)
                && SecurityContextHolder.getContext().getAuthentication() == null) {
            if (matches(presented)) {
                SecurityContextHolder.getContext().setAuthentication(
                        new UsernamePasswordAuthenticationToken(
                                SERVICE_ACCOUNT,
                                null,
                                List.of(new SimpleGrantedAuthority("ROLE_ADMIN"))));
            } else {
                // 키를 들고 왔는데 틀렸다면 설정 불일치이거나 시도다. 뒤에서 403 이 나가지만
                // 원인을 남겨두지 않으면 데이터 서버 쪽에서 추적할 단서가 없다.
                log.warn("내부 API 키 불일치 — uri={}, remote={}",
                        request.getRequestURI(), request.getRemoteAddr());
            }
        }

        filterChain.doFilter(request, response);
    }

    private boolean matches(String presented) {
        return MessageDigest.isEqual(presented.trim().getBytes(StandardCharsets.UTF_8), configuredKey);
    }
}
