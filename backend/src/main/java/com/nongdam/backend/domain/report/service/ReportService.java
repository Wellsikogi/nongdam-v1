package com.nongdam.backend.domain.report.service;

import com.nongdam.backend.domain.community.entity.FreeBoardComment;
import com.nongdam.backend.domain.community.entity.FreeBoardPost;
import com.nongdam.backend.domain.community.repository.FreeBoardCommentRepository;
import com.nongdam.backend.domain.community.repository.FreeBoardPostRepository;
import com.nongdam.backend.domain.community.repository.FreeBoardPostLikeRepository;
import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.member.repository.MemberRepository;
import com.nongdam.backend.domain.report.dto.AdminReportPageResponse;
import com.nongdam.backend.domain.report.dto.AdminReportResponse;
import com.nongdam.backend.domain.report.dto.AdminReportTarget;
import com.nongdam.backend.domain.report.dto.ReportCreateRequest;
import com.nongdam.backend.domain.report.dto.ReportCreateResponse;
import com.nongdam.backend.domain.report.dto.MemberSanctionResponse;
import com.nongdam.backend.domain.report.dto.SanctionRequest;
import com.nongdam.backend.domain.report.dto.SanctionResponse;
import com.nongdam.backend.domain.report.dto.SanctionResult;
import com.nongdam.backend.domain.report.entity.PostReport;
import com.nongdam.backend.domain.report.entity.ReportStatus;
import com.nongdam.backend.domain.report.entity.ReportTargetType;
import com.nongdam.backend.domain.report.repository.PostReportRepository;
import com.nongdam.backend.domain.report.repository.ReportGroupRow;
import com.nongdam.backend.domain.member.entity.MemberRole;
import com.nongdam.backend.global.exception.DuplicateReportException;
import com.nongdam.backend.global.storage.FileStorageService;
import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.time.LocalDateTime;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class ReportService {

    private final PostReportRepository reportRepository;
    private final FreeBoardPostRepository postRepository;
    private final FreeBoardCommentRepository commentRepository;
    private final FreeBoardPostLikeRepository postLikeRepository;
    private final MemberRepository memberRepository;
    private final FileStorageService fileStorageService;

    /** 기본 정책은 기획서의 신고 접수 즉시 블라인드이며 환경변수로 완화할 수 있다. */
    @Value("${report.blind-threshold:1}")
    private int blindThreshold;

    @Transactional
    public ReportCreateResponse create(ReportCreateRequest request, Authentication authentication) {
        Member reporter = currentMember(authentication);
        ensureTargetExists(request.targetType(), request.targetId());
        if (isOwnContent(reporter, request.targetType(), request.targetId())) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "본인이 작성한 글이나 댓글은 신고할 수 없습니다.");
        }

        if (isTargetBlinded(request.targetType(), request.targetId())) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "이미 블라인드 처리된 대상입니다.");
        }
        if (reportRepository.existsByReporterIdAndTargetTypeAndTargetId(
                reporter.getId(), request.targetType(), request.targetId())) {
            throw new DuplicateReportException();
        }

        PostReport report = reportRepository.save(PostReport.builder()
                .reporter(reporter)
                .targetType(request.targetType())
                .targetId(request.targetId())
                .reason(request.reason())
                .detail(normalizeDetail(request.detail()))
                .build());

        // 임계값은 '미처리' 신고만 센다. 전체 누적으로 세면 관리자가 기각한 뒤
        // 새 신고 한 건만 들어와도 과거 신고까지 합산돼 즉시 다시 가려진다.
        boolean targetBlinded = reportRepository.countByTargetTypeAndTargetIdAndStatus(
                request.targetType(), request.targetId(), ReportStatus.PENDING)
                >= Math.max(1, blindThreshold);
        if (targetBlinded) {
            blindTarget(request.targetType(), request.targetId());
        }

        return ReportCreateResponse.builder()
                .reportId(report.getId())
                .status("RECEIVED")
                .targetBlinded(targetBlinded)
                .message(targetBlinded
                        ? "신고가 접수되어 해당 대상이 블라인드 처리되었습니다."
                        : "신고가 접수되었습니다.")
                .build();
    }

    public AdminReportPageResponse list(ReportStatus status, int page, int size) {
        int safePage = Math.max(1, page);
        int safeSize = Math.max(1, Math.min(size, 100));

        // 신고 건이 아니라 '대상' 단위로 한 페이지를 가져온다 — 같은 글에 신고가 여러 건이어도 한 줄이다.
        Page<ReportGroupRow> groups = reportRepository.findTargetGroups(
                statusFilterMode(status), PageRequest.of(safePage - 1, safeSize));

        // 이 페이지에 실린 대상들의 신고를 종류별로 한 번에 읽어, 사유 분포와 신고자를 만든다.
        Map<String, List<PostReport>> reportsByTarget = reportsOf(groups.getContent());
        Map<String, AdminReportTarget> targets = resolveTargets(groups.getContent());

        return AdminReportPageResponse.builder()
                .items(groups.getContent().stream()
                        .map(group -> targetKey(
                                ReportTargetType.valueOf(group.getTargetType()), group.getTargetId()))
                        // 집계와 상세 조회 사이에 신고가 모두 지워진 대상은 만들 수 없으니 건너뛴다
                        .filter(key -> !reportsByTarget.getOrDefault(key, List.of()).isEmpty())
                        .map(key -> AdminReportResponse.from(
                                reportsByTarget.get(key),
                                targets.getOrDefault(key, AdminReportTarget.ofDeleted())))
                        .toList())
                .page(safePage)
                .size(safeSize)
                .totalElements(groups.getTotalElements())
                .totalPages(groups.getTotalPages())
                .build();
    }

    /** 그룹 상태 필터를 리포지토리가 이해하는 mode 값으로 (0=전체) */
    private int statusFilterMode(ReportStatus status) {
        if (status == null) return 0;
        return switch (status) {
            case PENDING -> 1;
            case RESOLVED_BLIND -> 2;
            case DISMISSED -> 3;
        };
    }

    /** 페이지에 실린 대상들의 신고를 대상별로 묶어 온다 (접수 순) */
    private Map<String, List<PostReport>> reportsOf(List<ReportGroupRow> groups) {
        Map<String, List<PostReport>> byTarget = new HashMap<>();
        for (ReportTargetType targetType : ReportTargetType.values()) {
            Set<Long> ids = groups.stream()
                    .filter(group -> group.getTargetType().equals(targetType.name()))
                    .map(ReportGroupRow::getTargetId)
                    .collect(java.util.stream.Collectors.toSet());
            if (ids.isEmpty()) continue;
            reportRepository.findAllWithReporterByTargetTypeAndTargetIdIn(targetType, ids)
                    .forEach(report -> byTarget
                            .computeIfAbsent(targetKey(targetType, report.getTargetId()),
                                    key -> new java.util.ArrayList<>())
                            .add(report));
        }
        return byTarget;
    }

    @Transactional
    public void blind(Long reportId) {
        PostReport report = findReport(reportId);
        blindTarget(report.getTargetType(), report.getTargetId());
        resolveAllForTarget(report, PostReport::resolveBlind);
    }

    @Transactional
    public void restore(Long reportId) {
        PostReport report = findReport(reportId);
        restoreTarget(report.getTargetType(), report.getTargetId());
        resolveAllForTarget(report, PostReport::dismiss);
    }

    /**
     * 조치는 신고 한 건이 아니라 <b>대상 전체</b>에 적용한다.
     * 한 건만 상태를 바꾸면 같은 글에 달린 나머지 신고가 미처리로 남아 목록에 계속 뜬다.
     */
    private void resolveAllForTarget(PostReport report, java.util.function.Consumer<PostReport> action) {
        reportRepository
                .findAllByTargetTypeAndTargetId(report.getTargetType(), report.getTargetId())
                .forEach(action);
    }

    /** 관리자가 신고 건과 무관하게 자유게시판 게시글을 직접 삭제한다. */
    @Transactional
    public void deletePostAsAdmin(Long postId) {
        FreeBoardPost post = postRepository.findById(postId)
                .orElseThrow(() -> new ResponseStatusException(
                        HttpStatus.NOT_FOUND, "게시글을 찾을 수 없습니다."));
        post.getImages().stream()
                .map(image -> image.getUrl())
                .forEach(fileStorageService::delete);
        // PostgreSQL FK에는 cascade가 있지만, 애플리케이션에서도 좋아요를 명시적으로
        // 정리해 H2 테스트와 다른 DB 설정에서도 관리자 삭제가 동일하게 동작하게 한다.
        postLikeRepository.deleteAllByPostId(postId);
        postRepository.delete(post);
    }

    /** 신고 대상 작성자를 제재하고, 신고 대상 콘텐츠를 물리적으로 삭제한다. */
    @Transactional
    public SanctionResponse sanction(Long reportId, SanctionRequest request) {
        PostReport report = findReport(reportId);
        Member targetMember;

        if (report.getTargetType() == ReportTargetType.POST) {
            FreeBoardPost post = postRepository.findById(report.getTargetId())
                    .orElseThrow(() -> new ResponseStatusException(
                            HttpStatus.NOT_FOUND, "신고 대상 게시글을 찾을 수 없습니다."));
            targetMember = post.getMember();
        } else {
            FreeBoardComment comment = commentRepository.findById(report.getTargetId())
                    .orElseThrow(() -> new ResponseStatusException(
                            HttpStatus.NOT_FOUND, "신고 대상 댓글을 찾을 수 없습니다."));
            targetMember = comment.getMember();
        }

        ensureSanctionable(targetMember);
        SanctionResult result = applySanction(targetMember, request);
        resolveAllForTarget(report, PostReport::resolveBlind);
        boolean reportedTargetDeleted = report.getTargetType() == ReportTargetType.POST
                ? !postRepository.existsById(report.getTargetId())
                : !commentRepository.existsById(report.getTargetId());
        SanctionResult responseResult = new SanctionResult(
                result.contentDeletionDays(), result.deletePosts(), result.deleteComments(),
                result.deletedPostCount(), result.deletedCommentCount(), reportedTargetDeleted);
        return SanctionResponse.from(report, targetMember, responseResult);
    }

    /** 허위 신고자 등 신고 대상과 무관한 회원을 관리자가 직접 제재한다. */
    @Transactional
    public MemberSanctionResponse sanctionMember(Long memberId, SanctionRequest request) {
        Member member = memberRepository.findByIdAndIsDeletedFalse(memberId)
                .orElseThrow(() -> new ResponseStatusException(
                        HttpStatus.NOT_FOUND, "제재할 회원을 찾을 수 없습니다."));
        ensureSanctionable(member);
        SanctionResult result = applySanction(member, request);
        return MemberSanctionResponse.from(member, result);
    }

    private SanctionResult applySanction(Member member, SanctionRequest request) {
        LocalDateTime actionAt = LocalDateTime.now();
        SanctionResult result = deleteRecentContent(member, request, actionAt);
        member.suspend(actionAt.plusDays(request.suspensionDays()), normalizeDetail(request.reason()));
        return result;
    }

    /** 게시글을 삭제하면 게시글에 달린 댓글도 기간과 관계없이 함께 삭제한다. */
    private SanctionResult deleteRecentContent(Member member, SanctionRequest request,
                                               LocalDateTime actionAt) {
        int deletionDays = request.contentDeletionDays() == null
                ? 0 : request.contentDeletionDays();
        boolean deletePosts = Boolean.TRUE.equals(request.deletePosts());
        boolean deleteComments = Boolean.TRUE.equals(request.deleteComments());
        if (deletionDays == 0 || (!deletePosts && !deleteComments)) {
            return new SanctionResult(0, deletePosts, deleteComments, 0, 0, false);
        }

        LocalDateTime from = actionAt.minusDays(deletionDays);
        List<FreeBoardPost> posts = deletePosts
                ? postRepository.findAllByMemberIdAndCreatedAtGreaterThanEqual(member.getId(), from)
                : List.of();
        List<FreeBoardComment> comments = deleteComments
                ? commentRepository.findAllByMemberIdAndCreatedAtGreaterThanEqual(member.getId(), from)
                : List.of();

        Set<Long> deletedPostIds = posts.stream().map(FreeBoardPost::getId).collect(java.util.stream.Collectors.toSet());
        List<FreeBoardComment> commentsOutsideDeletedPosts = comments.stream()
                .filter(comment -> !deletedPostIds.contains(comment.getPost().getId()))
                .toList();
        int attachedCommentCount = posts.stream()
                .mapToInt(post -> post.getComments().size())
                .sum();

        if (!commentsOutsideDeletedPosts.isEmpty()) {
            commentRepository.deleteAll(commentsOutsideDeletedPosts);
        }
        posts.forEach(post -> post.getImages().stream()
                .map(image -> image.getUrl())
                .forEach(fileStorageService::delete));
        if (!posts.isEmpty()) {
            postRepository.deleteAll(posts);
        }

        return new SanctionResult(
                deletionDays, deletePosts, deleteComments,
                posts.size(), commentsOutsideDeletedPosts.size() + attachedCommentCount, false);
    }

    /**
     * 신고 목록에 실린 대상들을 종류별로 한 번에 읽어 {@code "POST:12"} 형태의 키로 묶는다.
     * 게시글과 댓글은 id 공간이 겹치므로 종류를 키에 붙여야 한다.
     *
     * <p>여기서 찾히지 않은 대상은 이미 삭제된 것이다 — 신고 테이블에는 대상 FK 가 없어
     * 관리자가 글을 지워도 신고 행은 그대로 남는다.
     */
    private Map<String, AdminReportTarget> resolveTargets(List<ReportGroupRow> groups) {
        Set<Long> postIds = targetIdsOf(groups, ReportTargetType.POST);
        Set<Long> commentIds = targetIdsOf(groups, ReportTargetType.COMMENT);
        Map<String, AdminReportTarget> resolved = new HashMap<>();

        if (!postIds.isEmpty()) {
            postRepository.findAllWithMemberByIdIn(postIds).forEach(post ->
                    resolved.put(targetKey(ReportTargetType.POST, post.getId()), AdminReportTarget.of(post)));
        }
        if (!commentIds.isEmpty()) {
            commentRepository.findAllWithPostAndMemberByIdIn(commentIds).forEach(comment ->
                    resolved.put(targetKey(ReportTargetType.COMMENT, comment.getId()),
                            AdminReportTarget.of(comment)));
        }
        return resolved;
    }

    private Set<Long> targetIdsOf(List<ReportGroupRow> groups, ReportTargetType targetType) {
        return groups.stream()
                .filter(group -> group.getTargetType().equals(targetType.name()))
                .map(ReportGroupRow::getTargetId)
                .collect(java.util.stream.Collectors.toSet());
    }

    private String targetKey(ReportTargetType targetType, Long targetId) {
        return targetType.name() + ":" + targetId;
    }

    private PostReport findReport(Long reportId) {
        return reportRepository.findById(reportId)
                .orElseThrow(() -> new ResponseStatusException(
                        HttpStatus.NOT_FOUND, "신고 내역을 찾을 수 없습니다."));
    }

    /** 화면은 내 글의 신고 버튼을 숨기지만(board.ts isMine) API 로 직접 보내면 통과했다. */
    private boolean isOwnContent(Member reporter, ReportTargetType targetType, Long targetId) {
        Long authorId = targetType == ReportTargetType.POST
                ? postRepository.findById(targetId).map(post -> post.getMember().getId()).orElse(null)
                : commentRepository.findById(targetId).map(comment -> comment.getMember().getId()).orElse(null);
        return reporter.getId().equals(authorId);
    }

    private void ensureTargetExists(ReportTargetType targetType, Long targetId) {
        boolean exists = targetType == ReportTargetType.POST
                ? postRepository.existsById(targetId)
                : commentRepository.existsById(targetId);
        if (!exists) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, "신고 대상을 찾을 수 없습니다.");
        }
    }

    private boolean isTargetBlinded(ReportTargetType targetType, Long targetId) {
        return targetType == ReportTargetType.POST
                ? postRepository.findById(targetId).map(FreeBoardPost::isBlinded).orElse(false)
                : commentRepository.findById(targetId).map(FreeBoardComment::isBlinded).orElse(false);
    }

    private void blindTarget(ReportTargetType targetType, Long targetId) {
        if (targetType == ReportTargetType.POST) {
            postRepository.findById(targetId)
                    .orElseThrow(() -> new ResponseStatusException(
                            HttpStatus.NOT_FOUND, "신고 대상을 찾을 수 없습니다."))
                    .blind();
        } else {
            commentRepository.findById(targetId)
                    .orElseThrow(() -> new ResponseStatusException(
                            HttpStatus.NOT_FOUND, "신고 대상을 찾을 수 없습니다."))
                    .blind();
        }
    }

    private void restoreTarget(ReportTargetType targetType, Long targetId) {
        if (targetType == ReportTargetType.POST) {
            postRepository.findById(targetId)
                    .orElseThrow(() -> new ResponseStatusException(
                            HttpStatus.NOT_FOUND, "신고 대상을 찾을 수 없습니다."))
                    .restore();
        } else {
            commentRepository.findById(targetId)
                    .orElseThrow(() -> new ResponseStatusException(
                            HttpStatus.NOT_FOUND, "신고 대상을 찾을 수 없습니다."))
                    .restore();
        }
    }

    private Member currentMember(Authentication authentication) {
        if (authentication == null || !(authentication.getPrincipal() instanceof Long memberId)) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "로그인이 필요합니다.");
        }
        return memberRepository.findById(memberId)
                .orElseThrow(() -> new ResponseStatusException(
                        HttpStatus.UNAUTHORIZED, "로그인이 필요합니다."));
    }

    private String normalizeDetail(String detail) {
        if (detail == null) return null;
        String normalized = detail.trim();
        return normalized.isEmpty() ? null : normalized;
    }

    private void ensureSanctionable(Member member) {
        if (member.getRole() == MemberRole.ADMIN) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "관리자 계정은 제재할 수 없습니다.");
        }
    }
}
