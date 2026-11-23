package com.nongdam.backend.domain.community;

import tools.jackson.databind.ObjectMapper;
import com.nongdam.backend.domain.community.entity.FreeBoardPost;
import com.nongdam.backend.domain.community.repository.FreeBoardCommentRepository;
import com.nongdam.backend.domain.community.repository.FreeBoardPostLikeRepository;
import com.nongdam.backend.domain.community.repository.FreeBoardPostRepository;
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
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("test")
class FreeBoardApiTest {

    @Autowired MockMvc mockMvc;
    @Autowired ObjectMapper objectMapper;
    @Autowired JwtTokenProvider jwtTokenProvider;
    @Autowired MemberRepository memberRepository;
    @Autowired FreeBoardPostRepository postRepository;
    @Autowired FreeBoardCommentRepository commentRepository;
    @Autowired FreeBoardPostLikeRepository likeRepository;

    private Member owner;
    private Member other;
    private FreeBoardPost post;

    @BeforeEach
    void setUp() {
        likeRepository.deleteAll();
        commentRepository.deleteAll();
        postRepository.deleteAll();
        memberRepository.deleteAll();

        owner = memberRepository.save(Member.builder()
                .email("owner@test.com").password("encoded").nickname("게시글작성자")
                .role(MemberRole.USER).build());
        other = memberRepository.save(Member.builder()
                .email("other@test.com").password("encoded").nickname("다른사용자")
                .role(MemberRole.USER).build());
        post = postRepository.save(FreeBoardPost.builder()
                .member(owner).title("테스트 게시글").content("게시글 본문입니다.").build());
    }

    @AfterEach
    void tearDown() {
        likeRepository.deleteAll();
        commentRepository.deleteAll();
        postRepository.deleteAll();
        memberRepository.deleteAll();
    }

    @Test
    void publicListContainsAuthorAndUpdatedAt() throws Exception {
        mockMvc.perform(get("/api/v1/free-posts")
                        .param("page", "1")
                        .param("size", "10"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.items[0].authorId").value(owner.getId().toString()))
                .andExpect(jsonPath("$.items[0].updatedAt").exists());
    }

    @Test
    void anonymousLikeReturnsLoginRequiredResponse() throws Exception {
        mockMvc.perform(post("/api/v1/free-posts/{postId}/like", post.getId()))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.message").value("로그인이 필요합니다."));
    }

    @Test
    void anonymousCommentReturnsLoginRequiredResponse() throws Exception {
        mockMvc.perform(post("/api/v1/free-posts/{postId}/comments", post.getId())
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(java.util.Map.of(
                                "content", "로그인하지 않은 댓글입니다."))))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.message").value("로그인이 필요합니다."));
    }

    @Test
    void commentIsTrimmedAndShortCommentIsRejected() throws Exception {
        String token = tokenFor(other);

        mockMvc.perform(post("/api/v1/free-posts/{postId}/comments", post.getId())
                        .header("Authorization", "Bearer " + token)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(java.util.Map.of("content", "  a  "))))
                .andExpect(status().isBadRequest());

        mockMvc.perform(post("/api/v1/free-posts/{postId}/comments", post.getId())
                        .header("Authorization", "Bearer " + token)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(java.util.Map.of("content", "  좋은 댓글입니다  "))))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.content").value("좋은 댓글입니다"));
    }

    @Test
    void nonOwnerCannotEditPost() throws Exception {
        mockMvc.perform(patch("/api/v1/free-posts/{postId}", post.getId())
                        .header("Authorization", "Bearer " + tokenFor(other))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(java.util.Map.of(
                                "title", "수정 시도 제목입니다", "content", "수정 권한이 없어야 합니다."))))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.message").value("작성자 또는 관리자만 수정하거나 삭제할 수 있습니다."));
    }

    private String tokenFor(Member member) {
        return jwtTokenProvider.createToken(member);
    }
}
