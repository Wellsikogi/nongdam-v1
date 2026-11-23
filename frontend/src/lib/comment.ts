/**
 * 자유게시판 · 건의게시판 댓글이 공유하는 규칙.
 * 두 게시판의 댓글 동작이 갈라지지 않도록 길이 제한과 정렬/페이지 계산을 여기에 모은다.
 */

/** 댓글 목록은 오래된 순으로 한 페이지에 이만큼씩 끊어 보여준다 */
export const COMMENTS_PER_PAGE = 10;

/* 길이 제한 — 최대치는 textarea 의 maxLength 로 입력 자체를 막고(붙여넣기 포함),
   최소치는 등록/저장 시점에 trim 기준으로 검사한다(공백만 입력하는 걸 막기 위해). */
export const COMMENT_MIN_LENGTH = 5;
export const COMMENT_MAX_LENGTH = 300;

export const COMMENT_LENGTH_MESSAGE = `댓글은 ${COMMENT_MIN_LENGTH}자 이상 ${COMMENT_MAX_LENGTH}자 이하로 입력해주세요.`;
export const COMMENT_LENGTH_HINT = `(${COMMENT_MIN_LENGTH}자 이상 ${COMMENT_MAX_LENGTH}자 이하)`;

/** 등록/저장 가능한 길이인지 — 앞뒤 공백은 빼고 센다 */
export function isCommentLengthValid(value: string): boolean {
  const length = value.trim().length;
  return length >= COMMENT_MIN_LENGTH && length <= COMMENT_MAX_LENGTH;
}

/**
 * 오래된 순 정렬.
 * createdAt 은 목업('+09:00')과 새로 쓴 댓글(ISO 'Z')의 표기가 달라
 * 문자열이 아니라 시각으로 비교해야 한다.
 */
export function sortCommentsByOldest<T extends { createdAt: string }>(comments: T[]): T[] {
  return [...comments].sort(
    (a, b) => new Date(a.createdAt).getTime() - new Date(b.createdAt).getTime(),
  );
}

/** 댓글 수로 전체 페이지 수를 구한다 — 10개까지는 1페이지, 11개부터 2페이지 */
export function totalCommentPages(count: number): number {
  return Math.max(1, Math.ceil(count / COMMENTS_PER_PAGE));
}

/** 해당 페이지에 보여줄 댓글만 잘라낸다 (page 는 1부터) */
export function sliceCommentPage<T>(comments: T[], page: number): T[] {
  return comments.slice((page - 1) * COMMENTS_PER_PAGE, page * COMMENTS_PER_PAGE);
}
