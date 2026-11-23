package com.nongdam.backend.domain.auth.controller;

import com.nongdam.backend.domain.auth.service.OAuth2Service;
import com.nongdam.backend.global.security.JwtTokenProvider;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.test.util.ReflectionTestUtils;

import java.net.URI;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.verify;

@ExtendWith(MockitoExtension.class)
class OAuth2ControllerTest {

    @Mock
    private OAuth2Service oAuth2Service;

    @Mock
    private JwtTokenProvider jwtTokenProvider;

    @InjectMocks
    private OAuth2Controller oAuth2Controller;

    private final String customRedirectUrl = "http://service.example.invalid/oauth/callback";
    private final String customLoginUrl = "http://service.example.invalid/login";

    @BeforeEach
    void setUp() {
        ReflectionTestUtils.setField(oAuth2Controller, "frontendRedirectUrl", customRedirectUrl);
        ReflectionTestUtils.setField(oAuth2Controller, "frontendLoginUrl", customLoginUrl);
    }

    @Test
    @DisplayName("소셜 로그인 인가 URL 요청 시 제공자 인증 페이지(302)로 리다이렉트된다.")
    void redirectToProvider_success() {
        // given
        String provider = "kakao";
        String mockAuthUrl = "https://kauth.kakao.com/oauth/authorize?client_id=xxx";
        given(oAuth2Service.getAuthorizationUrl(provider)).willReturn(mockAuthUrl);

        // when
        ResponseEntity<Void> response = oAuth2Controller.redirectToProvider(provider);

        // then
        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.FOUND);
        assertThat(response.getHeaders().getLocation()).isEqualTo(URI.create(mockAuthUrl));
        verify(oAuth2Service).getAuthorizationUrl(provider);
    }

    @Test
    @DisplayName("OAuth2 콜백 성공 시 동적으로 주입된 프론트엔드 리다이렉트 URL로 토큰과 사용자 정보를 전달한다.")
    void callback_success() throws Exception {
        // given
        String provider = "kakao";
        String authCode = "valid_auth_code";
        String mockJwt = "mock.jwt.token";
        String email = "demo@example.invalid";
        String nickname = "농담러";

        given(oAuth2Service.processCallback(provider, authCode)).willReturn(mockJwt);
        given(jwtTokenProvider.getEmailFromToken(mockJwt)).willReturn(email);
        given(jwtTokenProvider.getNicknameFromToken(mockJwt)).willReturn(nickname);

        // when
        ResponseEntity<Void> response = oAuth2Controller.callback(provider, authCode, null);

        // then
        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.FOUND);
        URI location = response.getHeaders().getLocation();
        assertThat(location).isNotNull();
        
        String expectedUrlPrefix = customRedirectUrl + "?token=" + mockJwt;
        assertThat(location.toString()).startsWith(expectedUrlPrefix);
        assertThat(location.toString()).contains("id=" + java.net.URLEncoder.encode(email, "UTF-8"));
        assertThat(location.toString()).contains("nickname=" + java.net.URLEncoder.encode(nickname, "UTF-8"));
    }

    @Test
    @DisplayName("OAuth2 콜백 에러 수신 시 동적으로 주입된 프론트엔드 로그인 URL로 에러 파라미터와 함께 리다이렉트된다.")
    void callback_withErrorParam() {
        // given
        String provider = "kakao";
        String error = "access_denied";

        // when
        ResponseEntity<Void> response = oAuth2Controller.callback(provider, null, error);

        // then
        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.FOUND);
        URI location = response.getHeaders().getLocation();
        assertThat(location).isNotNull();
        assertThat(location.toString()).isEqualTo(customLoginUrl + "?error=" + error);
    }

    @Test
    @DisplayName("OAuth2 콜백에 인가 코드(code)가 누락된 경우 로그인 페이지로 invalid_token 에러와 함께 리다이렉트된다.")
    void callback_missingCode() {
        // given
        String provider = "kakao";

        // when
        ResponseEntity<Void> response = oAuth2Controller.callback(provider, null, null);

        // then
        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.FOUND);
        URI location = response.getHeaders().getLocation();
        assertThat(location).isNotNull();
        assertThat(location.toString()).isEqualTo(customLoginUrl + "?error=invalid_token");
    }
}
