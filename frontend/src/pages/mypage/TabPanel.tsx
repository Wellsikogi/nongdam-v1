import type { ReactNode } from 'react';

/**
 * 마이페이지 탭 화면의 공통 껍데기.
 * 탭 명칭과 설명 문구를 좌측 상단에 두 줄로 놓고, 설명 문구와 같은 줄 오른쪽 끝에
 * 탭별 전환 버튼(aside)을 붙인다. 그 아래가 탭 본문이다.
 */
export default function TabPanel({
  title,
  desc,
  aside,
  children,
}: {
  title: string;
  desc: ReactNode;
  /** 설명 문구 줄의 오른쪽 끝에 놓을 요소 (게시글 · 좋아하는 콘텐츠 탭의 전환 버튼) */
  aside?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section>
      <header className="mb-6 flex flex-wrap items-end justify-between gap-x-4 gap-y-3">
        <div className="min-w-0">
          <h2 className="font-display text-[21px] font-bold">{title}</h2>
          <p className="mt-1.5 text-[14px] text-ink-2">{desc}</p>
        </div>
        {aside && <div className="flex shrink-0 flex-wrap gap-2">{aside}</div>}
      </header>

      {children}
    </section>
  );
}
