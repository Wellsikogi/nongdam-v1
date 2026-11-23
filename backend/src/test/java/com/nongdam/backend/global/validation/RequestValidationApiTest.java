package com.nongdam.backend.global.validation;

import com.nongdam.backend.domain.community.repository.FreeBoardPostRepository;
import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.member.entity.MemberRole;
import com.nongdam.backend.domain.member.entity.EmailVerification;
import com.nongdam.backend.domain.member.repository.EmailVerificationRepository;
import com.nongdam.backend.domain.member.repository.MemberRepository;
import com.nongdam.backend.domain.auth.service.EmailVerificationService;
import com.nongdam.backend.domain.suggestion.entity.Suggestion;
import com.nongdam.backend.domain.suggestion.entity.SuggestionCategory;
import com.nongdam.backend.domain.suggestion.repository.SuggestionCommentRepository;
import com.nongdam.backend.domain.suggestion.repository.SuggestionRepository;
import com.nongdam.backend.global.security.JwtTokenProvider;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import tools.jackson.databind.ObjectMapper;

import java.util.Map;
import java.time.LocalDateTime;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * 회원 입력 규칙이 화면·서버·DB 에서 같은 숫자로 걸리는지 본다.
 *
 * QA 에서 나온 불일치: 닉네임 가입 20 / 수정 30, 비밀번호 가입 8~100(복잡도 없음) / 변경 8~20 /
 * 실제 상한 bcrypt 72바이트(영어 문구 노출), 이메일 100자 초과가 409 "중복" 으로 나감,
 * 앞뒤 공백을 서버가 떼지 않음, 건의 댓글 메시지가 영어.
 */
@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("test")
class RequestValidationApiTest {

    private static final String VALID_PASSWORD = "Nongdam!2026";

    @Autowired MockMvc mockMvc;
    @Autowired ObjectMapper objectMapper;
    @Autowired JwtTokenProvider jwtTokenProvider;
    @Autowired MemberRepository memberRepository;
    @Autowired EmailVerificationRepository emailVerificationRepository;
    @Autowired FreeBoardPostRepository postRepository;
    @Autowired SuggestionRepository suggestionRepository;
    @Autowired SuggestionCommentRepository suggestionCommentRepository;

    private Member member;
    private String authorization;

    @BeforeEach
    void setUp() {
        clear();
        member = memberRepository.save(Member.builder()
                .email("rules@test.com").password("encoded").nickname("규칙테스트")
                .role(MemberRole.USER).build());
        authorization = "Bearer " + jwtTokenProvider.createToken(member);
    }

    @AfterEach
    void tearDown() {
        clear();
    }

    private void clear() {
        emailVerificationRepository.deleteAll();
        suggestionCommentRepository.deleteAll();
        suggestionRepository.deleteAll();
        postRepository.deleteAll();
        memberRepository.deleteAll();
    }

    // ── 비밀번호: 가입·변경·재설정이 같은 규칙 ─────────────────────────────────

    @Test
    void signupRejectsPasswordWithoutSpecialCharacter() throws Exception {
        signup("a@test.com", "Abcdefg12345", "닉네임하나")
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.message").value(PasswordPolicy.MESSAGE));
    }

    @Test
    void signupRejectsPasswordOverBcryptLimitWithKoreanMessage() throws Exception {
        // 예전엔 100자까지 DTO 를 통과한 뒤 인코더가 "password cannot be more than 72 bytes" 를 던졌다
        String seventyThree = "Aa1!" + "x".repeat(69);
        assertThat(seventyThree).hasSize(73);
        signup("long@test.com", seventyThree, "닉네임둘")
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.message").value(PasswordPolicy.MESSAGE));

        String seventyTwo = "Aa1!" + "x".repeat(68);
        signup("max@test.com", seventyTwo, "닉네임셋")
                .andExpect(status().isCreated());
    }

    @Test
    void signupRejectsNonAsciiPassword() throws Exception {
        // 한글은 글자당 3바이트라 24자면 72바이트다. ASCII 로 한정해 글자 수 = 바이트 수를 지킨다.
        signup("kr@test.com", "비밀번호1!" + "a".repeat(10), "닉네임넷")
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.message").value(PasswordPolicy.MESSAGE));
    }

    @Test
    void signupAcceptsAnyAsciiPunctuation() throws Exception {
        // 변경 화면은 @$!%*#?& 만 허용해서 가입 때 쓴 비밀번호가 변경 때 거절됐다
        signup("underscore@test.com", "Abcd1234_-.", "닉네임다섯")
                .andExpect(status().isCreated());
    }

