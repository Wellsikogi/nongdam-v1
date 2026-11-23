package com.nongdam.backend.domain.notification;

import com.nongdam.backend.domain.community.entity.FreeBoardPost;
import com.nongdam.backend.domain.community.repository.FreeBoardCommentRepository;
import com.nongdam.backend.domain.community.repository.FreeBoardPostLikeRepository;
import com.nongdam.backend.domain.community.repository.FreeBoardPostRepository;
import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.member.entity.MemberRole;
import com.nongdam.backend.domain.member.repository.MemberRepository;
import com.nongdam.backend.domain.notification.entity.NotificationKind;
import com.nongdam.backend.domain.notification.repository.MemberNotificationSettingRepository;
import com.nongdam.backend.domain.notification.repository.NotificationRepository;
import com.nongdam.backend.global.security.JwtTokenProvider;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.http.MediaType;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * 알림 센터 — 적재 트리거와 조회·정리 API.
 *
 * 특히 확인하는 것:
 *  - 내 행동으로 나에게 알림이 가지 않는다 (자기 글에 자기가 댓글/좋아요)
 *  - 수신을 꺼도 <b>적재는 되고 조회에서만 빠진다</b> (D-5 = B 조회 시점 필터)
 *  - 설정 PATCH 는 부분 변경이라 나머지 종류를 건드리지 않는다
 */
@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("test")
class NotificationApiTest {

    @Autowired MockMvc mockMvc;
    @Autowired JwtTokenProvider jwtTokenProvider;
    @Autowired MemberRepository memberRepository;
    @Autowired FreeBoardPostRepository postRepository;
    @Autowired FreeBoardCommentRepository commentRepository;
    @Autowired FreeBoardPostLikeRepository likeRepository;
    @Autowired NotificationRepository notificationRepository;
    @Autowired MemberNotificationSettingRepository settingRepository;

    private Member owner;
    private Member other;
    private FreeBoardPost post;

    @BeforeEach
    void setUp() {
        clean();
        owner = memberRepository.save(Member.builder()
                .email("owner@test.com").password("encoded").nickname("글쓴이")
                .role(MemberRole.USER).build());
        other = memberRepository.save(Member.builder()
                .email("other@test.com").password("encoded").nickname("다른사람")
                .role(MemberRole.USER).build());
        post = postRepository.save(FreeBoardPost.builder()
                .member(owner).title("배추 보관법").content("배추를 오래 두고 먹는 방법입니다.").build());
    }

    @AfterEach
    void tearDown() {
        clean();
    }

    private void clean() {
        notificationRepository.deleteAll();
        settingRepository.deleteAll();
        likeRepository.deleteAll();
        commentRepository.deleteAll();
        postRepository.deleteAll();
        memberRepository.deleteAll();
    }

    private String tokenFor(Member member) {
        return jwtTokenProvider.createToken(member);
    }

    /* ────────────── 적재 트리거 ────────────── */

    @Test
    void commentOnSomeoneElsesPostNotifiesTheAuthor() throws Exception {
        comment(other, "댓글 잘 보고 갑니다.");

        var notifications = notificationRepository.findAll();
        assertThat(notifications).hasSize(1);
        assertThat(notifications.getFirst().getMember().getId()).isEqualTo(owner.getId());
        assertThat(notifications.getFirst().getKind()).isEqualTo(NotificationKind.BOARD_COMMENT);
        assertThat(notifications.getFirst().getTarget()).isEqualTo("배추 보관법");
        assertThat(notifications.getFirst().getLinkUrl()).isEqualTo("/community/free/" + post.getId());
        assertThat(notifications.getFirst().isRead()).isFalse();
    }

    @Test
    void commentOnMyOwnPostDoesNotNotifyMe() throws Exception {
        comment(owner, "제가 쓴 글에 제가 답니다.");
        assertThat(notificationRepository.findAll()).isEmpty();
    }

    @Test
    void likeNotifiesTheAuthorButNotTheLikerThemselves() throws Exception {
        mockMvc.perform(post("/api/v1/free-posts/" + post.getId() + "/like")
                        .header("Authorization", "Bearer " + tokenFor(other)))
                .andExpect(status().isOk());

        var notifications = notificationRepository.findAll();
        assertThat(notifications).hasSize(1);
        assertThat(notifications.getFirst().getKind()).isEqualTo(NotificationKind.BOARD_LIKE);
        assertThat(notifications.getFirst().getMember().getId()).isEqualTo(owner.getId());
    }

    /* ────────────── 조회 · 정리 ────────────── */

