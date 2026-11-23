package com.nongdam.backend.domain.auth.service;

import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.member.repository.MemberRepository;
import com.nongdam.backend.global.security.JwtTokenProvider;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.*;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.util.LinkedMultiValueMap;
import org.springframework.util.MultiValueMap;
import org.springframework.web.client.RestTemplate;

import java.util.Map;
import java.util.UUID;

@Slf4j
@Service
@RequiredArgsConstructor
public class OAuth2Service {

    private final OAuth2Properties properties;
    private final MemberRepository memberRepository;
    private final PasswordEncoder passwordEncoder;
    private final JwtTokenProvider jwtTokenProvider;
    private final RestTemplate restTemplate = new RestTemplate();

    public String getAuthorizationUrl(String provider) {
        if ("kakao".equalsIgnoreCase(provider)) {
            return "https://kauth.kakao.com/oauth/authorize" +
                    "?client_id=" + properties.getKakao().getClientId() +
                    "&redirect_uri=" + properties.getKakao().getRedirectUri() +
                    "&response_type=code";
        } else if ("google".equalsIgnoreCase(provider)) {
            return "https://accounts.google.com/o/oauth2/v2/auth" +
                    "?client_id=" + properties.getGoogle().getClientId() +
                    "&redirect_uri=" + properties.getGoogle().getRedirectUri() +
                    "&response_type=code" +
                    "&scope=email%20profile";
        }
        throw new IllegalArgumentException("지원하지 않는 소셜 제공자입니다.");
    }

    @Transactional
    public String processCallback(String provider, String code) {
        String accessToken = getAccessToken(provider, code);
        Map<String, Object> userInfo = getUserInfo(provider, accessToken);

        String email;
        String nickname;
        String providerId;

        // 💡 1. 이메일 인증 여부 확인 로직
        if ("kakao".equalsIgnoreCase(provider)) {
            Map<String, Object> kakaoAccount = (Map<String, Object>) userInfo.get("kakao_account");
            
            Object isEmailVerifiedObj = kakaoAccount.get("is_email_verified");
            Object hasEmailObj = kakaoAccount.get("has_email");
            
            boolean isEmailVerified = isEmailVerifiedObj != null && Boolean.parseBoolean(isEmailVerifiedObj.toString());
            boolean hasEmail = hasEmailObj != null && Boolean.parseBoolean(hasEmailObj.toString());
            
            if (hasEmail && !isEmailVerified) {
                log.warn("카카오 이메일이 미인증 상태입니다.");
            }
            
            email = (String) kakaoAccount.get("email");
            providerId = String.valueOf(userInfo.get("id"));
            
            if (email == null || email.isBlank()) {
                throw new IllegalStateException("카카오 이메일 필수 동의가 설정되어 있지 않거나 이메일을 가져올 수 없습니다.");
            }
            
            Map<String, Object> profile = (Map<String, Object>) kakaoAccount.get("profile");
            nickname = profile != null && profile.get("nickname") != null 
                    ? (String) profile.get("nickname") 
                    : "카카오유저_" + providerId;

        } else if ("google".equalsIgnoreCase(provider)) {
            Boolean emailVerified = (Boolean) userInfo.get("email_verified");
            if (emailVerified == null || !emailVerified) {
                throw new IllegalStateException("구글 이메일 인증이 완료되지 않았습니다.");
            }
            
            email = (String) userInfo.get("email");
            providerId = String.valueOf(userInfo.get("sub"));
            nickname = userInfo.get("name") != null 
                    ? (String) userInfo.get("name") 
                    : "구글유저_" + providerId;
        } else {
            throw new IllegalArgumentException("지원하지 않는 소셜 제공자입니다.");
        }

        // 2. 회원 조회 및 생성 (스마트 로직: provider 고유 ID 먼저 검색 -> 이메일 연동 검색 -> 신규 가입)
        //
        // 조회는 반드시 활성 회원만 대상으로 한다. 탈퇴 시 email·nickname 은 마스킹되지만
        // provider/providerId 는 이력을 위해 남겨두므로, is_deleted 를 보지 않으면
        // 탈퇴한 카카오·구글 회원이 재로그인만으로 되살아난다.
        // 이 경우 활성 계정이 없으니 아래 신규 가입 분기로 내려가 새 계정이 만들어진다.
        Member member = memberRepository
                .findByProviderAndProviderIdAndIsDeletedFalse(provider.toUpperCase(), providerId)
                .orElseGet(() -> memberRepository.findByEmailAndIsDeletedFalse(email)
                        .orElseGet(() -> {
                            // 닉네임 중복 체크 — 부분 유니크 인덱스가 활성 회원만 보므로 조회도 같은 기준으로 한다
                            String finalNickname = nickname;
                            if (memberRepository.existsByNicknameAndIsDeletedFalse(finalNickname)) {
                                // 중복될 경우 제공자ID의 뒤 6자리를 잘라서 붙여 고유하게 만듦
                                String shortId = providerId.length() > 6 ? providerId.substring(providerId.length() - 6) : providerId;
                                finalNickname = finalNickname + "_" + shortId;
                            }
                            
                            Member newMember = Member.builder()
                                    .email(email)
                                    // 소셜 회원은 비밀번호를 몰라도 됨 (더미 패스워드)
                                    .password(passwordEncoder.encode(UUID.randomUUID().toString()))
                                    .nickname(finalNickname)
                                    .provider(provider.toUpperCase())
                                    .providerId(providerId)
                                    .build();
                            return memberRepository.save(newMember);
                        }));

        // 3. 기존 회원인데 소셜 정보가 없다면 업데이트 (선택 사항)
        if (member.getProvider() == null) {
            // member.setProvider(provider.toUpperCase()); // Setter가 필요하면 추가
        }

        // 4. JWT 토큰 발급
        return jwtTokenProvider.createToken(member);
    }

