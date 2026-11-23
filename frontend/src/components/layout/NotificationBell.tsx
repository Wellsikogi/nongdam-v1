import { useEffect, useRef, useState } from 'react';
import {
  ChatCircleDots,
  FilmSlate,
  Heart,
  Megaphone,
  TrendDown,
  TrendUp,
} from '@phosphor-icons/react';
import type { Icon } from '@phosphor-icons/react';
import { cn } from '../../lib/cn';
import {
  loadNotificationSettings,
  useNotificationSettings,
} from '../../lib/notificationSettings';
import {
  NOTIFICATION_LABEL,
  formatNotificationTime,
} from '../../lib/notification';
import {
  fetchNotifications,
  markAllNotificationsRead,
  markNotificationRead,
} from '../../api/notifications';
import type { AppNotification, NotificationKind } from '../../types';

/* ── 패널 기하 ──────────────────────────────────────────────
   커뮤니티 드롭다운과 같은 방식. height 를 트랜지션하려면 열린 높이가
   픽셀로 확정돼야 해서 각 영역 높이에서 역산한다. */
const HEAD_H = 36;
const LIST_H = 216; // 고정 — 알림이 많으면 이 안에서 스크롤된다
const FOOT_H = 38;
const DIVIDER_H = 1;
const PANEL_H = HEAD_H + DIVIDER_H + LIST_H + DIVIDER_H + FOOT_H;

/** 알림 종류별 아이콘 + 색 — 가격 신호색은 컬러시스템의 up/down 토큰을 그대로 쓴다 */
const KIND_STYLE: Record<
  NotificationKind,
  { icon: Icon; wrap: string }
> = {
  'price-up': { icon: TrendUp, wrap: 'bg-up-soft text-up-ink' },
  'price-down': { icon: TrendDown, wrap: 'bg-down-soft text-down-ink' },
  'board-like': { icon: Heart, wrap: 'bg-brand-soft text-stable-ink' },
  'board-comment': {
    icon: ChatCircleDots,
    wrap: 'bg-brand-soft text-stable-ink',
  },
  'suggestion-comment': {
    icon: Megaphone,
    wrap: 'bg-caution-soft text-accent-ink',
  },
  'suggestion-new': {
    icon: Megaphone,
    wrap: 'bg-caution-soft text-accent-ink',
  },
  'recipe-short': { icon: FilmSlate, wrap: 'bg-caution-soft text-accent-ink' },
};

/**
 * 헤더 알림 버튼 + 드롭다운.
 *
 * 버튼과 패널을 `display: contents` 컨테이너로 감싸 레이아웃에 영향 없이 바깥
 * 클릭 감지 기준으로 쓴다. 패널은 `absolute left-0 -right-px top-full` 이라
 * 부모(헤더 오른쪽 인증 컨트롤 묶음)의 좌우 폭을 그대로 쓴다.
 * 그 결과 "알림 아이콘 아래부터 Nav Bar 오른쪽 끝까지"가 자동으로 맞춰진다
 * — 닉네임 길이가 달라져도 계산 없이 따라간다.
 *
 * 열림 상태는 Header 가 들고 있다. 패널이 열린 동안 캡슐의 우하단 라운딩을
 * 직각으로 펴야 오른쪽 변이 꺾이지 않고 이어지기 때문이다.
 *
 * 닫히는 경로:
 *  - 종 아이콘 다시 클릭
 *  - 종 아이콘에 포커스한 상태에서 Escape (팝업 접근성 요구사항)
 *  - 목록의 알림 / '알림 설정' 클릭 (다른 화면으로 이동하므로)
 *  - 패널 바깥(문서의 다른 곳) 클릭
 */
