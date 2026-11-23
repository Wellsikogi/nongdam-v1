/**
 * 신고 기능의 표시 규칙 — 서버 enum 값을 화면 문구로 옮기고,
 * 제재 입력의 허용 범위를 한곳에 모아둔다.
 *
 * 사유 4종은 기능명세서 5.5.1 의 문구를 그대로 쓴다.
 */
import type { ChipTone } from '../components/ui/Chip';
import type { ReportReason, ReportStatus, ReportTargetType } from '../types';

/** 신고 모달의 사유 선택지 — 배열 순서가 화면 순서다 */
export const REPORT_REASONS: { value: ReportReason; label: string; hint: string }[] = [
  { value: 'SPAM', label: '스팸 / 광고', hint: '같은 내용 반복 게시, 홍보성 글' },
  { value: 'ABUSE', label: '욕설 / 비방', hint: '모욕적인 표현, 특정인 비방' },
  { value: 'FALSE_PRICE', label: '허위 가격 정보', hint: '사실과 다른 시세를 퍼뜨림' },
  { value: 'ETC', label: '기타', hint: '위에 해당하지 않는 사유' },
];

export const REASON_LABELS: Record<ReportReason, string> = {
  SPAM: '스팸 / 광고',
  ABUSE: '욕설 / 비방',
  FALSE_PRICE: '허위 가격 정보',
  ETC: '기타',
};

export const TARGET_TYPE_LABELS: Record<ReportTargetType, string> = {
  POST: '게시글',
  COMMENT: '댓글',
};

export const STATUS_LABELS: Record<ReportStatus, string> = {
  PENDING: '처리 전',
  RESOLVED_BLIND: '블라인드 처리',
  DISMISSED: '복구 / 기각',
};

/** 상태 칩 색 — 처리 전은 중립, 블라인드는 상승(경고)색, 복구는 브랜드색 */
export const STATUS_TONES: Record<ReportStatus, ChipTone> = {
  PENDING: 'muted',
  RESOLVED_BLIND: 'up',
  DISMISSED: 'brand',
};

/** 관리자 목록 상태 필터 — `null` 은 전체 */
export const STATUS_FILTERS: { value: ReportStatus | null; label: string }[] = [
  { value: null, label: '전체' },
  { value: 'PENDING', label: '처리 전' },
  { value: 'RESOLVED_BLIND', label: '블라인드 처리' },
  { value: 'DISMISSED', label: '복구 / 기각' },
];

/** 신고 상세 입력 최대 길이 — 서버 `@Size(max = 500)` 과 맞춘다 */
export const REPORT_DETAIL_MAX_LENGTH = 500;

/**
 * 블라인드 안내 문구.
 *
 * 글이 목록에서 사라진 이유를 **작성자 본인에게** 알려주는 게 목적이다.
 * 자유게시판 목록에서는 블라인드 글이 빠지는데 마이페이지에는 그대로 남아,
 * 안내가 없으면 "내 글이 왜 안 보이지?" 를 알 방법이 없다.
 */
export const BLINDED_POST_NOTICE = '신고 받아 숨김 처리된 게시글입니다. 관리자가 확인 중입니다.';
export const BLINDED_COMMENT_NOTICE = '신고로 인해 숨김 처리된 댓글입니다. 관리자가 확인 중입니다.';

/**
 * 제재 입력 범위 — 서버 검증(`SanctionRequest`)과 같은 값이다.
 * 정지는 1일부터, 콘텐츠 삭제 기간은 0일(삭제 안 함)부터 허용된다.
 */
export const SANCTION_LIMITS = {
  suspensionMin: 1,
  suspensionMax: 365,
  contentDeletionMin: 0,
  contentDeletionMax: 365,
  reasonMaxLength: 500,
} as const;

/** 관리자 목록 한 페이지 크기 */
export const REPORTS_PER_PAGE = 20;

/** 목록 카드에 접어 보여줄 본문 길이 */
const PREVIEW_LENGTH = 160;

export function previewText(content: string): string {
  const normalized = content.replace(/\s+/g, ' ').trim();
  return normalized.length > PREVIEW_LENGTH
    ? `${normalized.slice(0, PREVIEW_LENGTH)}…`
    : normalized;
}
