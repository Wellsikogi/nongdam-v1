/**
 * 자유게시판 · 건의게시판이 함께 쓰는 표기 규칙.
 * 게시판별 규칙은 lib/freeBoard.ts, lib/suggestion.ts 에 둔다.
 */
import type { User } from '../types';

/** 자유게시판·건의게시판 게시글에 공통으로 적용하는 길이 제한 */
export const POST_TITLE_MIN_LENGTH = 10;
export const POST_TITLE_MAX_LENGTH = 200;
export const POST_CONTENT_MIN_LENGTH = 10;
export const POST_CONTENT_MAX_LENGTH = 2000;

/**
 * 이 글·댓글을 쓴 사람이 나인지 — 수정·삭제 노출과 신고 차단(내 글은 신고 불가)의 기준.
 *
 * `User.memberId` 와 콘텐츠의 `authorId` 를 맞댄다. 둘 다 `members.id` 라서 닉네임을
 * 바꿔도 판정이 흔들리지 않는다. (`User.id` 는 이메일이라 `authorId` 와 맞댈 수 없다 —
 * 예전에 그렇게 비교하다가 내 글이 항상 남의 글로 판정되던 버그가 있었다.)
 *
 * `memberId` 가 없으면 — 이 필드가 생기기 전에 로그인해 localStorage 에 남은 사용자다 —
 * 닉네임으로 떨어진다. 닉네임에는 UNIQUE 제약(`uk_members_nickname`)이 있어 사람을
 * 특정할 수는 있지만, 바뀔 수 있는 값이라 어디까지나 폴백이다.
 */
export function isMyContent(
  user: User | null,
  authorNickname: string,
  authorId?: string,
): boolean {
  if (user === null) return false;
  if (user.memberId != null && authorId) {
    return String(user.memberId) === authorId;
  }
  return user.nickname === authorNickname;
}

/** 목록·상세·댓글에서 공통으로 쓰는 작성일 표기 — "2000-01-01 15:00" 형식 */
export function formatBoardDateTime(iso: string): string {
  const date = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}
