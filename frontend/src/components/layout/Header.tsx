import { useCallback, useEffect, useRef, useState } from 'react';
import type { FocusEvent } from 'react';
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom';
import { CaretDown, List, X } from '@phosphor-icons/react';
import Logo from '../Logo';
import NotificationBell from './NotificationBell';
import Button from '../ui/Button';
import { useAuth } from '../../context/AuthContext';
import { cn } from '../../lib/cn';
import { scrollToTop } from '../../lib/lenisInstance';
import ProfileAvatar from '../common/ProfileAvatar';
import type { User } from '../../types';

const NAV_ITEMS = [
  { to: '/about', label: '서비스 소개' },
  { to: '/prices', label: '가격 정보' },
] as const;

/**
 * 관리자에게만 보이는 메뉴. 서버가 `/api/v1/admin/**` 을 ROLE_ADMIN 으로 막고 있고
 * 라우트에도 가드(AdminRoute)가 있어, 여기서 감추는 것은 표시 목적이다.
 * 도구가 셋(신고 관리 · 레시피 검수 · 단가표)이라 헤더에는 허브(/admin) 하나만 걸고
 * 허브에서 고르게 한다 — 캡슐 폭에 링크 셋을 더 넣을 자리가 없다.
 */
const ADMIN_NAV = { to: '/admin', label: '관리자' } as const;

/** '커뮤니티' 아래로 펼쳐지는 하위 탭 */
const COMMUNITY_TABS = [
  { to: '/recipes', label: '레시피 마당' },
  { to: '/community/free', label: '자유게시판' },
  { to: '/community/suggestions', label: '건의게시판' },
] as const;

/* ── 드롭다운 기하 ──────────────────────────────────────────
   height 를 트랜지션하려면 열린 높이가 픽셀로 확정돼야 해서
   탭 높이·간격·패딩에서 역산한다. 탭을 추가하면 자동으로 늘어난다. */
const TAB_H = 38;
const TAB_GAP = 2;
const MENU_PAD = 8;
const MENU_W = 136;
const MENU_H =
  MENU_PAD * 2 +
  TAB_H * COMMUNITY_TABS.length +
  TAB_GAP * (COMMUNITY_TABS.length - 1);

/** 커서가 트리거 ↔ 드롭다운 사이 빈틈을 지날 때 메뉴가 깜빡이지 않게 두는 여유 */
const CLOSE_DELAY = 120;

const NAV_BASE = 'rounded-lg px-3.5 py-2 text-[15px] transition-colors';
const NAV_ACTIVE = 'bg-brand-soft font-bold text-brand';
const NAV_IDLE = 'font-medium text-ink-2 hover:bg-surface-2 hover:text-brand';
/** 라우트는 활성이 아니지만 드롭다운이 열려 있는 상태 — hover 와 같은 모습 */
const NAV_OPEN = 'bg-surface-2 font-medium text-brand';

const linkClass = ({ isActive }: { isActive: boolean }) =>
  cn(NAV_BASE, isActive ? NAV_ACTIVE : NAV_IDLE);

/**
 * 헤더 오른쪽 인증 컨트롤(프로필 버튼 · 로그아웃 버튼)의 공통 높이.
 * Button size="sm" 의 자연 높이는 35.28px 라 36px 로 함께 못 박아
 * 두 박스의 위아래 높이를 정확히 맞춘다.
 */
const AUTH_CTRL_H = 'h-9';

/**
 * (사용자명)님 — 마이페이지로 가는 버튼.
 * 로그아웃 버튼과 같은 라운딩·높이를 쓰되, 면은 연한 브랜드 그린(brand-soft)으로
 * 채워 클릭 가능한 영역임을 드러낸다. 프로필 이미지는 원형 프레임이고,
 * 등록한 사진이 없으면 사람 아이콘으로 대체한다(ProfileAvatar).
 */
