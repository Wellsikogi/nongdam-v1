package com.nongdam.backend.domain.auth.controller;

import com.nongdam.backend.domain.auth.service.OAuth2Service;
import com.nongdam.backend.global.security.JwtTokenProvider;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.test.util.ReflectionTestUtils;

import java.net.URI;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

@ExtendWith(MockitoExtension.class)
class OAuth2ControllerEdgeCaseTest {

    @Mock
    private OAuth2Service oAuth2Service;

    @Mock
    private JwtTokenProvider jwtTokenProvider;

    @InjectMocks
    private OAuth2Controller oAuth2Controller;

    private static final String PROD_REDIRECT_URL = "http://service.example.invalid/oauth/callback";
    private static final String PROD_LOGIN_URL = "http://service.example.invalid/login";
    private static final String LOCAL_REDIRECT_URL = "http://localhost:5173/oauth/callback";
    private static final String LOCAL_LOGIN_URL = "http://localhost:5173/login";

    @BeforeEach
    void setUp() {
        ReflectionTestUtils.setField(oAuth2Controller, "frontendRedirectUrl", PROD_REDIRECT_URL);
        ReflectionTestUtils.setField(oAuth2Controller, "frontendLoginUrl", PROD_LOGIN_URL);
    }

    @Test
    @DisplayName("[EdgeCase 1] 한글 닉네임 및 특수문자/공백/이모지가 포함된 경우 URL 인코딩 및 디코딩 무결성을 보장한다.")
    void callback_koreanAndSpecialCharacters_integrity() throws Exception {
        // given
        String provider = "kakao";
        String code = "auth_code_special";
        String mockJwt = "jwt.token.payload";
        String email = "demo@example.invalid";
        String nickname = "🥕싱싱농부 1호#대박&성공";

        given(oAuth2Service.processCallback(provider, code)).willReturn(mockJwt);
        given(jwtTokenProvider.getEmailFromToken(mockJwt)).willReturn(email);
        given(jwtTokenProvider.getNicknameFromToken(mockJwt)).willReturn(nickname);

        // when
        ResponseEntity<Void> response = oAuth2Controller.callback(provider, code, null);

        // then
        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.FOUND);
        URI location = response.getHeaders().getLocation();
        assertThat(location).isNotNull();

        String rawUri = location.toString();
        assertThat(rawUri).startsWith(PROD_REDIRECT_URL);

        // Verify URI query string parsing and decoding
        String query = location.getRawQuery();
        assertThat(query).isNotNull();

        // Extract and decode parameters
        String extractedToken = extractQueryParam(query, "token");
        String extractedId = extractQueryParam(query, "id");
        String extractedNickname = extractQueryParam(query, "nickname");