export default function NotificationBell({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const [items, setItems] = useState<AppNotification[]>([]);
  const containerRef = useRef<HTMLDivElement>(null);

  /* 헤더가 뜰 때 알림과 수신 설정을 한 번 불러온다. 비로그인이면 두 요청 모두
     401 로 떨어지는데, 그때는 빈 목록으로 두면 된다 — 종 아이콘만 조용히 비어
     있고 헤더 자체는 정상 동작해야 한다. */
  useEffect(() => {
    let alive = true;
    void loadNotificationSettings();
    fetchNotifications()
      .then((page) => {
        if (alive) setItems(page.items);
      })
      .catch(() => {
        if (alive) setItems([]);
      });
    return () => {
      alive = false;
    };
  }, []);

  /* 패널을 열 때마다 다시 불러온다. 다른 탭에서 댓글이 달렸거나 가격 배치가
     돌았을 수 있어, 열어보는 순간이 가장 최신이어야 한다. */
  useEffect(() => {
    if (!open) return;
    let alive = true;
    fetchNotifications()
      .then((page) => {
        if (alive) setItems(page.items);
      })
      .catch(() => {
        /* 열어둔 목록을 그대로 유지한다 */
      });
    return () => {
      alive = false;
    };
  }, [open]);

  // 패널이 열려 있는 동안, 이 컨테이너(버튼 + 패널) 바깥을 클릭하면 닫는다.
  useEffect(() => {
    if (!open) return;
    const handlePointerDown = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        onOpenChange(false);
      }
    };
    document.addEventListener('mousedown', handlePointerDown);
    return () => document.removeEventListener('mousedown', handlePointerDown);
  }, [open, onOpenChange]);

  /* 마이페이지 '알림 설정'에서 끈 종류는 목록에서 아예 빼고, 읽지 않음 개수도
     남은 것만 센다. 원본(items)은 그대로 두므로 다시 켜면 도로 나타난다. */
  const settings = useNotificationSettings();
  const visibleItems = items.filter((n) => settings[n.kind]);

  const unread = visibleItems.filter((n) => !n.read).length;

  const markAllRead = () => {
    // 지금 보이는 알림만 읽음 처리한다 — 꺼둔 알림까지 읽음이 되면 곤란하다.
    // 서버도 같은 기준으로 처리하므로 화면을 먼저 바꾸고 요청을 뒤따르게 한다.
    setItems((prev) => prev.map((n) => (settings[n.kind] ? { ...n, read: true } : n)));
    void markAllNotificationsRead().catch(() => {
      // 실패하면 서버 상태가 맞으므로 다시 읽어와 화면을 되돌린다
      fetchNotifications()
        .then((page) => setItems(page.items))
        .catch(() => undefined);
    });
  };

  const openItem = (item: AppNotification) => {
    // 읽음 처리는 기다리지 않는다. 이동 후 돌아왔을 때 반영돼 있으면 충분하고,
    // 요청을 기다리다 이동이 늦어지면 클릭이 씹힌 것처럼 느껴진다.
    if (!item.read) void markNotificationRead(item.id).catch(() => undefined);
    // 알림에서 다른 화면으로 넘어갈 때는 SPA 전환이 아니라 실제 새로고침으로
    // 이동한다 — "눌렀더니 화면이 바뀌었다"는 걸 잠깐의 새로고침으로 체감시킨다.
    window.location.href = item.to;
  };

  return (
    <div ref={containerRef} style={{ display: 'contents' }}>
      <button
        type="button"
        aria-label={
          unread > 0 ? `알림 ${unread}개 읽지 않음` : '알림 열기'
        }
        aria-haspopup="true"
        aria-expanded={open}
        onClick={() => onOpenChange(!open)}
        onKeyDown={(e) => {
          if (e.key === 'Escape') onOpenChange(false);
        }}
        className={cn(
          'group relative grid size-9 shrink-0 place-items-center rounded-[10px]',
          'cursor-pointer transition-colors hover:bg-surface-2',
          open && 'bg-surface-2',
        )}
      >
        <img
          src="/system-icons/Notification_mark.png"
          alt=""
          className="size-[19px] object-contain group-hover:bell-swing"
        />
        {unread > 0 && (
          <span
            aria-hidden="true"
            className="tnum absolute right-0.5 top-0.5 grid h-[15px] min-w-[15px] place-items-center rounded-full bg-up px-1 text-[9.5px] font-bold leading-none text-white ring-2 ring-surface"
          >
            {unread}
          </span>
        )}
      </button>

      {/* Nav Bar 가 이 폭만큼 아래로 늘어난 것처럼 보이는 알림 패널. */}
      <div
        className={cn(
          // -right-px: 부모(인증 묶음)는 캡슐 테두리 안쪽에 있어 right-0 이면
          // 패널 테두리가 캡슐 테두리보다 1px 안쪽에 놓여 단이 생긴다. 1px 밖으로
          // 밀어 두 테두리를 정확히 겹친다.
          'absolute left-0 -right-px top-full overflow-hidden rounded-b-2xl',
          'border-x border-b border-line bg-surface shadow-card',
          'transition-[height,opacity] duration-[280ms] ease-out',
          open ? 'opacity-100' : 'pointer-events-none opacity-0',
        )}
        style={{ height: open ? PANEL_H : 0 }}
      >
        <div
          className="flex items-center justify-between px-3.5"
          style={{ height: HEAD_H }}
        >
          <b className="font-display text-[13.5px] font-bold">알림</b>
          <span className="text-[11.5px] text-ink-3">
            {unread > 0 ? `읽지 않음 ${unread}` : '모두 확인함'}
          </span>
        </div>

        {/* Lenis 스무스 스크롤이 휠을 가로채지 않도록 data-lenis-prevent 를 단다 */}
        <ul
          data-lenis-prevent
          className="overflow-y-auto border-t border-line"
          style={{ height: LIST_H }}
        >
          {visibleItems.length === 0 && (
            <li className="grid h-full place-items-center px-5 text-center text-[12.5px] text-ink-3">
              {items.length === 0 ? (
                '아직 받은 알림이 없습니다.'
              ) : (
                <>
                  받도록 켜둔 알림이 없습니다.
                  <br />
                  마이페이지 &gt; 알림 설정에서 켤 수 있어요.
                </>
              )}
            </li>
          )}
          {visibleItems.map((item, i) => {
            const { icon: KindIcon, wrap } = KIND_STYLE[item.kind];
            return (
              <li key={item.id}>
                <button
                  type="button"
                  onClick={() => openItem(item)}
                  style={{ transitionDelay: open ? `${60 + i * 55}ms` : '0ms' }}
                  className={cn(
                    'flex w-full cursor-pointer items-start gap-2.5 px-3.5 py-2.5 text-left',
                    'transition-[color,background-color,opacity,translate] duration-[260ms] ease-out',
                    'hover:bg-surface-2',
                    i > 0 && 'border-t border-line',
                    // 읽지 않은 알림은 왼쪽에 앰버 막대 (Placeholder 와 같은 어법)
                    !item.read && 'border-l-[3px] border-l-accent',
                    open
                      ? 'translate-y-0 opacity-100'
                      : '-translate-y-1.5 opacity-0',
                  )}
                >
                  <span
                    aria-hidden="true"
                    className={cn(
                      'mt-0.5 grid size-[26px] shrink-0 place-items-center rounded-lg',
                      wrap,
                    )}
                  >
                    <KindIcon size={15} weight="bold" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="flex items-center gap-1.5">
                      <span className="truncate text-[11px] font-bold text-ink-3">
                        {NOTIFICATION_LABEL[item.kind]}
                      </span>
                      <span className="shrink-0 text-[11px] text-ink-decor">
                        · {formatNotificationTime(item.createdAt)}
                      </span>
                    </span>
                    <span className="mt-0.5 block text-[12.5px] leading-snug text-ink">
                      <b className="font-bold text-brand">{item.target}</b>{' '}
                      {item.message}
                    </span>
                  </span>
                </button>
              </li>
            );
          })}
        </ul>

        <div
          className="flex items-center justify-between border-t border-line px-3.5"
          style={{ height: FOOT_H }}
        >
          <button
            type="button"
            onClick={markAllRead}
            disabled={unread === 0}
            className="cursor-pointer text-[12px] font-semibold text-ink-2 transition-colors hover:text-brand disabled:cursor-not-allowed disabled:opacity-45"
          >
            모두 읽음 표시
          </button>
          <button
            type="button"
            onClick={() => {
              window.location.href = '/mypage';
            }}
            className="cursor-pointer text-[12px] font-semibold text-brand transition-colors hover:text-brand-hover"
          >
            알림 설정 →
          </button>
        </div>
      </div>
    </div>
  );
}
