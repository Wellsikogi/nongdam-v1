package com.nongdam.backend.domain.auth.controller;

import com.nongdam.backend.domain.auth.service.OAuth2Service;
import com.nongdam.backend.global.security.JwtTokenProvider;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

import java.net.URI;

@Slf4j
@RestController
@RequestMapping("/api/auth/oauth2")
@RequiredArgsConstructor
public class OAuth2Controller {

    private final OAuth2Service oAuth2Service;
    private final JwtTokenProvider jwtTokenProvider;

    @Value("${oauth2.frontend-redirect-url:http://localhost:5173/oauth/callback}")
    private String frontendRedirectUrl;

    @Value("${oauth2.frontend-login-url:http://localhost:5173/login}")
    private String frontendLoginUrl;

    @GetMapping("/{provider}")
    public ResponseEntity<Void> redirectToProvider(@PathVariable String provider) {
        String authUrl = oAuth2Service.getAuthorizationUrl(provider);
        return ResponseEntity.status(HttpStatus.FOUND).location(URI.create(authUrl)).build();
    }

    @GetMapping("/callback/{provider}")
    public ResponseEntity<Void> callback(
            @PathVariable String provider,
            @RequestParam(required = false) String code,
            @RequestParam(required = false) String error) {

        log.info("OAuth2 Callback 진입 - provider: {}, code: {}, error: {}", provider, code, error);

        if (error != null) {
            log.warn("OAuth2 로그인 에러 파라미터 수신: {}", error);
            String redirectUrl = frontendLoginUrl + "?error=" + error;
            return ResponseEntity.status(HttpStatus.FOUND).location(URI.create(redirectUrl)).build();
        }

        if (code == null) {
            log.warn("OAuth2 로그인 인가 코드(code)가 없습니다.");
            String redirectUrl = frontendLoginUrl + "?error=invalid_token";
            return ResponseEntity.status(HttpStatus.FOUND).location(URI.create(redirectUrl)).build();
        }

        try {
            // 토큰 교환 및 JWT 발급
            String jwt = oAuth2Service.processCallback(provider, code);
            
            // JWT에서 정보 추출 후 프론트로 전달
            String email = jwtTokenProvider.getEmailFromToken(jwt);
            String nickname = jwtTokenProvider.getNicknameFromToken(jwt);
            
            // provider 도 함께 넘긴다 — 프론트가 소셜 계정의 이메일·비밀번호 변경을 잠그는 데 쓴다.
            // MemberResponse.provider 와 같은 소문자 표기("kakao"/"google")로 맞춘다.
            String redirectUrl = frontendRedirectUrl + "?token=" + jwt
                    + "&id=" + java.net.URLEncoder.encode(email, "UTF-8")
                    + "&nickname=" + java.net.URLEncoder.encode(nickname, "UTF-8")
                    + "&provider=" + java.net.URLEncoder.encode(provider.toLowerCase(), "UTF-8");

            return ResponseEntity.status(HttpStatus.FOUND).location(URI.create(redirectUrl)).build();

        } catch (RuntimeException e) {
            log.warn("OAuth2 인증 실패 (토큰/파라미터 오류): {}", e.getMessage());
            String redirectUrl = frontendLoginUrl + "?error=invalid_token";
            return ResponseEntity.status(HttpStatus.FOUND).location(URI.create(redirectUrl)).build();
        } catch (Exception e) {
            log.error("OAuth2 처리 중 서버 내부 오류 발생", e);
            String redirectUrl = frontendLoginUrl + "?error=server_error";
            return ResponseEntity.status(HttpStatus.FOUND).location(URI.create(redirectUrl)).build();
        }
    }
}
