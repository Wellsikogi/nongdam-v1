package com.nongdam.backend.domain.report;

import com.nongdam.backend.domain.community.entity.FreeBoardPost;
import com.nongdam.backend.domain.community.repository.FreeBoardCommentRepository;
import com.nongdam.backend.domain.community.repository.FreeBoardPostLikeRepository;
import com.nongdam.backend.domain.community.repository.FreeBoardPostRepository;
import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.member.entity.MemberRole;
import com.nongdam.backend.domain.member.repository.MemberRepository;
import com.nongdam.backend.domain.report.entity.ReportStatus;
import com.nongdam.backend.domain.report.repository.PostReportRepository;
import com.nongdam.backend.global.security.JwtTokenProvider;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.http.MediaType;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import tools.jackson.databind.ObjectMapper;

import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * 누적 임계값을 <b>운영과 같은 3</b>으로 두고 확인하는 시나리오.
 *
 * <p>기본 테스트({@code ReportApiTest})는 임계값 1이라 첫 신고에 바로 가려져서,
 * 신고가 여러 건 쌓이는 상황 자체를 만들 수 없다. 그룹 묶기·일괄 처리·재신고는
 * 임계값이 2 이상일 때만 드러나므로 클래스를 나눴다.
 */
@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("test")
@TestPropertySource(properties = "report.blind-threshold=3")
class ReportGroupingApiTest {

    @Autowired MockMvc mockMvc;
    @Autowired ObjectMapper objectMapper;
    @Autowired JwtTokenProvider jwtTokenProvider;
    @Autowired MemberRepository memberRepository;
    @Autowired FreeBoardPostRepository postRepository;
    @Autowired FreeBoardCommentRepository commentRepository;
    @Autowired FreeBoardPostLikeRepository likeRepository;
    @Autowired PostReportRepository reportRepository;

    private Member owner;
    private Member admin;
    private FreeBoardPost post;

    @BeforeEach
    void setUp() {
        clean();
        owner = saveMember("group-owner@test.com", "글쓴이", MemberRole.USER);
        admin = saveMember("group-admin@test.com", "관리자", MemberRole.ADMIN);
        post = postRepository.save(FreeBoardPost.builder()
                .member(owner)
                .title("그룹 테스트 게시글")
                .content("신고가 여러 건 쌓이는 상황을 확인한다.")
                .build());
    }

    @AfterEach
    void tearDown() {
        clean();
    }

    /** 같은 글에 신고가 여러 건 들어와도 목록에는 한 줄이고, 사유 분포가 함께 온다 */
    @Test
    void reportsOnSameTargetCollapseIntoOneRow() throws Exception {
        report(saveMember("r1@test.com", "신고자1", MemberRole.USER), "SPAM");
        report(saveMember("r2@test.com", "신고자2", MemberRole.USER), "SPAM");

        mockMvc.perform(get("/api/v1/admin/reports")
                        .header("Authorization", "Bearer " + tokenFor(admin)))
                .andExpect(status().isOk())
                // 신고는 2건이지만 대상은 하나 — 행도 하나여야 한다
                .andExpect(jsonPath("$.totalElements").value(1))
                .andExpect(jsonPath("$.items.length()").value(1))
                .andExpect(jsonPath("$.items[0].reportCount").value(2))
                .andExpect(jsonPath("$.items[0].pendingCount").value(2))
                .andExpect(jsonPath("$.items[0].status").value("PENDING"))
                .andExpect(jsonPath("$.items[0].reasons.length()").value(1))
                .andExpect(jsonPath("$.items[0].reasons[0].reason").value("SPAM"))
                .andExpect(jsonPath("$.items[0].reasons[0].count").value(2))
                .andExpect(jsonPath("$.items[0].reporterNicknames.length()").value(2))
                // 아직 임계값(3) 에 못 미쳤으니 가려지지 않았다
                .andExpect(jsonPath("$.items[0].targetBlinded").value(false));
    }

