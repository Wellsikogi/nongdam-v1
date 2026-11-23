import type { NotificationKind } from '../types';

/**
 * 알림 표시 규칙. 수신 on/off 는 lib/notificationSettings.ts 가 맡는다.
 */

/** 알림 종류별 분류 라벨 — 목록에서 어느 갈래의 알림인지 알려준다 */
export const NOTIFICATION_LABEL: Record<NotificationKind, string> = {
  'price-up': '가격 상승',
  'price-down': '가격 하락',
  'board-like': '자유게시판',
  'board-comment': '자유게시판',
  'suggestion-comment': '건의게시판',
  'suggestion-new': '건의게시판',
  'recipe-short': '레시피 숏폼',
};

/**
 * 서버가 준 ISO 시각을 '10분 전' 같은 상대 표기로 바꾼다.
 *
 * 서버가 이 문자열을 만들어 내려주지 않는 이유는, 알림함을 열어둔 채로 시간이
 * 흐르면 '10분 전'이 그대로 굳어 틀린 값이 되기 때문이다. 그리는 시점에 계산한다.
 *
 * 일주일이 넘어가면 'MM.DD' 로 바꾼다 — '23일 전'은 언제인지 감이 오지 않는다.
 */
export function formatNotificationTime(iso: string): string {
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return '';

  // 서버·클라이언트 시계가 조금 어긋나 미래로 계산되는 경우를 0으로 눌러둔다
  const seconds = Math.max(0, Math.floor((Date.now() - then) / 1000));
  if (seconds < 60) return '방금 전';

  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}분 전`;

  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}시간 전`;

  const days = Math.floor(hours / 24);
  if (days === 1) return '어제';
  if (days < 7) return `${days}일 전`;

  const date = new Date(then);
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${pad(date.getMonth() + 1)}.${pad(date.getDate())}`;
}
