package com.nongdam.backend.domain.suggestion;

import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.member.entity.MemberRole;
import com.nongdam.backend.domain.member.repository.MemberRepository;
import com.nongdam.backend.domain.notification.entity.NotificationKind;
import com.nongdam.backend.domain.notification.repository.NotificationRepository;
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

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("test")
class SuggestionApiTest {

    @Autowired MockMvc mockMvc;
    @Autowired MemberRepository memberRepository;
    @Autowired SuggestionRepository suggestionRepository;
    @Autowired SuggestionCommentRepository commentRepository;
    @Autowired NotificationRepository notificationRepository;
    @Autowired JwtTokenProvider jwtTokenProvider;

    private Member author;
    private Member admin;
    private Member other;
    private Suggestion suggestion;

    @BeforeEach
    void setUp() {
        clean();
        author = memberRepository.save(Member.builder()
                .email("suggestion-author@test.com").password("encoded").nickname("건의자")
                .role(MemberRole.USER).build());
        admin = memberRepository.save(Member.builder()
                .email("suggestion-admin@test.com").password("encoded").nickname("관리자")
                .role(MemberRole.ADMIN).build());
        other = memberRepository.save(Member.builder()
                .email("suggestion-other@test.com").password("encoded").nickname("다른회원")
                .role(MemberRole.USER).build());
        suggestion = suggestionRepository.save(Suggestion.builder()
                .member(author)
                .title("가격 예측 개선을 건의합니다")
                .content("예측 가격의 근거를 더 자세히 보여주세요.")
                .category(SuggestionCategory.PRICE)
                .build());
    }

    @AfterEach
    void tearDown() {
        clean();
    }

    @Test
    void creatingSuggestionNotifiesActiveAdmins() throws Exception {
        mockMvc.perform(post("/api/v1/suggestions")
                        .header("Authorization", bearer(author))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"title":"새 가격 데이터 건의사항입니다","content":"관리자에게 알림이 가야 합니다.","category":"PRICE"}
                                """))
                        .andExpect(status().isCreated());

        var notifications = notificationRepository.findAll();
        assertThat(notifications).hasSize(1);
        assertThat(notifications.getFirst().getMember().getId()).isEqualTo(admin.getId());
        assertThat(notifications.getFirst().getKind()).isEqualTo(NotificationKind.SUGGESTION_NEW);
        assertThat(notifications.getFirst().getTarget()).isEqualTo("새 가격 데이터 건의사항입니다");
        assertThat(notifications.getFirst().getLinkUrl()).startsWith("/community/suggestions/");

        mockMvc.perform(get("/api/v1/notifications")
                        .header("Authorization", bearer(admin)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.items[0].kind").value("suggestion-new"))
                .andExpect(jsonPath("$.items[0].target").value("새 가격 데이터 건의사항입니다"));
    }

    @Test
    void commentAuthorCanUpdateAndDeleteOwnComment() throws Exception {
        createComment(author, "수정할 건의 댓글입니다.");
        Long commentId = commentRepository.findAll().getFirst().getId();

        mockMvc.perform(patch("/api/v1/suggestions/comments/{commentId}", commentId)
                        .header("Authorization", bearer(author))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"content\":\"수정된 건의 댓글입니다.\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.content").value("수정된 건의 댓글입니다."));

        mockMvc.perform(delete("/api/v1/suggestions/comments/{commentId}", commentId)
                        .header("Authorization", bearer(author)))
                .andExpect(status().isNoContent());

        assertThat(commentRepository.findById(commentId)).isEmpty();
    }

    @Test
    void anotherMemberCannotUpdateSomeoneElsesComment() throws Exception {
        createComment(author, "다른 회원이 수정할 수 없는 댓글입니다.");
        Long commentId = commentRepository.findAll().getFirst().getId();

        mockMvc.perform(patch("/api/v1/suggestions/comments/{commentId}", commentId)
                        .header("Authorization", bearer(other))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"content\":\"남의 댓글을 수정하려고 합니다.\"}"))
                .andExpect(status().isForbidden());
    }

    @Test
    void adminCanDeleteButCannotEditAuthorComment() throws Exception {
        createComment(author, "관리자가 삭제할 수 있지만 수정할 수 없는 댓글입니다.");
        Long commentId = commentRepository.findAll().getFirst().getId();

        mockMvc.perform(patch("/api/v1/suggestions/comments/{commentId}", commentId)
                        .header("Authorization", bearer(admin))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"content\":\"관리자가 수정하려는 댓글입니다.\"}"))
                .andExpect(status().isForbidden());

        mockMvc.perform(delete("/api/v1/suggestions/comments/{commentId}", commentId)
                        .header("Authorization", bearer(admin)))
                .andExpect(status().isNoContent());

        assertThat(commentRepository.findById(commentId)).isEmpty();
    }

    private void createComment(Member member, String content) throws Exception {
        mockMvc.perform(post("/api/v1/suggestions/{id}/comments", suggestion.getId())
                        .header("Authorization", bearer(member))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"content\":\"" + content + "\"}"))
                .andExpect(status().isCreated());
    }

    private String bearer(Member member) {
        return "Bearer " + jwtTokenProvider.createToken(member);
    }

    private void clean() {
        notificationRepository.deleteAll();
        commentRepository.deleteAll();
        suggestionRepository.deleteAll();
        memberRepository.deleteAll();
    }
}
