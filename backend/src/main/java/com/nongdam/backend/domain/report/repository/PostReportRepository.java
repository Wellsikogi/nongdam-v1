package com.nongdam.backend.domain.report.repository;

import com.nongdam.backend.domain.report.entity.PostReport;
import com.nongdam.backend.domain.report.entity.ReportStatus;
import com.nongdam.backend.domain.report.entity.ReportTargetType;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.Collection;
import java.util.List;

public interface PostReportRepository extends JpaRepository<PostReport, Long> {

    boolean existsByReporterIdAndTargetTypeAndTargetId(
            Long reporterId, ReportTargetType targetType, Long targetId);

    long countByTargetTypeAndTargetId(ReportTargetType targetType, Long targetId);

    /**
     * 아직 처리되지 않은 신고 수. <b>블라인드 임계값은 이 값으로 센다.</b>
     * 전체 누적으로 세면, 관리자가 기각(DISMISSED)한 뒤 새 신고 한 건만 들어와도
     * 과거 신고까지 합산돼 즉시 다시 가려진다 — 관리자의 판단이 무시된다.
     */
    long countByTargetTypeAndTargetIdAndStatus(
            ReportTargetType targetType, Long targetId, ReportStatus status);

    /** 한 대상에 달린 신고 전부 — 조치를 대상 단위로 일괄 적용할 때 쓴다 */
    List<PostReport> findAllByTargetTypeAndTargetId(ReportTargetType targetType, Long targetId);

    /** 목록에 실린 대상들의 신고를 한 번에 — 사유 분포·신고자 목록을 만든다 */
    @Query("select r from PostReport r join fetch r.reporter "
            + "where r.targetType = :targetType and r.targetId in :targetIds "
            + "order by r.createdAt asc")
    List<PostReport> findAllWithReporterByTargetTypeAndTargetIdIn(
            @Param("targetType") ReportTargetType targetType,
            @Param("targetIds") Collection<Long> targetIds);

    /**
     * 신고를 대상 단위로 묶어 한 페이지 가져온다.
     *
     * <p>{@code mode} 는 그룹 상태 필터다 — 그룹에는 상태가 다른 신고가 섞일 수 있어
     * (기각한 뒤 새 신고가 들어온 경우) 개별 status 로 거를 수 없다. 그룹의 상태는
     * <b>미처리가 하나라도 있으면 PENDING</b>, 아니면 블라인드 처리분이 있으면 RESOLVED_BLIND,
     * 그것도 없으면 DISMISSED 로 본다. 관리자가 "처리할 게 남았나"를 먼저 보기 때문이다.
     *
     * <ul>
     *   <li>0 = 전체</li>
     *   <li>1 = 처리 전(PENDING)</li>
     *   <li>2 = 블라인드 처리(RESOLVED_BLIND)</li>
     *   <li>3 = 복구/기각(DISMISSED)</li>
     * </ul>
     *
     * <p>group by 결과를 페이징하려면 건수도 같은 기준으로 세야 해서 countQuery 를 따로 둔다
     * (파생 테이블을 감싼 count). JPQL 로는 having 이 걸린 그룹 수를 셀 수 없어 네이티브로 쓴다.
     */
    @Query(value = """
            select r.target_type       as target_type,
                   r.target_id         as target_id,
                   count(*)            as report_count,
                   sum(case when r.status = 'PENDING' then 1 else 0 end)        as pending_count,
                   sum(case when r.status = 'RESOLVED_BLIND' then 1 else 0 end) as blind_count,
                   min(r.report_id)    as first_report_id,
                   max(r.created_at)   as last_reported_at
            from post_reports r
            group by r.target_type, r.target_id
            having :mode = 0
                or (:mode = 1 and sum(case when r.status = 'PENDING' then 1 else 0 end) > 0)
                or (:mode = 2 and sum(case when r.status = 'PENDING' then 1 else 0 end) = 0
                              and sum(case when r.status = 'RESOLVED_BLIND' then 1 else 0 end) > 0)
                or (:mode = 3 and sum(case when r.status = 'PENDING' then 1 else 0 end) = 0
                              and sum(case when r.status = 'RESOLVED_BLIND' then 1 else 0 end) = 0)
            order by max(r.created_at) desc
            """,
            countQuery = """
            select count(*) from (
                select 1
                from post_reports r
                group by r.target_type, r.target_id
                having :mode = 0
                    or (:mode = 1 and sum(case when r.status = 'PENDING' then 1 else 0 end) > 0)
                    or (:mode = 2 and sum(case when r.status = 'PENDING' then 1 else 0 end) = 0
                                  and sum(case when r.status = 'RESOLVED_BLIND' then 1 else 0 end) > 0)
                    or (:mode = 3 and sum(case when r.status = 'PENDING' then 1 else 0 end) = 0
                                  and sum(case when r.status = 'RESOLVED_BLIND' then 1 else 0 end) = 0)
            ) grouped
            """,
            nativeQuery = true)
    Page<ReportGroupRow> findTargetGroups(@Param("mode") int mode, Pageable pageable);
}
