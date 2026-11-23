package com.nongdam.backend.global.security;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockFilterChain;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.context.SecurityContextHolder;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * 데이터 서버가 예측 결과를 넘길 때 쓰는 서비스 계정 키 필터 검증.
 *
 * 이 필터가 잘못 열리면 관리자 권한이 통째로 새므로, 통과 조건보다
 * 거부 조건을 더 촘촘히 확인한다.
 */
@DisplayName("InternalApiKeyFilter")
class InternalApiKeyFilterTest {

    private static final String KEY = "a1b2c3d4e5f60718293a4b5c6d7e8f90";
    private static final String INTERNAL_URI = "/api/v1/internal/products/predictions/batch";

    @AfterEach
    void clearContext() {
        SecurityContextHolder.clearContext();
    }

    private Authentication runFilter(InternalApiKeyFilter filter,
                                     String uri,
                                     String headerValue) throws Exception {
        MockHttpServletRequest request = new MockHttpServletRequest("POST", uri);
        request.setRequestURI(uri);
        if (headerValue != null) {
            request.addHeader(InternalApiKeyFilter.HEADER_NAME, headerValue);
        }
        filter.doFilter(request, new MockHttpServletResponse(), new MockFilterChain());
        return SecurityContextHolder.getContext().getAuthentication();
    }

    @Test
    @DisplayName("키가 일치하면 ROLE_ADMIN 서비스 계정으로 인증된다")
    void authenticatesWithMatchingKey() throws Exception {
        Authentication authentication =
                runFilter(new InternalApiKeyFilter(KEY), INTERNAL_URI, KEY);

        assertThat(authentication).isNotNull();
        assertThat(authentication.isAuthenticated()).isTrue();
        assertThat(authentication.getAuthorities())
                .extracting("authority")
                .containsExactly("ROLE_ADMIN");
        assertThat(authentication.getPrincipal()).isEqualTo("internal-pipeline");
    }

    @Test
    @DisplayName("키 앞부분만 같아도 거부한다")
    void rejectsPartiallyMatchingKey() throws Exception {
        assertThat(runFilter(new InternalApiKeyFilter(KEY), INTERNAL_URI, KEY.substring(0, 20)))
                .isNull();
    }

    @Test
    @DisplayName("키가 틀리면 인증하지 않는다")
    void rejectsWrongKey() throws Exception {
        assertThat(runFilter(new InternalApiKeyFilter(KEY), INTERNAL_URI, "wrong-key"))
                .isNull();
    }

    @Test
    @DisplayName("헤더가 없으면 인증하지 않는다")
    void rejectsMissingHeader() throws Exception {
        assertThat(runFilter(new InternalApiKeyFilter(KEY), INTERNAL_URI, null)).isNull();
    }

    @Test
    @DisplayName("/api/v1/internal 이외의 경로는 키가 맞아도 인증하지 않는다")
    void doesNotAuthenticateOutsideInternalPath() throws Exception {
        // 키가 유출돼도 관리자 API 까지 열리면 안 된다.
        assertThat(runFilter(new InternalApiKeyFilter(KEY), "/api/v1/admin/reports", KEY)).isNull();
        assertThat(runFilter(new InternalApiKeyFilter(KEY), "/api/v1/free-posts", KEY)).isNull();
    }

    @Test
    @DisplayName("키를 설정하지 않으면 필터가 동작하지 않는다")
    void disabledWhenKeyNotConfigured() throws Exception {
        // 로컬 개발과 기존 테스트는 관리자 JWT 경로를 그대로 쓴다.
        assertThat(runFilter(new InternalApiKeyFilter(""), INTERNAL_URI, KEY)).isNull();
        assertThat(runFilter(new InternalApiKeyFilter("   "), INTERNAL_URI, KEY)).isNull();
    }

    @Test
    @DisplayName("이미 인증된 요청은 덮어쓰지 않는다")
    void doesNotOverrideExistingAuthentication() throws Exception {
        Authentication existing = new UsernamePasswordAuthenticationToken(
                7L, null, List.of(new SimpleGrantedAuthority("ROLE_USER")));
        SecurityContextHolder.getContext().setAuthentication(existing);

        assertThat(runFilter(new InternalApiKeyFilter(KEY), INTERNAL_URI, KEY))
                .isSameAs(existing);
    }

    @Test
    @DisplayName("앞뒤 공백은 무시한다")
    void trimsSurroundingWhitespace() throws Exception {
        // .env 편집이나 헤더 전달 과정에서 붙는 공백 때문에 배치가 조용히 실패하면
        // 원인을 찾기 어렵다.
        assertThat(runFilter(new InternalApiKeyFilter("  " + KEY + "  "), INTERNAL_URI, KEY))
                .isNotNull();
        assertThat(runFilter(new InternalApiKeyFilter(KEY), INTERNAL_URI, " " + KEY + "\n"))
                .isNotNull();
    }
}