    @Test
    void passwordChangeUsesTheSameRule() throws Exception {
        mockMvc.perform(patch("/api/v1/me/password")
                        .header("Authorization", authorization)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(Map.of(
                                "currentPassword", "whatever", "newPassword", "abcdefgh"))))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.message").value(PasswordPolicy.MESSAGE));
    }

    // ── 이메일 ─────────────────────────────────────────────────────────────────

    @Test
    void signupRejectsEmailLongerThanColumn() throws Exception {
        // DTO 에 상한이 없어 varchar(100) 에 걸려 409 "중복되거나 유효하지 않은 데이터" 로 나갔다
        String email = "a".repeat(60) + "@" + "b".repeat(31) + ".test.com";
        assertThat(email).hasSize(101);
        signup(email, VALID_PASSWORD, "닉네임여섯")
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.message").value("이메일은 100자 이하여야 합니다."));
    }

    // ── 닉네임: 가입·수정 모두 2~20, 앞뒤 공백 제거 ────────────────────────────

    @Test
    void signupTrimsNickname() throws Exception {
        signup("trim@test.com", VALID_PASSWORD, "  공백닉  ")
                .andExpect(status().isCreated());

        assertThat(memberRepository.findByEmailAndIsDeletedFalse("trim@test.com"))
                .get().extracting(Member::getNickname).isEqualTo("공백닉");
    }

    @Test
    void signupRejectsWhitespaceOnlyNicknameAfterTrim() throws Exception {
        signup("blank@test.com", VALID_PASSWORD, "      ")
                .andExpect(status().isBadRequest());
    }

    @Test
    void profileUpdateCapsNicknameAtTwentyWithKoreanMessage() throws Exception {
        // 예전엔 수정만 30자까지 열려 있었고 메시지도 "size must be between 2 and 30" 이었다
        updateNickname("가".repeat(21))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.message").value("닉네임은 2~20자여야 합니다."));

        updateNickname("가".repeat(20))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.nickname").value("가".repeat(20)));
    }

    // ── 문자열 trim 은 모든 요청 본문에 적용된다 ────────────────────────────────

    @Test
    void postTitleIsMeasuredAfterTrim() throws Exception {
        // "a" + 공백 9개는 원문 10자라 통과했다. 화면(trim 후 1자)과 같은 기준으로 잰다.
        mockMvc.perform(post("/api/v1/free-posts")
                        .header("Authorization", authorization)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(Map.of(
                                "title", "a         ", "content", "본문은 열 자 이상이어야 합니다"))))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.message").value("제목은 10자 이상 200자 이하로 입력해주세요."));
    }

    // ── 건의 댓글 메시지 한국어화 ───────────────────────────────────────────────

    @Test
    void suggestionCommentTooShortHasKoreanMessage() throws Exception {
        Suggestion suggestion = suggestionRepository.save(Suggestion.builder()
                .member(member).title("열 자가 넘는 건의 제목입니다").content("열 자가 넘는 건의 본문입니다")
                .category(SuggestionCategory.ETC).build());

        mockMvc.perform(post("/api/v1/suggestions/{id}/comments", suggestion.getId())
                        .header("Authorization", authorization)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(Map.of("content", "짧다"))))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.message").value("댓글은 5자 이상 300자 이하로 입력해주세요."));
    }

    private ResultActions signup(String email, String password, String nickname) throws Exception {
        if (email.length() <= 100 && email.contains("@")) {
            emailVerificationRepository.save(EmailVerification.builder()
                    .email(email.trim().toLowerCase())
                    .codeHash(EmailVerificationService.hash("123456"))
                    .verificationTokenHash(EmailVerificationService.hash("verified-token"))
                    .verificationTokenExpiresAt(LocalDateTime.now().plusMinutes(10))
                    .verified(true)
                    .expiresAt(LocalDateTime.now().plusMinutes(10))
                    .lastSentAt(LocalDateTime.now())
                    .build());
        }
        return mockMvc.perform(post("/api/auth/signup")
                .contentType(MediaType.APPLICATION_JSON)
                .content(objectMapper.writeValueAsString(Map.of(
                        "email", email, "password", password, "nickname", nickname,
                        "emailVerificationToken", "verified-token"))));
    }

    private ResultActions updateNickname(String nickname) throws Exception {
        return mockMvc.perform(patch("/api/v1/me")
                .header("Authorization", authorization)
                .contentType(MediaType.APPLICATION_JSON)
                .content(objectMapper.writeValueAsString(Map.of("nickname", nickname))));
    }
}