        assertThat(extractedToken).isEqualTo(mockJwt);
        assertThat(URLDecoder.decode(extractedId, StandardCharsets.UTF_8)).isEqualTo(email);
        assertThat(URLDecoder.decode(extractedNickname, StandardCharsets.UTF_8)).isEqualTo(nickname);
    }

    @ParameterizedTest
    @ValueSource(strings = {"access_denied", "cancel", "server_error", "unauthorized_client"})
    @DisplayName("[EdgeCase 2] OAuth2 에러 파라미터 수신 시 oAuth2Service 호출 없이 즉시 프론트엔드 로그인 페이지로 에러와 함께 리다이렉트된다.")
    void callback_variousOAuthErrors_redirectsImmediately(String errorCode) {
        // given
        String provider = "kakao";

        // when
        ResponseEntity<Void> response = oAuth2Controller.callback(provider, "dummy_code", errorCode);

        // then
        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.FOUND);
        URI location = response.getHeaders().getLocation();
        assertThat(location).isNotNull();
        assertThat(location.toString()).isEqualTo(PROD_LOGIN_URL + "?error=" + errorCode);

        // Service should NOT be invoked when error is present
        verify(oAuth2Service, never()).processCallback(anyString(), anyString());
    }

    @Test
    @DisplayName("[EdgeCase 3] 인가 코드(code)가 null인 경우 processCallback 호출 없이 즉시 invalid_token으로 리다이렉트된다.")
    void callback_missingCode_redirectsToInvalidToken() {
        // given
        String provider = "google";

        // when
        ResponseEntity<Void> response = oAuth2Controller.callback(provider, null, null);

        // then
        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.FOUND);
        URI location = response.getHeaders().getLocation();
        assertThat(location).isNotNull();
        assertThat(location.toString()).isEqualTo(PROD_LOGIN_URL + "?error=invalid_token");

        verify(oAuth2Service, never()).processCallback(anyString(), anyString());
    }

    @Test
    @DisplayName("[EdgeCase 4] OAuth2 토큰 교환 중 런타임 예외 발생 시 크래시 없이 login?error=invalid_token으로 리다이렉트된다.")
    void callback_serviceException_handledGracefully() {
        // given
        String provider = "kakao";
        String code = "invalid_or_expired_code";
        given(oAuth2Service.processCallback(provider, code)).willThrow(new RuntimeException("Kakao API 401 Unauthorized"));

        // when
        ResponseEntity<Void> response = oAuth2Controller.callback(provider, code, null);

        // then
        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.FOUND);
        URI location = response.getHeaders().getLocation();
        assertThat(location).isNotNull();
        assertThat(location.toString()).isEqualTo(PROD_LOGIN_URL + "?error=invalid_token");
    }

    @Test
    @DisplayName("[EdgeCase 5] JWT 파싱 중 예외 발생 시 크래시 없이 login?error=invalid_token으로 리다이렉트된다.")
    void callback_jwtParsingException_handledGracefully() {
        // given
        String provider = "kakao";
        String code = "valid_code";
        String malformedJwt = "malformed.jwt";
        given(oAuth2Service.processCallback(provider, code)).willReturn(malformedJwt);
        given(jwtTokenProvider.getEmailFromToken(malformedJwt)).willThrow(new IllegalArgumentException("Malformed JWT token"));

        // when
        ResponseEntity<Void> response = oAuth2Controller.callback(provider, code, null);

        // then
        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.FOUND);
        URI location = response.getHeaders().getLocation();
        assertThat(location).isNotNull();
        assertThat(location.toString()).isEqualTo(PROD_LOGIN_URL + "?error=invalid_token");
    }

    @Test
    @DisplayName("[EdgeCase 6] 로컬 개발 환경 (localhost:5173)과 프로덕션 환경 (service.example.invalid) 전환 시 리다이렉트 대상이 정확히 반영된다.")
    void callback_environmentSwitching() throws Exception {
        // 1. Local environment simulation
        ReflectionTestUtils.setField(oAuth2Controller, "frontendRedirectUrl", LOCAL_REDIRECT_URL);
        ReflectionTestUtils.setField(oAuth2Controller, "frontendLoginUrl", LOCAL_LOGIN_URL);

        given(oAuth2Service.processCallback("kakao", "local_code")).willReturn("jwt_local");
        given(jwtTokenProvider.getEmailFromToken("jwt_local")).willReturn("local@test.com");
        given(jwtTokenProvider.getNicknameFromToken("jwt_local")).willReturn("로컬유저");

        ResponseEntity<Void> localResponse = oAuth2Controller.callback("kakao", "local_code", null);
        assertThat(localResponse.getStatusCode()).isEqualTo(HttpStatus.FOUND);
        assertThat(localResponse.getHeaders().getLocation().toString()).startsWith("http://localhost:5173/oauth/callback?token=jwt_local");

        // 2. Production environment simulation
        ReflectionTestUtils.setField(oAuth2Controller, "frontendRedirectUrl", PROD_REDIRECT_URL);
        ReflectionTestUtils.setField(oAuth2Controller, "frontendLoginUrl", PROD_LOGIN_URL);

        given(oAuth2Service.processCallback("kakao", "prod_code")).willReturn("jwt_prod");
        given(jwtTokenProvider.getEmailFromToken("jwt_prod")).willReturn("prod@test.com");
        given(jwtTokenProvider.getNicknameFromToken("jwt_prod")).willReturn("운영유저");

        ResponseEntity<Void> prodResponse = oAuth2Controller.callback("kakao", "prod_code", null);
        assertThat(prodResponse.getStatusCode()).isEqualTo(HttpStatus.FOUND);
        assertThat(prodResponse.getHeaders().getLocation().toString()).startsWith("http://service.example.invalid/oauth/callback?token=jwt_prod");
    }

    private String extractQueryParam(String queryString, String key) {
        for (String param : queryString.split("&")) {
            String[] pair = param.split("=", 2);
            if (pair[0].equals(key)) {
                return pair.length > 1 ? pair[1] : "";
            }
        }
        return null;
    }
}