    @Test
    void listReturnsMyNotificationsNewestFirstWithUnreadCount() throws Exception {
        comment(other, "첫 번째 댓글입니다.");

        mockMvc.perform(get("/api/v1/notifications")
                        .header("Authorization", "Bearer " + tokenFor(owner)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.items.length()").value(1))
                .andExpect(jsonPath("$.items[0].kind").value("board-comment"))
                .andExpect(jsonPath("$.items[0].target").value("배추 보관법"))
                .andExpect(jsonPath("$.items[0].to").value("/community/free/" + post.getId()))
                .andExpect(jsonPath("$.items[0].read").value(false))
                .andExpect(jsonPath("$.items[0].createdAt").exists())
                .andExpect(jsonPath("$.unreadCount").value(1));
    }

    @Test
    void iCannotSeeSomeoneElsesNotifications() throws Exception {
        comment(other, "글쓴이에게 갈 알림입니다.");

        mockMvc.perform(get("/api/v1/notifications")
                        .header("Authorization", "Bearer " + tokenFor(other)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.items.length()").value(0))
                .andExpect(jsonPath("$.unreadCount").value(0));
    }

    @Test
    void markReadClearsTheUnreadCount() throws Exception {
        comment(other, "읽음 처리를 확인합니다.");
        Long notificationId = notificationRepository.findAll().getFirst().getId();

        mockMvc.perform(patch("/api/v1/notifications/" + notificationId + "/read")
                        .header("Authorization", "Bearer " + tokenFor(owner)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.read").value(true));

        mockMvc.perform(get("/api/v1/notifications")
                        .header("Authorization", "Bearer " + tokenFor(owner)))
                .andExpect(jsonPath("$.unreadCount").value(0));
    }

    @Test
    void iCannotMarkSomeoneElsesNotificationAsRead() throws Exception {
        comment(other, "남의 알림은 못 건드립니다.");
        Long notificationId = notificationRepository.findAll().getFirst().getId();

        mockMvc.perform(patch("/api/v1/notifications/" + notificationId + "/read")
                        .header("Authorization", "Bearer " + tokenFor(other)))
                .andExpect(status().isNotFound());
    }

    @Test
    void deleteAllRemovesOnlyMyNotifications() throws Exception {
        comment(other, "삭제 대상 알림입니다.");

        mockMvc.perform(delete("/api/v1/notifications")
                        .header("Authorization", "Bearer " + tokenFor(owner)))
                .andExpect(status().isNoContent());

        assertThat(notificationRepository.findAll()).isEmpty();
    }

    @Test
    void unauthenticatedAccessIsRejected() throws Exception {
        mockMvc.perform(get("/api/v1/notifications"))
                .andExpect(status().is4xxClientError());
    }

    /* ────────────── 수신 설정 ────────────── */

    @Test
    void settingsDefaultToAllKindsEnabled() throws Exception {
        mockMvc.perform(get("/api/v1/me/notification-settings")
                        .header("Authorization", "Bearer " + tokenFor(owner)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.['price-up']").value(true))
                .andExpect(jsonPath("$.['price-down']").value(true))
                .andExpect(jsonPath("$.['board-like']").value(true))
                .andExpect(jsonPath("$.['board-comment']").value(true))
                .andExpect(jsonPath("$.['suggestion-comment']").value(true))
                .andExpect(jsonPath("$.['suggestion-new']").value(true))
                .andExpect(jsonPath("$.['recipe-short']").value(true));
    }

    @Test
    void patchChangesOnlyTheRequestedKind() throws Exception {
        mockMvc.perform(patch("/api/v1/me/notification-settings")
                        .header("Authorization", "Bearer " + tokenFor(owner))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"board-comment\": false}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.['board-comment']").value(false))
                .andExpect(jsonPath("$.['board-like']").value(true));
    }

    @Test
    void unknownKindIsRejected() throws Exception {
        mockMvc.perform(patch("/api/v1/me/notification-settings")
                        .header("Authorization", "Bearer " + tokenFor(owner))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"not-a-kind\": false}"))
                .andExpect(status().isBadRequest());
    }

    /**
     * D-5 = B (조회 시점 필터) 의 핵심 동작.
     * 꺼둔 종류의 알림도 <b>DB 에는 쌓이고</b>, 목록에서만 빠진다.
     * 다시 켜면 그동안의 알림이 도로 보여야 한다.
     */
    @Test
    void disabledKindIsStillStoredButHiddenFromTheList() throws Exception {
        mockMvc.perform(patch("/api/v1/me/notification-settings")
                        .header("Authorization", "Bearer " + tokenFor(owner))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"board-comment\": false}"))
                .andExpect(status().isOk());

        comment(other, "꺼둔 종류의 알림입니다.");

        assertThat(notificationRepository.findAll()).hasSize(1); // 적재는 됐다

        mockMvc.perform(get("/api/v1/notifications")
                        .header("Authorization", "Bearer " + tokenFor(owner)))
                .andExpect(jsonPath("$.items.length()").value(0))
                .andExpect(jsonPath("$.unreadCount").value(0));

        // 다시 켜면 지난 알림이 도로 보인다
        mockMvc.perform(patch("/api/v1/me/notification-settings")
                        .header("Authorization", "Bearer " + tokenFor(owner))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"board-comment\": true}"))
                .andExpect(status().isOk());

        mockMvc.perform(get("/api/v1/notifications")
                        .header("Authorization", "Bearer " + tokenFor(owner)))
                .andExpect(jsonPath("$.items.length()").value(1))
                .andExpect(jsonPath("$.unreadCount").value(1));
    }

    private void comment(Member writer, String content) throws Exception {
        mockMvc.perform(post("/api/v1/free-posts/" + post.getId() + "/comments")
                        .header("Authorization", "Bearer " + tokenFor(writer))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"content\":\"" + content + "\"}"))
                .andExpect(status().isCreated());
    }
}
