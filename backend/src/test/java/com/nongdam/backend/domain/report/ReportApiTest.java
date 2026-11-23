package com.nongdam.backend.domain.report;

import com.nongdam.backend.domain.community.entity.FreeBoardComment;
import com.nongdam.backend.domain.community.entity.FreeBoardPost;
import com.nongdam.backend.domain.community.entity.FreeBoardPostLike;
import com.nongdam.backend.domain.community.repository.FreeBoardCommentRepository;
import com.nongdam.backend.domain.community.repository.FreeBoardPostLikeRepository;
import com.nongdam.backend.domain.community.repository.FreeBoardPostRepository;
import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.member.entity.MemberRole;
import com.nongdam.backend.domain.member.repository.MemberRepository;
import com.nongdam.backend.domain.report.repository.PostReportRepository;
import com.nongdam.backend.global.security.JwtTokenProvider;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import tools.jackson.databind.ObjectMapper;

import java.time.LocalDateTime;
import java.util.Map;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("test")
// 임계값을 못박는다. 비워두면 실행 환경의 REPORT_BLIND_THRESHOLD(개발 컨테이너는 3)가
// 새어 들어와 "신고 1건에 바로 가려진다"를 전제한 이 클래스가 환경에 따라 실패한다.
// 환경변수는 application-test.yaml 보다 우선순위가 높아 yaml 로는 막을 수 없다.
// 누적 임계값 시나리오는 ReportGroupingApiTest 가 같은 방식으로 3을 올려 쓴다.
@TestPropertySource(properties = "report.blind-threshold=1")
class ReportApiTest {

    @Autowired MockMvc mockMvc;
    @Autowired ObjectMapper objectMapper;
    @Autowired JwtTokenProvider jwtTokenProvider;
    @Autowired MemberRepository memberRepository;
    @Autowired FreeBoardPostRepository postRepository;
    @Autowired FreeBoardCommentRepository commentRepository;
    @Autowired FreeBoardPostLikeRepository likeRepository;
    @Autowired PostReportRepository reportRepository;

    private Member owner;
    private Member reporter;
    private Member admin;
    private FreeBoardPost post;

    @BeforeEach
    void setUp() {
        reportRepository.deleteAll();
        likeRepository.deleteAll();
        commentRepository.deleteAll();
        postRepository.deleteAll();
        memberRepository.deleteAll();

        owner = saveMember("report-owner@test.com", "게시글작성자", MemberRole.USER);
        reporter = saveMember("reporter@test.com", "신고자", MemberRole.USER);
        admin = saveMember("report-admin@test.com", "관리자", MemberRole.ADMIN);
        post = postRepository.save(FreeBoardPost.builder()
                .member(owner)
                .title("신고 테스트 게시글")
                .content("신고 기능을 검증하기 위한 게시글입니다.")
                .build());
    }

    @AfterEach
    void tearDown() {
        reportRepository.deleteAll();
        likeRepository.deleteAll();
        commentRepository.deleteAll();
        postRepository.deleteAll();
        memberRepository.deleteAll();
    }

    @Test
    void reportingPostBlindsItAndPreventsDuplicateReports() throws Exception {
        String body = objectMapper.writeValueAsString(Map.of(
                "targetType", "POST",
                "targetId", post.getId(),
                "reason", "SPAM",
                "detail", "광고성 게시글입니다."));

        mockMvc.perform(post("/api/v1/reports")
                        .header("Authorization", "Bearer " + tokenFor(reporter))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.status").value("RECEIVED"))
                .andExpect(jsonPath("$.targetBlinded").value(true));

        mockMvc.perform(post("/api/v1/reports")
                        .header("Authorization", "Bearer " + tokenFor(reporter))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body))
                .andExpect(status().isConflict());

        mockMvc.perform(get("/api/v1/free-posts/{postId}", post.getId()))
                .andExpect(status().isForbidden());

        mockMvc.perform(get("/api/v1/free-posts/{postId}", post.getId())
                        .header("Authorization", "Bearer " + tokenFor(owner)))
                .andExpect(status().isOk());
    }

    @Test
    void onlyAdminCanListAndRestoreReports() throws Exception {
        String body = objectMapper.writeValueAsString(Map.of(
                "targetType", "POST",
                "targetId", post.getId(),
                "reason", "ABUSE"));

        mockMvc.perform(post("/api/v1/reports")
                        .header("Authorization", "Bearer " + tokenFor(reporter))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body))
                .andExpect(status().isCreated());