function ProfileButton({
  user,
  onNavigate,
  className,
}: {
  user: User;
  onNavigate?: () => void;
  className?: string;
}) {
  return (
    <Link
      to="/mypage"
      aria-label={`${user.nickname}님 마이페이지로 이동`}
      onClick={() => {
        scrollToTop();
        onNavigate?.();
      }}
      className={cn(
        AUTH_CTRL_H,
        // 테두리는 green-200 같은 고정 팔레트 대신 브랜드색 투명도로 둔다.
        // 고정 팔레트를 쓰면 다크 테마에서 밝은 초록 테두리만 남아 튄다.
        'flex items-center rounded-[10px] border border-brand/25 bg-brand-soft',
        // 아바타는 왼쪽 4px 로 붙이고, 남는 영역의 좌우 여백(gap 10 / pr 10)을
        // 같게 줘서 닉네임이 그 안에서 정확히 가운데 오도록 한다.
        'gap-2.5 pl-1 pr-2.5',
        'transition-colors hover:border-brand hover:shadow-card',
        className,
      )}
    >
      {/* 원형 프로필 프레임 — 링크가 이미 이름을 읽어주므로 alt 는 비워둔다 */}
      <ProfileAvatar user={user} size={28} />

      <b className="flex-1 text-center text-[13.5px] font-bold leading-none text-brand">
        {user.nickname}님
      </b>
    </Link>
  );
}

/**
 * 화면 가장자리에서 살짝 띄운 캡슐형 상단 네비게이션.
 * 로고 + 메뉴 + 단일 인증 액션이 데스크톱에서 한 줄에 들어간다(높이 68px, 80px 캡 이내).
 * 모바일은 로고 + 메뉴 버튼만 남기고 나머지는 아래로 펼쳐지는 패널에 담는다.
 *
 * 데스크톱 nav 는 캡슐 '위에 겹쳐' 둔다. 캡슐은 브랜드 리본을 라운드에 맞춰
 * 자르려고 overflow-hidden 을 쓰는데, 그 안에 두면 커뮤니티 드롭다운이 잘린다.
 */