    /** 사유가 섞이면 많은 순으로 정렬해 내려준다 */
    @Test
    void reasonsAreAggregatedByCount() throws Exception {
        report(saveMember("r1@test.com", "신고자1", MemberRole.USER), "ABUSE");
        report(saveMember("r2@test.com", "신고자2", MemberRole.USER), "SPAM");
        report(saveMember("r3@test.com", "신고자3", MemberRole.USER), "ABUSE");

        mockMvc.perform(get("/api/v1/admin/reports")
                        .header("Authorization", "Bearer " + tokenFor(admin)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.items[0].reportCount").value(3))
                .andExpect(jsonPath("$.items[0].reasons[0].reason").value("ABUSE"))
                .andExpect(jsonPath("$.items[0].reasons[0].count").value(2))
                .andExpect(jsonPath("$.items[0].reasons[1].reason").value("SPAM"))
                .andExpect(jsonPath("$.items[0].reasons[1].count").value(1));
    }

    /** 3건째에 임계값을 넘어 가려진다 — 그 전까지는 노출된 채로 남는다 */
    @Test
    void targetIsBlindedOnlyWhenThresholdIsReached() throws Exception {
        report(saveMember("r1@test.com", "신고자1", MemberRole.USER), "SPAM");
        report(saveMember("r2@test.com", "신고자2", MemberRole.USER), "SPAM");
        assertThat(postRepository.findById(post.getId()).orElseThrow().isBlinded()).isFalse();

        mockMvc.perform(post("/api/v1/reports")
                        .header("Authorization", "Bearer "
                                + tokenFor(saveMember("r3@test.com", "신고자3", MemberRole.USER)))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(reportBody("SPAM")))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.targetBlinded").value(true));

        assertThat(postRepository.findById(post.getId()).orElseThrow().isBlinded()).isTrue();
    }

    /** 조치는 대상 전체에 적용된다 — 한 건만 바뀌면 나머지가 미처리로 남아 목록에 계속 뜬다 */
    @Test
    void blindResolvesEveryReportOnTheTarget() throws Exception {
        report(saveMember("r1@test.com", "신고자1", MemberRole.USER), "SPAM");
        report(saveMember("r2@test.com", "신고자2", MemberRole.USER), "ABUSE");
        Long representative = reportRepository.findAll().getFirst().getId();

        mockMvc.perform(post("/api/v1/admin/reports/{id}/blind", representative)
                        .header("Authorization", "Bearer " + tokenFor(admin)))
                .andExpect(status().isNoContent());

        assertThat(reportRepository.findAll())
                .allMatch(report -> report.getStatus() == ReportStatus.RESOLVED_BLIND);

        mockMvc.perform(get("/api/v1/admin/reports?status=PENDING")
                        .header("Authorization", "Bearer " + tokenFor(admin)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.totalElements").value(0));
    }

    /**
     * 관리자가 기각한 뒤 새 신고가 하나 들어와도 곧바로 다시 가려지면 안 된다.
     * 임계값이 전체 누적을 세면 과거 기각분까지 합산돼 관리자의 판단이 무시된다.
     */
    @Test
    void dismissedReportsDoNotCountTowardTheThresholdAgain() throws Exception {
        report(saveMember("r1@test.com", "신고자1", MemberRole.USER), "SPAM");
        report(saveMember("r2@test.com", "신고자2", MemberRole.USER), "SPAM");
        report(saveMember("r3@test.com", "신고자3", MemberRole.USER), "SPAM");
        Long representative = reportRepository.findAll().getFirst().getId();

        mockMvc.perform(post("/api/v1/admin/reports/{id}/restore", representative)
                        .header("Authorization", "Bearer " + tokenFor(admin)))
                .andExpect(status().isNoContent());
        assertThat(postRepository.findById(post.getId()).orElseThrow().isBlinded()).isFalse();

        // 기각 뒤 첫 신고 — 누적은 4건이지만 미처리는 1건이라 아직 가리지 않는다
        mockMvc.perform(post("/api/v1/reports")
                        .header("Authorization", "Bearer "
                                + tokenFor(saveMember("r4@test.com", "신고자4", MemberRole.USER)))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(reportBody("SPAM")))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.targetBlinded").value(false));

        // 그룹은 미처리가 하나라도 있으면 PENDING 으로 보여야 목록에서 놓치지 않는다
        mockMvc.perform(get("/api/v1/admin/reports?status=PENDING")
                        .header("Authorization", "Bearer " + tokenFor(admin)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.totalElements").value(1))
                .andExpect(jsonPath("$.items[0].reportCount").value(4))
                .andExpect(jsonPath("$.items[0].pendingCount").value(1));
    }

    /* ── helpers ─────────────────────────────────────────── */

    private void clean() {
        reportRepository.deleteAll();
        likeRepository.deleteAll();
        commentRepository.deleteAll();
        postRepository.deleteAll();
        memberRepository.deleteAll();
    }

    private String reportBody(String reason) {
        return objectMapper.writeValueAsString(Map.of(
                "targetType", "POST",
                "targetId", post.getId(),
                "reason", reason));
    }

    private void report(Member reporter, String reason) throws Exception {
        mockMvc.perform(post("/api/v1/reports")
                        .header("Authorization", "Bearer " + tokenFor(reporter))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(reportBody(reason)))
                .andExpect(status().isCreated());
    }

    private Member saveMember(String email, String nickname, MemberRole role) {
        return memberRepository.save(Member.builder()
                .email(email)
                .password("encoded")
                .nickname(nickname)
                .role(role)
                .build());
    }

    private String tokenFor(Member member) {
        return jwtTokenProvider.createToken(member);
    }
}