        Long reportId = reportRepository.findAll().getFirst().getId();

        mockMvc.perform(get("/api/v1/admin/reports")
                        .header("Authorization", "Bearer " + tokenFor(reporter)))
                .andExpect(status().isForbidden());

        mockMvc.perform(get("/api/v1/admin/reports")
                        .header("Authorization", "Bearer " + tokenFor(admin)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.totalElements").value(1))
                .andExpect(jsonPath("$.items[0].targetBlinded").value(true));

        mockMvc.perform(post("/api/v1/admin/reports/{reportId}/restore", reportId)
                        .header("Authorization", "Bearer " + tokenFor(admin)))
                .andExpect(status().isNoContent());

        mockMvc.perform(get("/api/v1/free-posts/{postId}", post.getId()))
                .andExpect(status().isOk());
    }

    private static final String BLINDED_COMMENT_CONTENT = "신고 대상 댓글입니다.";

    /**
     * 신고된 댓글은 목록에서 사라지지 않는다 — 자리를 지킨 채 본문만 가려진다.
     * 빼버리면 사용자에게는 삭제된 것처럼 보여서, 화면이 "숨김 처리된 댓글" 안내를
     * 그 자리에 놓을 수 없다.
     */
    @Test
    void reportedCommentStaysInListWithContentMasked() throws Exception {
        FreeBoardComment comment = blindedComment(saveMember("commenter@test.com", "댓글작성자", MemberRole.USER));

        mockMvc.perform(get("/api/v1/free-posts/{postId}/comments", post.getId()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.length()").value(1))
                .andExpect(jsonPath("$[0].id").value(String.valueOf(comment.getId())))
                .andExpect(jsonPath("$[0].blinded").value(true))
                .andExpect(jsonPath("$[0].content").value(""));
    }

    /**
     * 원문 마스킹은 권한에 따라 갈린다. 플래그만 내리고 본문을 그대로 실으면
     * 개발자도구나 curl 로 가려진 내용이 읽혀 숨김 처리가 화면에서만 이뤄지는 셈이 된다.
     * 그래서 갈래마다 응답 본문을 직접 확인한다.
     *
     * 게시글 작성자(owner)와 댓글 작성자(commenter)를 일부러 다른 회원으로 두어,
     * "게시글 작성자라서 보이는 것"과 "댓글 작성자라서 보이는 것"이 섞이지 않게 한다.
     */
    @Test
    void blindedCommentContentIsMaskedForEveryoneExceptAdmin() throws Exception {
        Member commenter = saveMember("commenter@test.com", "댓글작성자", MemberRole.USER);
        blindedComment(commenter);

        // 비로그인 — 가려짐
        expectFirstComment(null, "", true);
        // 제3자 일반 회원 — 가려짐
        expectFirstComment(reporter, "", true);
        // 댓글 작성자 본인 — 가려짐
        expectFirstComment(commenter, "", true);
        // 게시글 작성자 — 가려짐. 자기 글에 달렸다는 이유로 예외를 두지 않는다.
        expectFirstComment(owner, "", true);
        // 관리자 — 신고를 판단해야 하므로 원문을 본다
        expectFirstComment(admin, BLINDED_COMMENT_CONTENT, true);
    }

    /** 신고되지 않은 댓글은 누구에게나 본문 그대로 보인다 — 마스킹이 과하게 걸리지 않는지 */
    @Test
    void normalCommentIsNotMaskedForAnyone() throws Exception {
        commentRepository.save(FreeBoardComment.builder()
                .post(post)
                .member(owner)
                .content("평범한 댓글입니다.")
                .build());

        expectFirstComment(null, "평범한 댓글입니다.", false);
        expectFirstComment(reporter, "평범한 댓글입니다.", false);
        expectFirstComment(admin, "평범한 댓글입니다.", false);
    }

    /**
     * 관리자 신고 목록은 대상 정보를 함께 실어야 한다.
     * 특히 <b>댓글</b>은 단건 조회 API 가 없어, 여기서 안 주면 관리자 화면이
     * 댓글 내용을 영영 보여줄 수 없다.
     */
    @Test
    void adminReportListCarriesCommentTargetDetails() throws Exception {
        Member commenter = saveMember("commenter@test.com", "댓글작성자", MemberRole.USER);
        FreeBoardComment comment = blindedComment(commenter);

        mockMvc.perform(get("/api/v1/admin/reports")
                        .header("Authorization", "Bearer " + tokenFor(admin)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.items[0].targetType").value("COMMENT"))
                .andExpect(jsonPath("$.items[0].targetId").value(comment.getId()))
                // 소속 게시글로 이동할 수 있어야 한다
                .andExpect(jsonPath("$.items[0].targetPostId").value(post.getId()))
                // 제목은 소속 게시글, 본문과 작성자는 댓글 것
                .andExpect(jsonPath("$.items[0].targetTitle").value(post.getTitle()))
                .andExpect(jsonPath("$.items[0].targetContentPreview").value(BLINDED_COMMENT_CONTENT))
                .andExpect(jsonPath("$.items[0].targetAuthorNickname").value("댓글작성자"))
                .andExpect(jsonPath("$.items[0].targetDeleted").value(false))
                .andExpect(jsonPath("$.items[0].targetBlinded").value(true));
    }

    /** 게시글 신고는 대상 글 자신이 소속 글이다 */
    @Test
    void adminReportListCarriesPostTargetDetails() throws Exception {
        String body = objectMapper.writeValueAsString(Map.of(
                "targetType", "POST",
                "targetId", post.getId(),
                "reason", "SPAM"));
        mockMvc.perform(post("/api/v1/reports")
                        .header("Authorization", "Bearer " + tokenFor(reporter))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body))
                .andExpect(status().isCreated());

        mockMvc.perform(get("/api/v1/admin/reports")
                        .header("Authorization", "Bearer " + tokenFor(admin)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.items[0].targetPostId").value(post.getId()))
                .andExpect(jsonPath("$.items[0].targetTitle").value(post.getTitle()))
                .andExpect(jsonPath("$.items[0].targetContentPreview").value(post.getContent()))
                .andExpect(jsonPath("$.items[0].targetAuthorNickname").value(owner.getNickname()))
                .andExpect(jsonPath("$.items[0].targetDeleted").value(false));
    }

    /**
     * 관리자가 글을 지워도 신고 행은 남는다 (post_reports 에 대상 FK 가 없다).
     * 그 행은 targetDeleted=true 로 내려와야 화면이 "삭제된 게시글"로 표시할 수 있다.
     */
    @Test
    void deletedTargetIsMarkedInAdminReportList() throws Exception {
        String body = objectMapper.writeValueAsString(Map.of(
                "targetType", "POST",
                "targetId", post.getId(),
                "reason", "SPAM"));
        mockMvc.perform(post("/api/v1/reports")
                        .header("Authorization", "Bearer " + tokenFor(reporter))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body))
                .andExpect(status().isCreated());

        mockMvc.perform(delete("/api/v1/admin/posts/{postId}", post.getId())
                        .header("Authorization", "Bearer " + tokenFor(admin)))
                .andExpect(status().isNoContent());

        mockMvc.perform(get("/api/v1/admin/reports")
                        .header("Authorization", "Bearer " + tokenFor(admin)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.items[0].targetDeleted").value(true))
                .andExpect(jsonPath("$.items[0].targetTitle").doesNotExist())
                .andExpect(jsonPath("$.items[0].targetContentPreview").doesNotExist())
                .andExpect(jsonPath("$.items[0].targetBlinded").value(false));
    }

    /** 작성자 본인의 마이페이지에는 블라인드된 자기 글이 blinded=true 로 실려야 한다 */
    @Test
    void myPageExposesBlindedFlagOnOwnPost() throws Exception {
        String body = objectMapper.writeValueAsString(Map.of(
                "targetType", "POST",
                "targetId", post.getId(),
                "reason", "ABUSE"));

        mockMvc.perform(post("/api/v1/reports")
                        .header("Authorization", "Bearer " + tokenFor(reporter))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body))
                .andExpect(status().isCreated());

        mockMvc.perform(get("/api/v1/me/free-posts")
                        .header("Authorization", "Bearer " + tokenFor(owner)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.items.length()").value(1))
                .andExpect(jsonPath("$.items[0].blinded").value(true));
    }

    /** 주어진 회원이 쓴 댓글 하나를 신고해 블라인드 상태로 만들어 돌려준다 */
    private FreeBoardComment blindedComment(Member author) throws Exception {
        FreeBoardComment comment = commentRepository.save(FreeBoardComment.builder()
                .post(post)
                .member(author)
                .content(BLINDED_COMMENT_CONTENT)
                .build());

        String body = objectMapper.writeValueAsString(Map.of(
                "targetType", "COMMENT",
                "targetId", comment.getId(),
                "reason", "ABUSE"));

        mockMvc.perform(post("/api/v1/reports")
                        .header("Authorization", "Bearer " + tokenFor(reporter))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.targetBlinded").value(true));
        return comment;
    }

    /** 댓글 목록의 첫 항목이 기대한 본문·플래그로 오는지 확인한다. viewer 가 null 이면 비로그인 */
    private void expectFirstComment(Member viewer, String expectedContent, boolean expectedBlinded)
            throws Exception {
        var request = get("/api/v1/free-posts/{postId}/comments", post.getId());
        if (viewer != null) {
            request = request.header("Authorization", "Bearer " + tokenFor(viewer));
        }
        mockMvc.perform(request)
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.length()").value(1))
                .andExpect(jsonPath("$[0].blinded").value(expectedBlinded))
                .andExpect(jsonPath("$[0].content").value(expectedContent));
    }

    @Test
    void adminSanctionSuspendsPostAuthorAndPermanentlyDeletesPost() throws Exception {
        String reportBody = objectMapper.writeValueAsString(Map.of(
                "targetType", "POST",
                "targetId", post.getId(),
                "reason", "SPAM"));

        mockMvc.perform(post("/api/v1/reports")
                        .header("Authorization", "Bearer " + tokenFor(reporter))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(reportBody))
                .andExpect(status().isCreated());

        Long reportId = reportRepository.findAll().getFirst().getId();
        String sanctionBody = objectMapper.writeValueAsString(Map.of(
                "suspensionDays", 7,
                "contentDeletionDays", 7,
                "deletePosts", true,
                "deleteComments", false,
                "reason", "반복적인 광고 게시글"));

        mockMvc.perform(post("/api/v1/admin/reports/{reportId}/sanction", reportId)
                        .header("Authorization", "Bearer " + tokenFor(admin))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(sanctionBody))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.memberId").value(owner.getId()))
                .andExpect(jsonPath("$.targetDeleted").value(true))
                .andExpect(jsonPath("$.reportStatus").value("RESOLVED_BLIND"))
                .andExpect(jsonPath("$.deletedPostCount").value(1))
                .andExpect(jsonPath("$.deletedCommentCount").value(0));

        Member sanctionedOwner = memberRepository.findById(owner.getId()).orElseThrow();
        org.assertj.core.api.Assertions.assertThat(sanctionedOwner.isSuspended()).isTrue();
        org.assertj.core.api.Assertions.assertThat(postRepository.findById(post.getId())).isEmpty();
        mockMvc.perform(get("/api/v1/free-posts/{postId}", post.getId()))
                .andExpect(status().isNotFound());
    }

    @Test
    void adminSanctionSuspendsCommentAuthorAndPermanentlyDeletesComment() throws Exception {
        FreeBoardComment comment = commentRepository.save(FreeBoardComment.builder()
                .post(post)
                .member(owner)
                .content("제재할 댓글입니다.")
                .build());
        String reportBody = objectMapper.writeValueAsString(Map.of(
                "targetType", "COMMENT",
                "targetId", comment.getId(),
                "reason", "ABUSE"));

        mockMvc.perform(post("/api/v1/reports")
                        .header("Authorization", "Bearer " + tokenFor(reporter))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(reportBody))
                .andExpect(status().isCreated());

        Long reportId = reportRepository.findAll().getFirst().getId();
        String sanctionBody = objectMapper.writeValueAsString(Map.of(
                "suspensionDays", 1,
                "contentDeletionDays", 1,
                "deletePosts", false,
                "deleteComments", true));

        mockMvc.perform(post("/api/v1/admin/reports/{reportId}/sanction", reportId)
                        .header("Authorization", "Bearer " + tokenFor(admin))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(sanctionBody))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.targetType").value("COMMENT"))
                .andExpect(jsonPath("$.targetDeleted").value(true));

        org.assertj.core.api.Assertions.assertThat(commentRepository.findById(comment.getId())).isEmpty();
        org.assertj.core.api.Assertions.assertThat(memberRepository.findById(owner.getId()).orElseThrow().isSuspended())
                .isTrue();
    }

    @Test
    void memberSanctionCanDeleteRecentPostsAndAllAttachedComments() throws Exception {
        FreeBoardComment attachedComment = commentRepository.save(FreeBoardComment.builder()
                .post(post)
                .member(reporter)
                .content("게시글에 달린 댓글입니다.")
                .createdAt(LocalDateTime.now().minusDays(30))
                .build());
        String sanctionBody = objectMapper.writeValueAsString(Map.of(
                "suspensionDays", 30,
                "contentDeletionDays", 7,
                "deletePosts", true,
                "deleteComments", false,
                "reason", "허위 신고 누적"));

        mockMvc.perform(post("/api/v1/admin/members/{memberId}/sanction", owner.getId())
                        .header("Authorization", "Bearer " + tokenFor(admin))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(sanctionBody))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.suspendedUntil").exists())
                .andExpect(jsonPath("$.contentDeletionDays").value(7))
                .andExpect(jsonPath("$.deletedPostCount").value(1))
                .andExpect(jsonPath("$.deletedCommentCount").value(1));

        org.assertj.core.api.Assertions.assertThat(postRepository.findById(post.getId())).isEmpty();
        org.assertj.core.api.Assertions.assertThat(commentRepository.findById(attachedComment.getId())).isEmpty();
    }

    @Test
    void onlyAdminCanDirectlyDeleteFreeBoardPost() throws Exception {
        likeRepository.save(FreeBoardPostLike.builder().post(post).member(reporter).build());

        mockMvc.perform(delete("/api/v1/admin/posts/{postId}", post.getId())
                        .header("Authorization", "Bearer " + tokenFor(reporter)))
                .andExpect(status().isForbidden());

        mockMvc.perform(delete("/api/v1/admin/posts/{postId}", post.getId())
                        .header("Authorization", "Bearer " + tokenFor(admin)))
                .andExpect(status().isNoContent());

        org.assertj.core.api.Assertions.assertThat(postRepository.findById(post.getId())).isEmpty();
        org.assertj.core.api.Assertions.assertThat(likeRepository.existsByPostIdAndMemberId(
                post.getId(), reporter.getId())).isFalse();
    }

    @Test
    void sanctionPeriodsCannotExceed365Days() throws Exception {
        String suspensionTooLong = objectMapper.writeValueAsString(Map.of(
                "suspensionDays", 366,
                "contentDeletionDays", 0));
        mockMvc.perform(post("/api/v1/admin/members/{memberId}/sanction", owner.getId())
                        .header("Authorization", "Bearer " + tokenFor(admin))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(suspensionTooLong))
                .andExpect(status().isBadRequest());

        String deletionTooLong = objectMapper.writeValueAsString(Map.of(
                "suspensionDays", 1,
                "contentDeletionDays", 366));
        mockMvc.perform(post("/api/v1/admin/members/{memberId}/sanction", owner.getId())
                        .header("Authorization", "Bearer " + tokenFor(admin))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(deletionTooLong))
                .andExpect(status().isBadRequest());
    }

    @Test
    void ownerCannotReportOwnPostOrComment() throws Exception {
        // 화면은 내 글의 신고 버튼을 숨기지만 API 로 직접 보내면 접수됐다
        String postBody = objectMapper.writeValueAsString(java.util.Map.of(
                "targetType", "POST", "targetId", post.getId(), "reason", "SPAM"));

        mockMvc.perform(post("/api/v1/reports")
                        .header("Authorization", "Bearer " + tokenFor(owner))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(postBody))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.message").value("본인이 작성한 글이나 댓글은 신고할 수 없습니다."));

        FreeBoardComment comment = commentRepository.save(FreeBoardComment.builder()
                .post(post)
                .member(reporter)
                .content("신고자가 직접 쓴 댓글입니다.")
                .build());
        String commentBody = objectMapper.writeValueAsString(java.util.Map.of(
                "targetType", "COMMENT", "targetId", comment.getId(), "reason", "SPAM"));

        mockMvc.perform(post("/api/v1/reports")
                        .header("Authorization", "Bearer " + tokenFor(reporter))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(commentBody))
                .andExpect(status().isBadRequest());

        // 남의 글은 그대로 접수된다
        mockMvc.perform(post("/api/v1/reports")
                        .header("Authorization", "Bearer " + tokenFor(reporter))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(postBody))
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
