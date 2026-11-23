import { useSyncExternalStore } from 'react';
import type { NotificationKind, NotificationSettings } from '../types';
import {
  fetchNotificationSettings,
  patchNotificationSettings,
} from '../api/notifications';

/**
 * 알림 수신 설정 스토어.
 *
 * 마이페이지 '알림 설정' 탭에서 켜고 끄면 헤더의 알림 드롭다운(NotificationBell)이
 * 즉시 따라 바뀌어야 한다. 두 화면은 부모-자식 관계가 아니라 서로 다른 라우트에 있어
 * props 로는 못 넘기므로, 모듈 수준 스토어 + useSyncExternalStore 로 구독한다.
 *
 * 진짜 저장소는 서버(`/v1/me/notification-settings`)다. localStorage 는 첫 렌더가
 * 기본값으로 깜빡이지 않게 하는 캐시로만 남겨뒀다 — 로그인한 기기가 바뀌면
 * 서버 값이 캐시를 덮어쓴다.
 */

export interface NotificationSettingItem {
  kind: NotificationKind;
  label: string;
  /** 설정 행 아래에 붙는 한 줄 설명 */
  desc: string;
  /** 관리자에게만 노출되는 설정 */
  adminOnly?: boolean;
}

/** 설정 화면에 보여줄 순서대로 나열한 알림 종류 */
export const NOTIFICATION_SETTING_ITEMS: NotificationSettingItem[] = [
  {
    kind: 'price-up',
    label: '관심 농산물의 가격 상승',
    desc: '관심 품목으로 등록한 농산물의 가격이 오르면 알려드려요.',
  },
  {
    kind: 'price-down',
    label: '관심 농산물의 가격 하락',
    desc: '관심 품목의 가격이 내려 지금이 살 때일 때 알려드려요.',
  },
  {
    kind: 'recipe-short',
    label: '관심 태그와 관련된 레시피 숏폼 업로드',
    desc: '팔로우한 태그의 새 레시피 숏폼이 올라오면 알려드려요.',
  },
  {
    kind: 'board-comment',
    label: '자유게시판에 작성한 게시글에 누군가 댓글을 남김',
    desc: '내 자유게시판 글에 새 댓글이 달리면 알려드려요.',
  },
  {
    kind: 'board-like',
    label: '자유게시판에 작성한 게시글을 누군가 좋아함',
    desc: '내 자유게시판 글이 좋아요를 받으면 알려드려요.',
  },
  {
    kind: 'suggestion-comment',
    label: '건의게시판에 작성한 건의 게시글에 운영진의 답변이 달림',
    desc: '내 건의글에 운영진 답변이 달리면 알려드려요.',
  },
  {
    kind: 'suggestion-new',
    label: '새 건의사항 등록',
    desc: '새 건의사항이 등록되면 알려드려요.',
    adminOnly: true,
  },
];

const STORAGE_KEY = 'nongdam.notificationSettings';

/** 기본값은 전부 켜짐 — 사용자가 끄기 전까지는 모든 알림을 받는다 (서버 규칙과 동일) */
const DEFAULT_SETTINGS: NotificationSettings = {
  'price-up': true,
  'price-down': true,
  'board-like': true,
  'board-comment': true,
  'suggestion-comment': true,
  'suggestion-new': true,
  'recipe-short': true,
};

function readCache(): NotificationSettings {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_SETTINGS;
    // 저장된 뒤 알림 종류가 추가됐을 수 있으니 기본값 위에 덮어쓴다
    return { ...DEFAULT_SETTINGS, ...(JSON.parse(raw) as Partial<NotificationSettings>) };
  } catch {
    return DEFAULT_SETTINGS;
  }
}

function writeCache(next: NotificationSettings): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
  } catch {
    // 저장 실패(사생활 보호 모드 등)해도 이번 세션 동안은 동작해야 한다
  }
}

// useSyncExternalStore 는 스냅샷의 참조가 바뀌면 리렌더한다.
// 값이 실제로 바뀔 때만 새 객체를 만들어야 무한 렌더를 피할 수 있다.
let settings: NotificationSettings = readCache();
const listeners = new Set<() => void>();

function emit(next: NotificationSettings): void {
  settings = next;
  writeCache(next);
  listeners.forEach((listener) => listener());
}

function getSnapshot(): NotificationSettings {
  return settings;
}

function getServerSnapshot(): NotificationSettings {
  return DEFAULT_SETTINGS;
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function sameAsCurrent(next: NotificationSettings): boolean {
  return NOTIFICATION_SETTING_ITEMS.every((item) => settings[item.kind] === next[item.kind]);
}

/**
 * 서버 값을 불러와 스토어를 맞춘다. 헤더가 뜰 때 한 번 호출한다.
 * 비로그인이거나 서버가 죽어 있으면 캐시 값을 그대로 쓴다 — 설정 화면은
 * 읽기 전용처럼 보이더라도 동작해야 한다.
 */
export async function loadNotificationSettings(): Promise<void> {
  try {
    const server = await fetchNotificationSettings();
    const next = { ...DEFAULT_SETTINGS, ...server };
    if (!sameAsCurrent(next)) emit(next);
  } catch {
    // 조용히 캐시 유지 — 알림 설정 하나 때문에 헤더가 깨지면 안 된다
  }
}

/**
 * 한 종류를 켜거나 끈다. 화면은 즉시 바뀌고(낙관적 반영) 서버 저장은 뒤따른다.
 * 저장에 실패하면 이전 값으로 되돌려, 화면에 켜져 있는데 서버에는 꺼져 있는
 * 어긋난 상태를 남기지 않는다.
 */
export function setNotificationSetting(kind: NotificationKind, enabled: boolean): void {
  if (settings[kind] === enabled) return;

  const previous = settings;
  emit({ ...settings, [kind]: enabled });

  void patchNotificationSettings({ [kind]: enabled }).then(
    (server) => {
      const next = { ...DEFAULT_SETTINGS, ...server };
      if (!sameAsCurrent(next)) emit(next);
    },
    () => emit(previous),
  );
}

/** 현재 설정을 구독한다 — 설정이 바뀌면 쓰는 쪽이 자동으로 다시 그려진다 */
export function useNotificationSettings(): NotificationSettings {
  return useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);
}
