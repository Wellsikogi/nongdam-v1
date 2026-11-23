package com.nongdam.backend.global.exception;

import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.member.entity.MemberRole;
import com.nongdam.backend.domain.member.repository.MemberRepository;
import com.nongdam.backend.global.security.JwtTokenProvider;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * 클라이언트 요청 형식 오류가 500 이 아니라 4xx 로 나가는지 본다.
 *
 * QA 에서 깨진 JSON, enum 이상값, 경로변수 타입 불일치, multipart 파트 누락, 없는 메서드,
 * 안 받는 Content-Type 이 전부 "서버 오류가 발생했습니다" 500 으로 나갔다.
 */
@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("test")
class GlobalExceptionHandlerApiTest {

    @Autowired MockMvc mockMvc;
    @Autowired JwtTokenProvider jwtTokenProvider;
    @Autowired MemberRepository memberRepository;

    private String authorization;

    @BeforeEach
    void setUp() {
        memberRepository.deleteAll();
        Member member = memberRepository.save(Member.builder()
                .email("handler@test.com").password("encoded").nickname("핸들러테스트")
                .role(MemberRole.USER).build());
        authorization = "Bearer " + jwtTokenProvider.createToken(member);
    }

    @AfterEach
    void tearDown() {
        memberRepository.deleteAll();
    }

    @Test
    void brokenJsonBodyIs400() throws Exception {
        mockMvc.perform(post("/api/v1/suggestions")
                        .header("Authorization", authorization)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{bad json"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.message").value("요청 본문 형식이 올바르지 않습니다."));
    }

    @Test
    void unknownEnumValueIs400() throws Exception {
        mockMvc.perform(post("/api/v1/suggestions")
                        .header("Authorization", authorization)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"title\":\"열 자가 넘는 건의 제목입니다\","
                                + "\"content\":\"열 자가 넘는 건의 본문입니다\",\"category\":\"BOGUS\"}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.message").value("요청 본문 형식이 올바르지 않습니다."));
    }

    @Test
    void pathVariableTypeMismatchIs400() throws Exception {
        mockMvc.perform(get("/api/v1/free-posts/abc"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.message").value("요청 값의 형식이 올바르지 않습니다: postId"));
    }

    @Test
    void missingMultipartPartIs400() throws Exception {
        MockMultipartFile image = new MockMultipartFile("images", "a.png", "image/png", new byte[]{1, 2, 3});

        mockMvc.perform(multipart("/api/v1/free-posts")
                        .file(image)
                        .header("Authorization", authorization))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.message").value("필수 요청 값이 없습니다: post"));
    }

    @Test
    void unsupportedMethodIs405() throws Exception {
        mockMvc.perform(put("/api/auth/signup")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{}"))
                .andExpect(status().isMethodNotAllowed())
                .andExpect(jsonPath("$.message").value("지원하지 않는 요청 방식입니다."));
    }

    @Test
    void unsupportedContentTypeIs415() throws Exception {
        mockMvc.perform(post("/api/v1/suggestions")
                        .header("Authorization", authorization)
                        .contentType(MediaType.TEXT_PLAIN)
                        .content("title=a"))
                .andExpect(status().isUnsupportedMediaType())
                .andExpect(jsonPath("$.message").value("지원하지 않는 요청 형식입니다."));
    }
}
