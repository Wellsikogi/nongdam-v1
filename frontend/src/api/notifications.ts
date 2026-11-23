import type { AppNotification, NotificationKind, NotificationSettings } from '../types';
import { request } from './client';

/**
 * 알림 센터 API. 전부 로그인 사용자 전용이라 비로그인 호출은 401 이 난다.
 *
 * 수신을 꺼둔 종류는 <b>서버가 이미 걸러서</b> 내려준다(조회 시점 필터).
 * 화면에서 한 번 더 거르는 것은 설정을 토글한 순간 재조회 없이 즉시 반영하기
 * 위해서다 — 두 필터의 기준은 같으므로 결과가 어긋나지 않는다.
 */

interface NotificationApiResponse {
  id: string;
  kind: NotificationKind;
  target: string;
  message: string;
  createdAt: string;
  read: boolean;
  to: string;
}

interface NotificationPageApiResponse {
  items: NotificationApiResponse[];
  page: number;
  size: number;
  totalElements: number;
  totalPages: number;
  unreadCount: number;
}

export interface NotificationPage {
  items: AppNotification[];
  page: number;
  size: number;
  totalElements: number;
  totalPages: number;
  /** 수신을 켜둔 종류 중 안 읽은 전체 개수 — 현재 페이지와 무관하다 */
  unreadCount: number;
}

export async function fetchNotifications(page = 1, size = 20): Promise<NotificationPage> {
  const params = new URLSearchParams({ page: String(page), size: String(size) });
  const result = await request<NotificationPageApiResponse>(`/v1/notifications?${params}`);
  return { ...result, items: result.items };
}

/** 단건 읽음 처리 */
export async function markNotificationRead(id: string): Promise<void> {
  await request<AppNotification>(`/v1/notifications/${id}/read`, { method: 'PATCH' });
}

/** 모두 읽음 — 수신을 꺼둔 종류는 서버가 건드리지 않는다 */
export async function markAllNotificationsRead(): Promise<void> {
  await request<void>('/v1/notifications/read-all', { method: 'POST' });
}

export async function deleteNotification(id: string): Promise<void> {
  await request<void>(`/v1/notifications/${id}`, { method: 'DELETE' });
}

/** 전체 삭제 — 읽음 처리와 같은 기준으로 '보이는 알림'만 지운다 */
export async function deleteAllNotifications(): Promise<void> {
  await request<void>('/v1/notifications', { method: 'DELETE' });
}

/* ── 수신 설정 ─────────────────────────────────────────────── */

/** 6종을 모두 담아 돌려준다 — 서버가 저장된 값이 없는 종류를 기본값(켜짐)으로 채운다 */
export async function fetchNotificationSettings(): Promise<NotificationSettings> {
  return request<NotificationSettings>('/v1/me/notification-settings');
}

/** 부분 변경 — 보낸 종류만 바뀌고 나머지는 그대로다 */
export async function patchNotificationSettings(
  patch: Partial<NotificationSettings>,
): Promise<NotificationSettings> {
  return request<NotificationSettings>('/v1/me/notification-settings', {
    method: 'PATCH',
    body: JSON.stringify(patch),
  });
}
