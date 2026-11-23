import type {
  AdminReport,
  AdminReportPage,
  ReportCreateResult,
  ReportReason,
  ReportStatus,
  ReportTargetType,
  SanctionInput,
  SanctionResult,
} from '../types';
import { REPORTS_PER_PAGE } from '../lib/report';
import { request } from './client';

/* ── 사용자: 신고 접수 ──────────────────────────────────────── */

export interface CreateReportInput {
  targetType: ReportTargetType;
  targetId: string;
  reason: ReportReason;
  /** 상세 사유 — 비우면 보내지 않는다 */
  detail?: string;
}

/**
 * 신고 접수.
 *
 * 실패 중 409 두 가지는 화면에서 갈라 써야 한다 —
 * "이미 신고한 대상"(중복)과 "이미 블라인드 처리된 대상"(접수 불가)이다.
 * 서버 메시지를 그대로 보여주면 두 경우 모두 자연스럽게 읽힌다.
 */
export async function createReport(input: CreateReportInput): Promise<ReportCreateResult> {
  const detail = input.detail?.trim();
  return request<ReportCreateResult>('/v1/reports', {
    method: 'POST',
    body: JSON.stringify({
      targetType: input.targetType,
      targetId: Number(input.targetId),
      reason: input.reason,
      ...(detail ? { detail } : {}),
    }),
  });
}

/* ── 관리자 ────────────────────────────────────────────────── */

export interface AdminReportListParams {
  /** 1부터 시작 */
  page: number;
  size?: number;
  /** 비우면 전체 상태 */
  status?: ReportStatus | null;
}

export async function fetchAdminReports({
  page,
  size = REPORTS_PER_PAGE,
  status = null,
}: AdminReportListParams): Promise<AdminReportPage> {
  const params = new URLSearchParams({ page: String(page), size: String(size) });
  if (status) params.set('status', status);
  return request<AdminReportPage>(`/v1/admin/reports?${params}`);
}

/** 숨김 처리 — 응답 본문 없음(204) */
export async function blindReport(reportId: AdminReport['reportId']): Promise<void> {
  await request<void>(`/v1/admin/reports/${reportId}/blind`, { method: 'POST' });
}

/** 블라인드 해제 = 신고 기각. 처리 후 상태는 DISMISSED 가 된다. */
export async function restoreReport(reportId: AdminReport['reportId']): Promise<void> {
  await request<void>(`/v1/admin/reports/${reportId}/restore`, { method: 'POST' });
}

/** 신고 대상 작성자 제재 — 정지 + (선택) 최근 콘텐츠 일괄 삭제 */
export async function sanctionReportAuthor(
  reportId: AdminReport['reportId'],
  input: SanctionInput,
): Promise<SanctionResult> {
  return request<SanctionResult>(`/v1/admin/reports/${reportId}/sanction`, {
    method: 'POST',
    body: JSON.stringify(input),
  });
}

/**
 * 관리자 게시글 삭제.
 *
 * hard delete 라 되돌릴 수 없고, 첨부 이미지도 함께 지워진다.
 * 삭제해도 그 글을 가리키던 신고 행은 남는다(FK 가 없다) — 목록에서는
 * 대상 조회가 404 로 떨어져 '삭제된 게시글'로 표시된다.
 */
export async function deletePostAsAdmin(postId: string): Promise<void> {
  await request<void>(`/v1/admin/posts/${postId}`, { method: 'DELETE' });
}

/**
 * 관리자 댓글 삭제.
 *
 * 관리자 전용 경로가 따로 있지는 않고, 일반 댓글 삭제 API 가 관리자를 통과시킨다
 * (`FreeBoardService.checkOwner` 가 ADMIN 을 허용). 제재 API 로도 댓글을 지울 수 있지만
 * 그쪽은 계정 정지가 필수라, 댓글 하나만 내릴 때는 이 API 가 맞다.
 */
export async function deleteCommentAsAdmin(commentId: string): Promise<void> {
  await request<void>(`/v1/free-comments/${commentId}`, { method: 'DELETE' });
}
