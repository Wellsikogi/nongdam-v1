import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  BellRinging,
  Heart,
  NotePencil,
  Plant,
  UserCircle,
  type Icon,
} from '@phosphor-icons/react';
import { useAuth } from '../../context/AuthContext';
import { cn } from '../../lib/cn';
import Hero from '../../components/ui/Hero';
import { Placeholder } from '../../components/ui/Section';
import ProfileTab from './ProfileTab';
import FavoritesTab from './FavoritesTab';
import MyPostsTab from './MyPostsTab';
import LikedContentTab from './LikedContentTab';
import NotificationSettingsTab from './NotificationSettingsTab';

type TabKey = 'profile' | 'favorites' | 'posts' | 'liked' | 'notifications';

const TABS: { key: TabKey; label: string; icon: Icon }[] = [
  { key: 'profile', label: '내 정보', icon: UserCircle },
  { key: 'favorites', label: '관심 농산물 관리', icon: Plant },
  { key: 'posts', label: '내 활동', icon: NotePencil },
  { key: 'liked', label: '좋아하는 콘텐츠', icon: Heart },
  { key: 'notifications', label: '알림 설정', icon: BellRinging },
];

/** ?tab= 으로 들어온 값을 탭 키로 바꾼다. 모르는 값이면 첫 탭. */
function toTabKey(raw: string | null): TabKey {
  return TABS.find((tab) => tab.key === raw)?.key ?? 'profile';
}

/**
 * 마이페이지 — 기획서 ④ 마이페이지
 *
 * 상단 소개 박스(Hero)는 탭 밖에 두어 어떤 탭을 눌러도 그대로 남고, 그 아래를
 * 좌측 세로 탭 목록 + 우측 탭 화면으로 나눈다. 탭은 라우트가 아니라 로컬 상태라
 * 전환해도 페이지가 다시 마운트되지 않는다.
 *
 * 다만 밖에서 특정 탭을 지목해 들어올 수 있어야 해서(관심 품목·관심 레시피
 * 토스트의 "보기" 링크) ?tab= · ?view= 로 첫 화면을 정할 수 있게 뒀다.
 * 탭을 누를 때 URL 은 건드리지 않는다 — 탭 전환마다 히스토리가 쌓이거나
 * 스크롤이 맨 위로 튀지 않게 하려는 것이다.
 */
export default function MyPage() {
  const { user } = useAuth();
  const [searchParams] = useSearchParams();
  const paramTab = searchParams.get('tab');
  const paramView = searchParams.get('view');
  const [tab, setTab] = useState<TabKey>(() => toTabKey(paramTab));

  // 이미 마이페이지를 보고 있는 중에 다른 탭을 지목한 링크로 들어오는 경우
  // (컴포넌트가 다시 마운트되지 않으므로 초기값만으로는 반영되지 않는다)
  useEffect(() => {
    if (paramTab) setTab(toTabKey(paramTab));
  }, [paramTab]);

  if (!user) {
    return (
      <Placeholder title="로그인이 필요한 페이지입니다.">
        <Link to="/login" className="font-semibold text-brand">
          로그인하러 가기 →
        </Link>
      </Placeholder>
    );
  }

  return (
    <>
      <Hero eyebrow="My Page">
        <h1 className="text-[clamp(24px,3vw,32px)] font-extrabold">
          {user.nickname}님, 안녕하세요!
        </h1>
        <p className="mt-3 text-[15px] text-on-dark-2">
          관심 농산물과 알림, 저장한 레시피를 관리할 수 있습니다.
        </p>
      </Hero>

      <div className="mb-14 grid gap-6 md:grid-cols-[220px_1fr] md:items-start">
        {/* 좌측 세로 탭 목록 — 스크롤을 내려도 따라오도록 상단에 붙여둔다 */}
        <nav aria-label="마이페이지 메뉴" className="md:sticky md:top-[92px]">
          <ul className="flex flex-col gap-1.5">
            {TABS.map(({ key, label, icon: TabIcon }) => {
              const active = tab === key;
              return (
                <li key={key}>
                  <button
                    type="button"
                    aria-current={active ? 'page' : undefined}
                    onClick={() => setTab(key)}
                    className={cn(
                      'flex w-full cursor-pointer items-center gap-2.5 rounded-xl border px-3.5 py-3',
                      'text-left text-[14.5px] font-semibold transition-colors',
                      active
                        ? 'border-brand bg-brand-soft text-brand'
                        : 'border-line bg-surface text-ink-2 hover:border-line-strong hover:bg-surface-2 hover:text-brand',
                    )}
                  >
                    <TabIcon
                      size={18}
                      weight={active ? 'fill' : 'regular'}
                      className="shrink-0"
                    />
                    <span className="min-w-0 truncate">{label}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        </nav>

        {/* 우측 탭 화면 — 선택한 탭에 따라 통째로 교체된다 */}
        <div className="min-w-0">
          {tab === 'profile' && <ProfileTab />}
          {tab === 'favorites' && <FavoritesTab />}
          {tab === 'posts' && <MyPostsTab />}
          {tab === 'liked' && (
            <LikedContentTab initialView={paramView === 'post' ? 'post' : 'recipe'} />
          )}
          {tab === 'notifications' && <NotificationSettingsTab />}
        </div>
      </div>
    </>
  );
}
