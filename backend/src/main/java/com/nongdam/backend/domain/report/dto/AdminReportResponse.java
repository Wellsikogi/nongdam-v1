package com.nongdam.backend.domain.report.dto;

import com.nongdam.backend.domain.report.entity.PostReport;
import com.nongdam.backend.domain.report.entity.ReportStatus;
import lombok.Builder;
import lombok.Getter;

import java.time.LocalDateTime;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 관리자 신고 목록의 한 행 = <b>신고 대상 하나</b>.
 *
 * <p>예전에는 신고 1건이 1행이라, 같은 글에 신고가 3건 들어오면 목록에 3줄이 떴다.
 * 관리자가 한 사안을 세 번 마주치고, 각 줄이 같은 누적 수를 반복해 보여줬다.
 * 이제는 대상 단위로 묶고 사유 분포와 신고자를 함께 싣는다.
 */
@Getter
@Builder
public class AdminReportResponse {
    /**
     * 조치 API(blind/restore/sanction)에 넘길 <b>대표</b> 신고 id — 그 대상의 가장 오래된 신고다.
     * 조치는 대상 단위로 일괄 적용되므로 그룹 안 어느 신고를 넘겨도 결과는 같다.
     */
    private Long reportId;
    private String targetType;
    private Long targetId;

    /** 이 대상에 접수된 신고 총 건수 */
    private long reportCount;
    /** 그중 아직 처리되지 않은 건수 — 블라인드 임계값이 세는 값이다 */
    private long pendingCount;
    /** 사유별 건수 (많은 순) — "스팸 2 · 욕설 1" 처럼 보여주기 위한 것 */
    private List<ReasonCount> reasons;
    /** 신고자 닉네임 (접수 순, 중복 없음) */
    private List<String> reporterNicknames;
    /** 신고자들이 남긴 상세 사유 (빈 것은 제외) */
    private List<String> details;

    /** 그룹 상태 — 미처리가 하나라도 있으면 PENDING */
    private String status;
    private boolean targetBlinded;

    private LocalDateTime firstReportedAt;
    private LocalDateTime lastReportedAt;

    /* ── 신고 대상 정보 ────────────────────────────────────── */
    private Long targetPostId;
    private String targetTitle;
    private String targetContentPreview;
    private String targetAuthorNickname;
    private boolean targetDeleted;

    /** 사유 한 종류의 건수 */
    public record ReasonCount(String reason, long count) {
    }

    /**
     * @param reports 이 대상에 달린 신고 전부 (접수 순). 비어 있을 수 없다.
     */
    public static AdminReportResponse from(List<PostReport> reports, AdminReportTarget target) {
        PostReport representative = reports.getFirst();
        long pendingCount = reports.stream()
                .filter(report -> report.getStatus() == ReportStatus.PENDING)
                .count();

        return AdminReportResponse.builder()
                .reportId(representative.getId())
                .targetType(representative.getTargetType().name())
                .targetId(representative.getTargetId())
                .reportCount(reports.size())
                .pendingCount(pendingCount)
                .reasons(reasonCounts(reports))
                .reporterNicknames(reports.stream()
                        .map(report -> report.getReporter().getNickname())
                        .distinct()
                        .toList())
                .details(reports.stream()
                        .map(PostReport::getDetail)
                        .filter(detail -> detail != null && !detail.isBlank())
                        .toList())
                .status(groupStatus(reports, pendingCount).name())
                .targetBlinded(target.blinded())
                .firstReportedAt(representative.getCreatedAt())
                .lastReportedAt(reports.stream()
                        .map(PostReport::getCreatedAt)
                        .max(Comparator.naturalOrder())
                        .orElse(representative.getCreatedAt()))
                .targetPostId(target.postId())
                .targetTitle(target.title())
                .targetContentPreview(target.contentPreview())
                .targetAuthorNickname(target.authorNickname())
                .targetDeleted(target.deleted())
                .build();
    }

    /**
     * 그룹의 상태. 관리자는 "처리할 게 남았나"를 먼저 보므로 <b>미처리 우선</b>이다.
     * 기각한 뒤 새 신고가 들어오면 그룹 안에 상태가 섞이는데, 그 경우 PENDING 으로 보여야
     * 목록에서 놓치지 않는다.
     */
    private static ReportStatus groupStatus(List<PostReport> reports, long pendingCount) {
        if (pendingCount > 0) return ReportStatus.PENDING;
        boolean anyBlinded = reports.stream()
                .anyMatch(report -> report.getStatus() == ReportStatus.RESOLVED_BLIND);
        return anyBlinded ? ReportStatus.RESOLVED_BLIND : ReportStatus.DISMISSED;
    }

    /** 사유별 건수를 많은 순으로. 같은 건수면 접수가 먼저인 사유가 앞에 온다. */
    private static List<ReasonCount> reasonCounts(List<PostReport> reports) {
        Map<String, Long> counts = new LinkedHashMap<>();
        reports.forEach(report ->
                counts.merge(report.getReason().name(), 1L, Long::sum));
        return counts.entrySet().stream()
                .sorted(Map.Entry.<String, Long>comparingByValue().reversed())
                .map(entry -> new ReasonCount(entry.getKey(), entry.getValue()))
                .toList();
    }
}
