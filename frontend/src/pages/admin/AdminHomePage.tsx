import { Link } from 'react-router-dom';
import { ArrowRight, Flag, ForkKnife, Tag } from '@phosphor-icons/react';
import { useAuth } from '../../context/AuthContext';
import Card, { CardGrid } from '../../components/ui/Card';
import { Band, PageHead } from '../../components/ui/Section';

/**
 * 관리자 허브 — 헤더 '관리자' 메뉴가 여는 첫 화면. 도구 셋을 한 곳에서 고른다.
 *
 * 관리자 계정은 회원가입으로 만들 수 없고 운영진이 DB 에서 권한을 부여한다
 * (docs/ADMIN_ACCOUNT_DESIGN.md). 이 화면은 AdminRoute 가 감싸므로 role 이 ADMIN 인
 * 사용자만 본다 — 실제 권한 검사는 서버가 한다.
 */
const TOOLS = [
  {
    to: '/admin/reports',
    icon: Flag,
    title: '신고 관리',
    desc: '신고된 글·댓글을 블라인드하거나 되돌리고, 반복 신고 회원을 제재해요.',
  },
  {
    to: '/admin/recipes',
    icon: ForkKnife,
    title: '레시피 검수',
    desc: '영상이 빠졌거나 재료 파싱이 의심되는 레시피를 확인하고 노출을 켜고 꺼요.',
  },
  {
    to: '/admin/staples',
    icon: Tag,
    title: '공산품 단가표',
    desc: '간장·설탕처럼 시세가 없는 재료의 고정 단가를 넣어 재료비 계산에 반영해요.',
  },
] as const;

export default function AdminHomePage() {
  const { user } = useAuth();

  return (
    <>
      <PageHead
        title="관리자"
        desc={`${user?.nickname ?? '관리자'}님, 관리자 계정으로 로그인했어요. 아래 도구는 관리자 권한이 있는 계정에서만 동작합니다.`}
      />

      <CardGrid className="mb-8">
        {TOOLS.map(({ to, icon: Icon, title, desc }) => (
          <Link key={to} to={to} className="group block">
            <Card interactive className="flex h-full flex-col gap-3">
              <span className="flex size-12 items-center justify-center rounded-full bg-brand-soft text-brand">
                <Icon size={24} weight="duotone" />
              </span>
              <span className="font-display text-base font-extrabold transition-colors group-hover:text-brand">
                {title}
              </span>
              <p className="text-[13.5px] leading-relaxed text-ink-2">{desc}</p>
              <span className="mt-auto inline-flex items-center gap-1 text-[13px] font-semibold text-brand">
                열기
                <ArrowRight size={14} weight="bold" />
              </span>
            </Card>
          </Link>
        ))}
      </CardGrid>

      <Band>
        <p className="text-[13.5px] leading-relaxed text-ink-2">
          새 건의사항이 올라오면 알림함에 <b>새 건의사항</b> 알림이 와요. 관리자 권한을 다른 계정에
          주려면 운영진이 DB 에서 회원의 역할을 ADMIN 으로 바꿉니다 — 화면에서는 바꿀 수 없어요.
        </p>
      </Band>
    </>
  );
}
