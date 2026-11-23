package com.nongdam.backend.domain.member;

import com.nongdam.backend.domain.community.entity.FreeBoardComment;
import com.nongdam.backend.domain.community.entity.FreeBoardPost;
import com.nongdam.backend.domain.community.repository.FreeBoardCommentRepository;
import com.nongdam.backend.domain.community.repository.FreeBoardPostLikeRepository;
import com.nongdam.backend.domain.community.repository.FreeBoardPostRepository;
import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.member.entity.MemberRole;
import com.nongdam.backend.domain.member.repository.MemberRepository;
import com.nongdam.backend.domain.suggestion.entity.Suggestion;
import com.nongdam.backend.domain.suggestion.entity.SuggestionCategory;
import com.nongdam.backend.domain.suggestion.entity.SuggestionComment;
import com.nongdam.backend.domain.suggestion.entity.SuggestionCommentAuthorType;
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

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("test")
class MemberActivityApiTest {

    @Autowired MockMvc mockMvc;
    @Autowired JwtTokenProvider jwtTokenProvider;
    @Autowired MemberRepository memberRepository;
    @Autowired FreeBoardPostRepository postRepository;
    @Autowired FreeBoardCommentRepository freeCommentRepository;
    @Autowired FreeBoardPostLikeRepository likeRepository;
    @Autowired SuggestionRepository suggestionRepository;
    @Autowired SuggestionCommentRepository suggestionCommentRepository;

    private Member member;
    private Member other;
    private FreeBoardPost post;
    private Suggestion suggestion;

    @BeforeEach
    void setUp() {
        suggestionCommentRepository.deleteAll();
        suggestionRepository.deleteAll();
        likeRepository.deleteAll();
        freeCommentRepository.deleteAll();
        postRepository.deleteAll();
        memberRepository.deleteAll();

        member = saveMember("activity@test.com", "활동회원");
        other = saveMember("other-activity@test.com", "다른회원");
        post = postRepository.save(FreeBoardPost.builder()
                .member(member)
                .title("내 자유게시글")
                .content("내가 작성한 자유게시판 글입니다.")
                .build());
        freeCommentRepository.save(FreeBoardComment.builder()
                .post(post)
                .member(member)
                .content("자유게시판 댓글입니다.")
                .build());

        suggestion = suggestionRepository.save(Suggestion.builder()
                .member(member)
                .title("내 건의글")
                .content("서비스 개선을 건의합니다.")
                .category(SuggestionCategory.ETC)
                .build());
        suggestionCommentRepository.save(SuggestionComment.builder()
                .suggestion(suggestion)
                .member(member)
                .authorType(SuggestionCommentAuthorType.AUTHOR)
                .content("건의글에 남긴 댓글입니다.")
                .build());

        postRepository.save(FreeBoardPost.builder()
                .member(other)
                .title("다른 회원 글")
                .content("조회되면 안 되는 글입니다.")
                .build());
    }

    @AfterEach
    void tearDown() {
        suggestionCommentRepository.deleteAll();
        suggestionRepository.deleteAll();
        likeRepository.deleteAll();
        freeCommentRepository.deleteAll();
        postRepository.deleteAll();
        memberRepository.deleteAll();
    }

    @Test
    void myActivityEndpointsReturnOnlyAuthenticatedMembersData() throws Exception {
        String token = "Bearer " + jwtTokenProvider.createToken(member);

        mockMvc.perform(get("/api/v1/me/free-posts")
                        .header("Authorization", token)
                        .accept(MediaType.APPLICATION_JSON))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.totalElements").value(1))
                .andExpect(jsonPath("$.items[0].title").value("내 자유게시글"));

        mockMvc.perform(get("/api/v1/me/suggestions")
                        .header("Authorization", token)
                        .accept(MediaType.APPLICATION_JSON))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].title").value("내 건의글"))
                .andExpect(jsonPath("$[0].authorNickname").value("활동회원"));

        mockMvc.perform(get("/api/v1/me/comments")
                        .header("Authorization", token)
                        .accept(MediaType.APPLICATION_JSON))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$", org.hamcrest.Matchers.hasSize(2)))
                .andExpect(jsonPath("$[*].postTitle", org.hamcrest.Matchers.containsInAnyOrder(
                        "내 자유게시글", "내 건의글")));
    }

    @Test
    void myActivityEndpointsRequireLogin() throws Exception {
        mockMvc.perform(get("/api/v1/me/free-posts"))
                .andExpect(status().isUnauthorized());
        mockMvc.perform(get("/api/v1/me/suggestions"))
                .andExpect(status().isUnauthorized());
        mockMvc.perform(get("/api/v1/me/comments"))
                .andExpect(status().isUnauthorized());
    }

    private Member saveMember(String email, String nickname) {
        return memberRepository.save(Member.builder()
                .email(email)
                .password("encoded")
                .nickname(nickname)
                .role(MemberRole.USER)
                .build());
    }
}