    private String getAccessToken(String provider, String code) {
        HttpHeaders headers = new HttpHeaders();
        headers.setContentType(MediaType.APPLICATION_FORM_URLENCODED);

        MultiValueMap<String, String> params = new LinkedMultiValueMap<>();
        params.add("grant_type", "authorization_code");
        params.add("code", code);

        String tokenUrl;
        if ("kakao".equalsIgnoreCase(provider)) {
            params.add("client_id", properties.getKakao().getClientId());
            if (properties.getKakao().getClientSecret() != null && !properties.getKakao().getClientSecret().isBlank()) {
                params.add("client_secret", properties.getKakao().getClientSecret());
            }
            params.add("redirect_uri", properties.getKakao().getRedirectUri());
            tokenUrl = "https://kauth.kakao.com/oauth/token";
        } else {
            params.add("client_id", properties.getGoogle().getClientId());
            params.add("client_secret", properties.getGoogle().getClientSecret());
            params.add("redirect_uri", properties.getGoogle().getRedirectUri());
            tokenUrl = "https://oauth2.googleapis.com/token";
        }

        HttpEntity<MultiValueMap<String, String>> request = new HttpEntity<>(params, headers);
        ResponseEntity<Map<String, Object>> response = restTemplate.exchange(
                tokenUrl, HttpMethod.POST, request, new ParameterizedTypeReference<>() {}
        );

        return (String) response.getBody().get("access_token");
    }

    private Map<String, Object> getUserInfo(String provider, String accessToken) {
        HttpHeaders headers = new HttpHeaders();
        headers.setBearerAuth(accessToken);

        String userInfoUrl = "kakao".equalsIgnoreCase(provider)
                ? "https://kapi.kakao.com/v2/user/me"
                : "https://www.googleapis.com/oauth2/v3/userinfo";

        HttpEntity<Void> request = new HttpEntity<>(headers);
        ResponseEntity<Map<String, Object>> response = restTemplate.exchange(
                userInfoUrl, HttpMethod.GET, request, new ParameterizedTypeReference<>() {}
        );

        return response.getBody();
    }
}
