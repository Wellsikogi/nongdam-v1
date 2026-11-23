import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowClockwise, EyeSlash, Gavel, Trash } from '@phosphor-icons/react';
import type { AdminReport, AdminReportPage, ReportStatus, SanctionInput } from '../../types';
import {
  blindReport,
  deleteCommentAsAdmin,
  deletePostAsAdmin,
  fetchAdminReports,
  restoreReport,
  sanctionReportAuthor,
} from '../../api/reports';
import {
  REASON_LABELS,
  REPORTS_PER_PAGE,
  STATUS_FILTERS,
  STATUS_LABELS,
  STATUS_TONES,
  TARGET_TYPE_LABELS,
} from '../../lib/report';
import { formatBoardDateTime } from '../../lib/board';
import Card from '../../components/ui/Card';
import Button from '../../components/ui/Button';
import Pagination from '../../components/ui/Pagination';
import SanctionModal from '../../components/admin/SanctionModal';
import { Chip, FilterChip } from '../../components/ui/Chip';
import { PageHead, Placeholder } from '../../components/ui/Section';

/**
 * 관리자 신고 관리 대시보드.
 *
 * 대상 글·댓글의 제목·본문·작성자는 목록 응답에 함께 실려 온다. 예전에는 게시글만
 * 행마다 상세를 따로 불러 채우고 댓글은 표시할 수 없었는데, 댓글 단건 조회 API 가 없어
 * 화면에서 풀 수 없는 문제였다 — 서버가 채워주는 쪽으로 정리되면서 추가 호출이 사라졌다.
 */
