package com.nongdam.backend.global.config;

import com.nongdam.backend.global.security.InternalApiKeyFilter;
import com.nongdam.backend.global.security.JwtAuthenticationFilter;
import jakarta.servlet.http.HttpServletResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.HttpMethod;
import org.springframework.http.MediaType;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configuration.EnableWebSecurity;
import org.springframework.security.config.http.SessionCreationPolicy;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.authentication.UsernamePasswordAuthenticationFilter;
import org.springframework.web.cors.CorsConfiguration;
import org.springframework.web.cors.CorsConfigurationSource;
import org.springframework.web.cors.UrlBasedCorsConfigurationSource;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.List;

@Configuration
@EnableWebSecurity
@RequiredArgsConstructor
public class SecurityConfig {

    private final JwtAuthenticationFilter jwtAuthenticationFilter;

    /** 데이터 파이프라인 서비스 계정용. /api/v1/internal/** 에만 관여한다. */
    private final InternalApiKeyFilter internalApiKeyFilter;

    @Value("${cors.allowed-origins}")
    private String[] allowedOrigins;

    @Bean
    public SecurityFilterChain securityFilterChain(HttpSecurity http) throws Exception {
        http
            .csrf(csrf -> csrf.disable())
            .cors(cors -> cors.configurationSource(corsConfigurationSource()))
            .sessionManagement(session -> session.sessionCreationPolicy(SessionCreationPolicy.STATELESS))
            .authorizeHttpRequests(auth -> auth
                // 인증 없이 접근 가능한 경로
                .requestMatchers("/api/auth/**").permitAll()
                // 정적 업로드 리소스 (프로필 아바타 등)
                .requestMatchers("/uploads/**").permitAll()
                // 공개 API (가격 조회 등)
                .requestMatchers("/api/products/**", "/api/v1/products/**", "/api/prices/**", "/api/home/**").permitAll()
                .requestMatchers(HttpMethod.GET, "/api/v1/free-posts/**").permitAll()
                // 레시피 조회는 공개, 좋아요(POST/DELETE)는 아래 anyRequest 로 인증 필요
                .requestMatchers(HttpMethod.GET, "/api/v1/recipes/**").permitAll()

                // 관리자 API는 로그인 여부만으로 접근할 수 없도록 별도 보호.
                // /api/v1/internal/** 은 데이터 파이프라인 전용이라 사람 JWT 대신
                // PORTFOLIO_REDACTED_API_KEY_HEADER 서비스 계정 키로도 들어올 수 있다(InternalApiKeyFilter).
                .requestMatchers("/api/v1/admin/**", "/api/v1/internal/**").hasRole("ADMIN")
                // Swagger, Health check
                .requestMatchers("/actuator/**", "/swagger-ui/**", "/v3/api-docs/**").permitAll()
                // 나머지는 인증 필요
                .anyRequest().authenticated()
            )
            // 기본 설정은 인증되지 않은 API 요청을 403 으로 응답한다.
            // 프론트가 로그인 만료와 권한 부족을 구분할 수 있도록 인증 부재는
            // 401 JSON 으로 명시하고, 실제 권한 부족만 403 으로 남긴다.
            .exceptionHandling(exceptions -> exceptions
                .authenticationEntryPoint((request, response, exception) ->
                    writeJsonError(response, 401, "로그인이 필요합니다."))
                .accessDeniedHandler((request, response, exception) ->
                    writeJsonError(response, 403, "접근 권한이 없습니다."))
            )
            // 서비스 계정 키 필터를 먼저 등록해 JWT 필터보다 앞에서 돌게 한다.
            // 기준점으로 커스텀 필터 클래스를 쓰면 등록 순서에 따라 기동 시
            // "does not have a registered order" 로 실패할 수 있어, 양쪽 모두
            // 항상 등록돼 있는 UsernamePasswordAuthenticationFilter 를 기준으로 삼는다.
            .addFilterBefore(internalApiKeyFilter, UsernamePasswordAuthenticationFilter.class)
            .addFilterBefore(jwtAuthenticationFilter, UsernamePasswordAuthenticationFilter.class);

        return http.build();
    }

    private static void writeJsonError(HttpServletResponse response,
                                       int status,
                                       String message) throws IOException {
        response.setStatus(status);
        response.setCharacterEncoding(StandardCharsets.UTF_8.name());
        response.setContentType(MediaType.APPLICATION_JSON_VALUE);
        response.getWriter().write("{\"message\":\"" + message + "\"}");
    }

    @Bean
    public PasswordEncoder passwordEncoder() {
        return new BCryptPasswordEncoder();
    }

    @Bean
    public CorsConfigurationSource corsConfigurationSource() {
        CorsConfiguration config = new CorsConfiguration();
        config.setAllowedOrigins(Arrays.asList(allowedOrigins));
        config.setAllowedMethods(List.of("GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"));
        config.setAllowedHeaders(List.of("*"));
        config.setAllowCredentials(true);
        config.setMaxAge(3600L);

        UrlBasedCorsConfigurationSource source = new UrlBasedCorsConfigurationSource();
        source.registerCorsConfiguration("/**", config);
        return source;
    }
}
