package com.nongdam.backend.domain.report.repository;

import java.time.LocalDateTime;

/**
 * 신고를 대상(글·댓글) 단위로 묶은 한 줄.
 *
 * <p>관리자 목록은 신고 건이 아니라 <b>대상</b>이 단위여야 한다. 같은 글에 신고가 3건 들어오면
 * 예전에는 목록에 3줄이 떠서 관리자가 한 사안을 세 번 마주쳤다.
 *
 * <p>{@code firstReportId} 는 그 대상의 가장 오래된 신고 id 다. 조치 API(blind/restore/sanction)가
 * 여전히 신고 id 를 받으므로, 그룹 행을 대표할 값이 하나 필요하다.
 */
public interface ReportGroupRow {
    String getTargetType();

    Long getTargetId();

    /** 이 대상에 접수된 신고 총 건수 (처리 여부 무관) */
    long getReportCount();

    /** 아직 처리되지 않은(PENDING) 신고 수 — 블라인드 임계값이 세는 값이다 */
    long getPendingCount();

    /** 블라인드로 처리된(RESOLVED_BLIND) 신고 수 — 그룹 상태를 정하는 데 쓴다 */
    long getBlindCount();

    /** 그룹을 대표할 신고 id (가장 오래된 것) */
    Long getFirstReportId();

    /** 가장 최근 접수 시각 — 목록 정렬 기준 */
    LocalDateTime getLastReportedAt();
}