export default function ReportAdminPage() {
  const [status, setStatus] = useState<ReportStatus | null>('PENDING');
  const [page, setPage] = useState(1);
  const [data, setData] = useState<AdminReportPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  /** 처리 중인 신고 id — 그 행의 버튼만 잠근다 */
  const [busyId, setBusyId] = useState<number | null>(null);
  const [sanctionFor, setSanctionFor] = useState<AdminReport | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      setData(await fetchAdminReports({ page, size: REPORTS_PER_PAGE, status }));
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : '신고 목록을 불러오지 못했습니다.');
      setData(null);
    } finally {
      setLoading(false);
    }
  }, [page, status]);

  useEffect(() => {
    void load();
  }, [load]);

  const runAction = async (report: AdminReport, action: () => Promise<string>) => {
    setBusyId(report.reportId);
    setError('');
    try {
      setNotice(await action());
      await load();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : '처리에 실패했습니다.');
    } finally {
      setBusyId(null);
    }
  };

  const handleBlind = (report: AdminReport) =>
    runAction(report, async () => {
      await blindReport(report.reportId);
      return `신고 #${report.reportId} 의 대상을 블라인드 처리했습니다.`;
    });

  const handleRestore = (report: AdminReport) =>
    runAction(report, async () => {
      await restoreReport(report.reportId);
      return `신고 #${report.reportId} 을 기각하고 대상을 복구했습니다.`;
    });

  /** 게시글·댓글 모두 hard delete 라 되돌릴 수 없다 — 확인을 한 번 받는다 */
  const handleDeleteTarget = (report: AdminReport) => {
    const isPost = report.targetType === 'POST';
    const message = isPost
      ? '이 게시글을 삭제할까요?\n첨부 이미지와 댓글까지 영구 삭제되며 복구할 수 없습니다.'
      : '이 댓글을 삭제할까요?\n영구 삭제되며 복구할 수 없습니다.';
    if (!window.confirm(message)) return;

    return runAction(report, async () => {
      const targetId = String(report.targetId);
      if (isPost) await deletePostAsAdmin(targetId);
      else await deleteCommentAsAdmin(targetId);
      return `${TARGET_TYPE_LABELS[report.targetType]} ${report.targetId} 을 삭제했습니다.`;
    });
  };

  const handleSanction = async (input: SanctionInput) => {
    if (!sanctionFor) return;
    const result = await sanctionReportAuthor(sanctionFor.reportId, input);
    setSanctionFor(null);
    setNotice(
      `작성자를 ${formatBoardDateTime(result.suspendedUntil)} 까지 정지했습니다.` +
        (result.deletedPostCount || result.deletedCommentCount
          ? ` (게시글 ${result.deletedPostCount}건 · 댓글 ${result.deletedCommentCount}건 삭제)`
          : ''),
    );
    await load();
  };

  const changeStatus = (next: ReportStatus | null) => {
    setStatus(next);
    setPage(1);
  };

  return (
    <>
      <PageHead
        title="신고 관리"
        desc="접수된 신고를 확인하고 블라인드 · 복구 · 제재를 처리합니다."
        aside={
          <Button variant="outline" className="shrink-0" onClick={() => void load()}>
            <ArrowClockwise size={16} weight="bold" />
            새로고침
          </Button>
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-2">
        {STATUS_FILTERS.map((filter) => (
          <FilterChip
            key={filter.label}
            active={status === filter.value}
            onClick={() => changeStatus(filter.value)}
          >
            {filter.label}
          </FilterChip>
        ))}
        {data && (
          <span className="ml-auto text-[13.5px] text-ink-3">총 {data.totalElements}건</span>
        )}
      </div>

      {notice && (
        <div className="mb-4 rounded-xl border border-green-200 bg-brand-soft px-4 py-3 text-[13.5px] font-semibold text-stable-ink">
          {notice}
        </div>
      )}
      {error && (
        <div className="mb-4 rounded-xl border border-up/30 bg-up-soft px-4 py-3 text-[13.5px] font-semibold text-up-ink">
          {error}
        </div>
      )}

      {loading && !data ? (
        <Placeholder title="불러오는 중입니다" />
      ) : !data || data.items.length === 0 ? (
        <Placeholder title="표시할 신고가 없습니다">
          {status ? '다른 상태로 필터를 바꿔보세요.' : '아직 접수된 신고가 없습니다.'}
        </Placeholder>
      ) : (
        <ul className="flex flex-col gap-3">
          {data.items.map((report) => {
            const busy = busyId === report.reportId;
            const isPost = report.targetType === 'POST';
            const deleted = report.targetDeleted;

            return (
              <li key={report.reportId}>
                <Card>
                  {/* 머리줄 — 대상 종류 / 사유 / 상태, 오른쪽 끝에 접수일 */}
                  <div className="mb-2.5 flex flex-wrap items-center gap-2">
                    <Chip tone={isPost ? 'brand' : 'accent'}>
                      {TARGET_TYPE_LABELS[report.targetType]} #{report.targetId}
                    </Chip>
                    {report.reasons.map((item) => (
                      <Chip key={item.reason} tone="muted">
                        {REASON_LABELS[item.reason]}
                        {item.count > 1 && <b className="tnum font-bold"> {item.count}</b>}
                      </Chip>
                    ))}
                    <Chip tone={STATUS_TONES[report.status]}>{STATUS_LABELS[report.status]}</Chip>
                    {report.targetBlinded && !deleted && (
                      <Chip tone="up">
                        <EyeSlash size={12} weight="bold" />
                        블라인드 중
                      </Chip>
                    )}
                    <span className="ml-auto shrink-0 text-[12px] text-ink-3">
                      {formatBoardDateTime(report.lastReportedAt)}
                    </span>
                  </div>

                  {/* 신고 대상 — 댓글이면 제목 자리에 소속 게시글 제목이 온다 */}
                  {deleted ? (
                    <p className="rounded-lg bg-surface-2 px-3.5 py-3 text-[13.5px] text-ink-3">
                      이미 삭제된 {TARGET_TYPE_LABELS[report.targetType]}입니다.
                    </p>
                  ) : (
                    <TargetBox report={report} isPost={isPost} />
                  )}

                  {/* 신고자들이 적은 상세 사유 — 여러 명이 남겼으면 그만큼 쌓인다 */}
                  {report.details.length > 0 && (
                    <ul className="mt-2.5 flex flex-col gap-1.5">
                      {report.details.map((detail, index) => (
                        <li
                          key={index}
                          className="border-l-2 border-line-strong pl-3 text-[13.5px] leading-relaxed text-ink-2"
                        >
                          {detail}
                        </li>
                      ))}
                    </ul>
                  )}

                  {/* 꼬리줄 — 신고자·횟수, 오른쪽 끝에 조치 버튼 */}
                  <div className="mt-3.5 flex flex-wrap items-center gap-3 border-t border-line pt-3">
                    <span className="text-[13px] text-ink-3">
                      신고자{' '}
                      <b className="font-semibold text-ink-2">
                        {report.reporterNicknames.join(', ')}
                      </b>
                      <span className="mx-1.5 text-line-strong">·</span>
                      누적 <b className="font-semibold text-ink-2">{report.reportCount}</b>건
                      {/* 처리된 건이 섞여 있을 때만 미처리 수를 따로 밝힌다 */}
                      {report.pendingCount !== report.reportCount && (
                        <>
                          <span className="mx-1.5 text-line-strong">·</span>
                          미처리{' '}
                          <b className="font-semibold text-up-ink">{report.pendingCount}</b>건
                        </>
                      )}
                    </span>

                    <div className="ml-auto flex shrink-0 flex-wrap items-center gap-1.5">
                      {report.targetBlinded ? (
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={busy || deleted}
                          onClick={() => void handleRestore(report)}
                        >
                          복구 / 기각
                        </Button>
                      ) : (
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={busy || deleted}
                          onClick={() => void handleBlind(report)}
                        >
                          <EyeSlash size={14} weight="bold" />
                          숨김
                        </Button>
                      )}

                      <Button
                        size="sm"
                        variant="outline"
                        disabled={busy || deleted}
                        onClick={() => void handleDeleteTarget(report)}
                        className="border-up/30 text-up-ink hover:border-up hover:bg-up-soft hover:text-up-ink"
                      >
                        <Trash size={14} weight="bold" />
                        삭제
                      </Button>

                      <Button
                        size="sm"
                        disabled={busy || deleted}
                        onClick={() => setSanctionFor(report)}
                        className="bg-up text-white hover:bg-up-ink"
                      >
                        <Gavel size={14} weight="bold" />
                        제재
                      </Button>
                    </div>
                  </div>
                </Card>
              </li>
            );
          })}
        </ul>
      )}

      {data && <Pagination page={data.page} totalPages={data.totalPages} onChange={setPage} />}

      {sanctionFor && (
        <SanctionModal
          report={sanctionFor}
          onClose={() => setSanctionFor(null)}
          onSubmit={handleSanction}
        />
      )}
    </>
  );
}