export default function Header() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  /**
   * 알림 패널 열림 상태 — 캡슐 우하단 라운딩을 함께 제어해야 해서 여기서 들고 있다.
   * 커뮤니티 드롭다운과는 의도적으로 완전히 분리되어 있다(다른 메뉴 hover 로는
   * 닫히지 않는다). 닫히는 조건은 NotificationBell 내부에 정리되어 있다
   * (종 아이콘 재클릭 / Escape / 항목 클릭 / 패널 바깥 클릭).
   */
  const [notiOpen, setNotiOpen] = useState(false);
  const closeTimer = useRef<number | null>(null);

  // 커뮤니티는 링크가 아닌 드롭다운이라, 하위 탭 중 하나에 있으면 활성으로 본다.
  const communityActive = COMMUNITY_TABS.some(
    (tab) => pathname === tab.to || pathname.startsWith(`${tab.to}/`),
  );

  const isAdmin = user?.role === 'ADMIN';

  const clearTimer = () => {
    if (closeTimer.current !== null) {
      window.clearTimeout(closeTimer.current);
      closeTimer.current = null;
    }
  };

  const openMenu = useCallback(() => {
    clearTimer();
    setMenuOpen(true);
  }, []);

  const closeMenu = useCallback((delay = 0) => {
    clearTimer();
    closeTimer.current = window.setTimeout(() => setMenuOpen(false), delay);
  }, []);

  useEffect(() => clearTimer, []);

  // 라우트가 바뀌면(탭 클릭 등) 열려 있던 커뮤니티 메뉴를 닫는다.
  // 알림 패널은 여기서 건드리지 않는다 — 아이콘을 다시 누를 때까지 열려 있어야 한다.
  useEffect(() => {
    clearTimer();
    setMenuOpen(false);
  }, [pathname]);

  /** 포커스가 커뮤니티 그룹 밖으로 나가면 닫는다 (키보드 탐색) */
  const handleGroupBlur = (event: FocusEvent<HTMLDivElement>) => {
    if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
      closeMenu();
    }
  };

  return (
    <header className="fixed inset-x-0 top-4 z-40 px-4">
      <div className="relative mx-auto max-w-[1120px]">
        {/* 캡슐 본체.
            알림 패널은 캡슐의 오른쪽 끝에 맞붙는데, 우하단 16px 라운딩이 남아 있으면
            패널 상단(캡슐 바닥 3px 위)에서 캡슐 변이 6.67px 안쪽으로 휘어 있어
            패널의 직선 변과 만나며 꺾여 보인다. 패널이 열려 있는 동안만 그 모서리를
            직각으로 펴서 캡슐 → 패널 오른쪽 변을 하나의 직선으로 잇는다.
            (라운딩은 사라지는 게 아니라 패널 맨 아래로 넘어간다.)
            닫힐 때는 패널이 접힌 뒤에 라운딩이 돌아오도록 딜레이를 준다. */}
        <div
          className={cn(
            'overflow-hidden rounded-2xl border border-line bg-surface shadow-card',
            'transition-[border-radius] duration-200 ease-out',
            notiOpen ? 'rounded-br-none' : 'delay-[240ms]',
          )}
        >
          <div className="flex h-[64px] items-center gap-4 px-5 lg:gap-8 lg:px-6">
            <Logo height={42} />

            {/* 모바일 메뉴 토글 */}
            <button
              type="button"
              className="ml-auto flex items-center justify-center rounded-lg p-2 text-ink-2 hover:bg-surface-2 lg:hidden"
              aria-label={open ? '메뉴 닫기' : '메뉴 열기'}
              aria-expanded={open}
              onClick={() => setOpen((v) => !v)}
            >
              {open ? <X size={22} /> : <List size={22} />}
            </button>
          </div>

          {/* 브랜드 리본 — 딥그린 → 수확 앰버 */}
          <div aria-hidden="true" className="ribbon h-[2px]" />

          {/* 모바일 펼침 패널 */}
          {open && (
            <div className="flex flex-col gap-1 border-t border-line px-5 py-3 lg:hidden">
              {NAV_ITEMS.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  className={linkClass}
                  onClick={() => {
                    scrollToTop();
                    setOpen(false);
                  }}
                >
                  {item.label}
                </NavLink>
              ))}

              {/* 모바일에서는 아코디언 대신 그룹 제목 + 하위 탭을 바로 펼친다 */}
              <p className="mt-1.5 px-3.5 text-[13px] font-bold text-ink-3">
                커뮤니티
              </p>
              {COMMUNITY_TABS.map((tab) => (
                <NavLink
                  key={tab.to}
                  to={tab.to}
                  className={({ isActive }) =>
                    cn(
                      'rounded-lg py-2 pl-6 pr-3.5 text-[14.5px] transition-colors',
                      isActive ? NAV_ACTIVE : NAV_IDLE,
                    )
                  }
                  onClick={() => {
                    scrollToTop();
                    setOpen(false);
                  }}
                >
                  {tab.label}
                </NavLink>
              ))}

              {isAdmin && (
                <NavLink
                  to={ADMIN_NAV.to}
                  className={linkClass}
                  onClick={() => {
                    scrollToTop();
                    setOpen(false);
                  }}
                >
                  {ADMIN_NAV.label}
                </NavLink>
              )}

              <div className="mt-2 border-t border-line pt-3">
                {user ? (
                  <div className="flex items-center justify-between gap-2.5">
                    <ProfileButton
                      user={user}
                      onNavigate={() => setOpen(false)}
                    />
                    <Button
                      variant="outline"
                      size="sm"
                      className={AUTH_CTRL_H}
                      onClick={() => {
                        logout();
                        setOpen(false);
                      }}
                    >
                      로그아웃
                    </Button>
                  </div>
                ) : (
                  <Button
                    size="sm"
                    block
                    onClick={() => {
                      navigate('/login');
                      setOpen(false);
                    }}
                  >
                    로그인
                  </Button>
                )}
              </div>
            </div>
          )}
        </div>

        {/* 데스크톱 네비게이션 — 캡슐 위에 겹쳐 얹는다.
            top-px 는 캡슐 테두리 1px 만큼 내려 원래 줄 위치를 그대로 맞춘 값. */}
        <nav className="absolute left-1/2 top-px hidden h-[64px] -translate-x-1/2 items-center gap-1 lg:flex">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              className={linkClass}
              onClick={scrollToTop}
            >
              {item.label}
            </NavLink>
          ))}

          {/* 커뮤니티 — 링크가 아니라 드롭다운 트리거 */}
          <div
            className="relative flex h-full items-center"
            onMouseEnter={openMenu}
            onMouseLeave={() => closeMenu(CLOSE_DELAY)}
            // 트리거든 하위 탭이든 포커스가 들어오면 열고, 그룹을 벗어나면 닫는다
            onFocusCapture={openMenu}
            onBlur={handleGroupBlur}
            onKeyDown={(e) => {
              if (e.key === 'Escape') closeMenu();
            }}
          >
            <button
              type="button"
              className={cn(
                NAV_BASE,
                'flex items-center gap-1',
                communityActive ? NAV_ACTIVE : menuOpen ? NAV_OPEN : NAV_IDLE,
              )}
              aria-haspopup="true"
              aria-expanded={menuOpen}
              onClick={() => (menuOpen ? closeMenu() : openMenu())}
            >
              커뮤니티
              <CaretDown
                size={13}
                weight="bold"
                aria-hidden="true"
                className={cn(
                  'transition-transform duration-200',
                  menuOpen && 'rotate-180',
                )}
              />
            </button>

            {/* 캡슐이 이 폭만큼만 아래로 늘어난 것처럼 보이는 '혀'.
                top-full(=캡슐 리본 시작점)에서 시작해 리본을 덮고,
                리본은 이 박스의 맨 아래로 옮겨 붙어 함께 내려온다. */}
            <div
              className={cn(
                'absolute top-full left-1/2 -translate-x-1/2 overflow-hidden',
                'rounded-b-2xl border-x border-b border-line bg-surface shadow-card',
                'transition-[height,opacity] duration-[280ms] ease-out',
                menuOpen ? 'opacity-100' : 'pointer-events-none opacity-0',
              )}
              style={{ width: MENU_W, height: menuOpen ? MENU_H : 0 }}
            >
              <div
                className="flex flex-col"
                style={{ gap: TAB_GAP, padding: MENU_PAD }}
              >
                {COMMUNITY_TABS.map((tab, i) => (
                  <NavLink
                    key={tab.to}
                    to={tab.to}
                    onClick={scrollToTop}
                    style={{
                      height: TAB_H,
                      // 열릴 때만 순차로, 닫힐 때는 한꺼번에
                      transitionDelay: menuOpen ? `${i * 80}ms` : '0ms',
                    }}
                    className={({ isActive }) =>
                      cn(
                        'flex shrink-0 items-center justify-center rounded-lg px-3 text-[14.5px]',
                        // Tailwind v4 의 translate-* 는 transform 이 아니라
                        // translate 프로퍼티를 쓴다. 여기 빠지면 슬라이드가 안 먹는다.
                        'transition-[color,background-color,opacity,translate] duration-[260ms] ease-out',
                        isActive ? NAV_ACTIVE : NAV_IDLE,
                        menuOpen
                          ? 'translate-y-0 opacity-100'
                          : '-translate-y-1.5 opacity-0',
                      )
                    }
                  >
                    {tab.label}
                  </NavLink>
                ))}
              </div>
            </div>
          </div>

          {isAdmin && (
            <NavLink to={ADMIN_NAV.to} className={linkClass} onClick={scrollToTop}>
              {ADMIN_NAV.label}
            </NavLink>
          )}
        </nav>

        {/* 오른쪽 인증 컨트롤 — nav 와 같은 이유로 캡슐 밖에 겹쳐 얹는다.
            알림 패널이 이 묶음의 좌우 폭(inset-x-0)을 그대로 쓰기 때문에
            "알림 아이콘 아래 ~ Nav Bar 오른쪽 끝" 영역이 계산 없이 맞춰진다.
            right-px 는 캡슐 테두리 1px, pr-6 은 캡슐의 가로 패딩과 같은 값. */}
        <div className="absolute right-px top-px hidden h-[64px] items-center gap-2.5 pr-6 text-sm lg:flex">
          {user ? (
            <>
              <NotificationBell open={notiOpen} onOpenChange={setNotiOpen} />
              <ProfileButton user={user} />
              <Button
                variant="outline"
                size="sm"
                className={AUTH_CTRL_H}
                onClick={logout}
              >
                로그아웃
              </Button>
            </>
          ) : (
            <Button
              size="sm"
              className={AUTH_CTRL_H}
              onClick={() => navigate('/login')}
            >
              로그인
            </Button>
          )}
        </div>
      </div>
    </header>
  );
}