/**
 * 신고 대상 미리보기. 소속 게시글로 이동할 수 있으면 링크로, 아니면 그냥 박스로 둔다.
 * 댓글 신고는 제목 줄이 "소속 게시글"이라는 걸 밝혀야 관리자가 헷갈리지 않는다.
 */
function TargetBox({ report, isPost }: { report: AdminReport; isPost: boolean }) {
  const body = (
    <>
      {report.targetTitle && (
        <span className="block">
          {!isPost && (
            <span className="mr-1.5 text-[12px] font-semibold text-ink-3">소속 글</span>
          )}
          <b className="font-display text-[15px] font-bold text-ink">{report.targetTitle}</b>
        </span>
      )}
      {report.targetAuthorNickname && (
        <span className="mt-0.5 block text-[13px] text-ink-3">
          {isPost ? '작성자' : '댓글 작성자'} {report.targetAuthorNickname}
        </span>
      )}
      {report.targetContentPreview && (
        <p className="mt-1.5 whitespace-pre-wrap text-[13.5px] leading-relaxed text-ink-2">
          {report.targetContentPreview}
        </p>
      )}
    </>
  );

  const className = 'block rounded-lg bg-surface-2 px-3.5 py-3';
  return report.targetPostId ? (
    <Link
      to={`/community/free/${report.targetPostId}`}
      className={`${className} transition-colors hover:bg-surface-3`}
    >
      {body}
    </Link>
  ) : (
    <div className={className}>{body}</div>
  );
}
