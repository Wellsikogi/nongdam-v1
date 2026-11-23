import { useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { ArrowDown, ArrowRight, ArrowUp, Bell, ChatCircle, Heart } from '@phosphor-icons/react';
import type { PricePoint } from '../../types';
import Section, { Band } from '../../components/ui/Section';
import SplitText from '../../components/common/SplitText';
import LineChart from '../../components/common/LineChart';
import ProduceIcon from '../../components/common/ProduceIcon';
import { PRODUCE_CATALOG } from '../../lib/produceCatalog';
import { addDays, dateFromToday } from '../../lib/priceSeries';
import { cn } from '../../lib/cn';

/**
 * 서비스 소개 — 상단 네비게이션 "서비스 소개"
 *
 * QA: "소개 섹션 텍스트 축소, 이미지·사진 중심으로 전환". 문단으로 설명하던 것을 전부
 * **보이는 것**으로 바꿨다 — 품목 아이콘 모자이크, 실제 화면과 같은 그래프 · 요인 칩 · 레시피
 * 영상 썸네일(유튜브 실제 이미지) · 커뮤니티 알림 카드. 글은 제목 한 줄 + 설명 한 줄까지만 둔다.
 *
 * 그래프 · 칩은 진짜 데이터가 아니라 **모양을 보여주는 예시**다. 소개 페이지가 가격 API 를
 * 매번 부르면 느려지고, 값이 바뀌면 설명이 어긋난다. 예시임을 카드 안에 적어둔다.
 */
const HERO_TITLE = '데이터로 미리 보는 장보기 타이밍';
const HERO_DESC = '오늘 가격과 앞으로 7일의 흐름을 한눈에.';

/** 히어로 모자이크에 깔 품목 — 사전 순서 그대로 앞에서부터 */
const MOSAIC_COUNT = 24;

/**
 * 예시 그래프 — 실제 7일 + 예측 7일 모양. 값은 배추(원/kg)의 흔한 흐름을 본떠 만든 예시다.
 * 날짜는 오늘 기준으로 계산해 그래프의 X축이 늘 "요즘" 으로 보이게 한다.
 */
const SAMPLE_ACTUAL = [2960, 2940, 2905, 2870, 2853, 2841, 2830];
const SAMPLE_FORECAST = [2875, 2886, 2889, 2914, 2903, 2888, 2887];
const SAMPLE_POINTS: PricePoint[] = [
  ...SAMPLE_ACTUAL.map((price, i) => ({
    date: dateFromToday(i - (SAMPLE_ACTUAL.length - 1)),
    price,
    forecast: false,
  })),
  ...SAMPLE_FORECAST.map((price, i) => ({
    date: addDays(dateFromToday(0), i + 1),
    price,
    forecast: true,
  })),
];

/** 예시 요인 칩 — 실제 상세 페이지의 "이렇게 본 이유" 와 같은 모양 */
const SAMPLE_FACTORS = [
  { label: '최근 가격 흐름', direction: 'up' },
  { label: '출하량', direction: 'down' },
  { label: '산지 비 예보', direction: 'up' },
] as const;

/**
 * 레시피 썸네일 — 실제 서비스 레시피의 유튜브 영상 ID. 사진이 있는 유일한 데이터라
 * 소개 페이지의 "사진" 역할을 맡는다. 레시피가 내려가면 썸네일이 회색으로 보일 뿐 깨지지 않는다.
 */
const SAMPLE_RECIPES = [
  { id: '781', youtubeId: 'E0_C7pZOa98', title: '막김치' },
  { id: '694', youtubeId: 'Pxqz9vPSOFI', title: '바지락칼국수' },
  { id: '709', youtubeId: 'BmlK4bl6olI', title: '애호박찌개' },
  { id: '534', youtubeId: 'xuLiwRyKwNw', title: '콩비지 닭볶음탕' },
] as const;

const DATA_SOURCES = [
  {
    name: '농산물유통정보(KAMIS)',
    caption: '가격',
    href: 'https://www.kamis.or.kr/customer/main/main.do',
    src: '/source-logos/kamis.svg',
    imgClassName: 'h-8 w-auto object-contain',
  },
  {
    name: '기상청',
    caption: '날씨',
    href: 'https://www.weather.go.kr/w/index.do',
    src: '/source-logos/kma.svg',
    imgClassName: 'h-[52px] w-auto object-contain',
  },
] as const;

const THUMB_BASE = 'https://i.ytimg.com/vi/';

export default function AboutPage() {
  const [titleDone, setTitleDone] = useState(false);
  const mosaic = PRODUCE_CATALOG.slice(0, MOSAIC_COUNT);

  return (
    <>
      {/* ---------- 히어로: 품목 아이콘 모자이크 위에 제목 한 줄 ---------- */}
      <section className="relative mb-12 overflow-hidden rounded-[24px] border border-green-200 bg-brand-soft px-6 py-12 text-center sm:px-10 sm:py-14">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 grid grid-cols-6 place-items-center gap-2 p-4 opacity-[0.18] sm:grid-cols-8 lg:grid-cols-12"
        >
          {mosaic.map((produce) => (
            <ProduceIcon key={produce.itemId} itemId={produce.itemId} size={56} />
          ))}
        </div>
        <div className="relative">
          <SplitText
            tag="h1"
            text={HERO_TITLE}
            className="text-[clamp(26px,3.4vw,36px)] font-extrabold tracking-[-0.02em] text-green-900"
            onAnimationComplete={() => setTitleDone(true)}
          />
          <SplitText
            text={HERO_DESC}
            className="mx-auto mt-2 text-[16px] text-ink-2"
            start={titleDone}
          />
          <div className="mt-6 flex flex-wrap items-center justify-center gap-2">
            {PRODUCE_CATALOG.slice(0, 8).map((produce) => (
              <Link
                key={produce.itemId}
                to={`/prices/${produce.itemId}`}
                className="flex items-center gap-1.5 rounded-full border border-line bg-surface px-3 py-1.5 text-[13px] font-semibold text-ink-2 shadow-card transition-colors hover:border-brand hover:text-brand"
              >
                <ProduceIcon itemId={produce.itemId} size={20} />
                {produce.name}
              </Link>
            ))}
            <span className="text-[13px] text-ink-3">외 {PRODUCE_CATALOG.length - 8}종</span>
          </div>
        </div>
      </section>

      {/* ---------- 네 가지 기능: 글 대신 실제 화면 모양으로 ---------- */}
      <div className="mb-14 grid gap-5 md:grid-cols-2">
        {/* 1. 가격 예측 그래프 */}
        <ShowcaseCard
          title="오늘 가격과 앞으로 7일 예측"
          caption="실선은 실제가, 점선은 예상가 · 가로 점선은 앞으로 가장 싼 값"
          to="/prices"
          linkLabel="가격 정보 보기"
        >
          <div className="text-down-ink">
            <LineChart points={SAMPLE_POINTS} width={420} height={140} unit="원/kg" className="w-full" />
          </div>
          <div className="mt-2 flex items-center justify-between text-[12px] text-ink-3">
            <span>지금 2,830원/kg</span>
            <span>7일 후 예상 2,887원/kg</span>
          </div>
          <SampleTag />
        </ShowcaseCard>

        {/* 2. 변동 원인 칩 */}
        <ShowcaseCard
          title="왜 오르고 내리는지 이유까지"
          caption="산지 날씨 · 출하량 · 최근 가격 흐름을 모델이 어떻게 봤는지 보여드려요"
          to="/prices/cabbage"
          linkLabel="배추 예측 보기"
        >
          <div className="rounded-xl border border-line bg-surface p-4">
            <div className="flex items-baseline gap-2">
              <span className="tnum font-display text-[22px] font-medium text-ink">2,883원/kg</span>
              <span className="tnum inline-flex items-center gap-1 rounded-full bg-up-soft px-2 py-0.5 text-[12px] font-semibold text-up-ink">
                <ArrowUp size={11} weight="bold" aria-hidden="true" />
                상승 +1.9%
              </span>
            </div>
            <p className="mt-1 text-[13.5px] font-semibold text-up-ink">살짝 오를 것 같아요</p>
            <ul className="mt-3 flex flex-wrap gap-1.5">
              {SAMPLE_FACTORS.map((factor) => (
                <li
                  key={factor.label}
                  className={cn(
                    'inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[12px] font-semibold',
                    factor.direction === 'up' ? 'bg-up-soft text-up-ink' : 'bg-down-soft text-down-ink',
                  )}
                >
                  {factor.direction === 'up' ? (
                    <ArrowUp size={11} weight="bold" aria-hidden="true" />
                  ) : (
                    <ArrowDown size={11} weight="bold" aria-hidden="true" />
                  )}
                  {factor.label}
                </li>
              ))}
            </ul>
          </div>
          <SampleTag />
        </ShowcaseCard>

        {/* 3. 레시피 — 실제 영상 썸네일 */}
        <ShowcaseCard
          title="재료비가 싸진 날의 레시피"
          caption="영상으로 보는 레시피에 오늘 재료비를 붙여드려요"
          to="/recipes"
          linkLabel="레시피 마당 보기"
        >
          <div className="grid grid-cols-2 gap-2">
            {SAMPLE_RECIPES.map((recipe) => (
              <Link
                key={recipe.id}
                to={`/recipes/${recipe.id}`}
                className="group relative overflow-hidden rounded-lg"
              >
                <img
                  src={`${THUMB_BASE}${recipe.youtubeId}/mqdefault.jpg`}
                  alt={`${recipe.title} 레시피 영상`}
                  className="aspect-video w-full bg-surface-2 object-cover transition-transform group-hover:scale-[1.03]"
                />
                <span className="absolute inset-x-0 bottom-0 bg-linear-to-t from-black/65 to-transparent px-2 pt-5 pb-1.5 text-[12px] font-semibold text-white">
                  {recipe.title}
                </span>
              </Link>
            ))}
          </div>
        </ShowcaseCard>

        {/* 4. 커뮤니티 · 알림 */}
        <ShowcaseCard
          title="관심 품목 알림과 이야기 나누기"
          caption="관심 농산물 가격이 움직이면 알려드리고, 장보기 팁은 게시판에서"
          to="/community/free"
          linkLabel="자유게시판 보기"
        >
          <ul className="flex flex-col gap-2">
            <MockRow
              icon={<Bell size={16} weight="fill" className="text-accent" />}
              title="딸기 가격이 올랐어요"
              meta="관심 농산물 · 전일 대비 +11%"
            />
            <MockRow
              icon={<Heart size={16} weight="fill" className="text-up" />}
              title="배추 한 포기 오래 보관하는 법 공유해요"
              meta="좋아요 24 · 댓글 5"
            />
            <MockRow
              icon={<ChatCircle size={16} weight="fill" className="text-brand" />}
              title="양파 반 개 남았을 때 활용 레시피"
              meta="댓글이 달렸어요"
            />
          </ul>
          <SampleTag />
        </ShowcaseCard>
      </div>

      {/* ---------- 데이터 출처: 로고 두 개 + 한 줄 ---------- */}
      <Section title="데이터 출처" tone="accent">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          <Band tone="accent" className="lg:flex-1">
            가격은 <b>KAMIS</b>, 날씨는 <b>기상청</b> 자료예요. 두 데이터를 함께 분석해 가격이 움직이는
            이유와 앞으로의 흐름을 예측해요.
          </Band>
          <div className="flex justify-center gap-6">
            {DATA_SOURCES.map(({ name, caption, href, src, imgClassName }) => (
              <a
                key={name}
                href={href}
                target="_blank"
                rel="noreferrer noopener"
                aria-label={`${name} 사이트 새 창으로 열기`}
                className="flex flex-col items-center gap-2"
              >
                <span className="flex size-24 items-center justify-center rounded-full border border-line bg-surface shadow-card transition-all hover:-translate-y-0.5 hover:border-brand hover:shadow-lift">
                  <img src={src} alt={name} className={imgClassName} />
                </span>
                <span className="text-[12.5px] font-semibold text-ink-3">{caption}</span>
              </a>
            ))}
          </div>
        </div>
      </Section>

      <div className="rounded-2xl border border-brand/20 bg-brand-soft px-6 py-10 text-center">
        <p className="mb-4 text-lg font-bold text-ink sm:text-xl">
          궁금한 농산물의 가격을 바로 확인해보세요.
        </p>
        <Link
          to="/prices"
          className="inline-flex items-center gap-1.5 rounded-full bg-brand px-6 py-3 text-[15px] font-semibold text-white transition-colors hover:bg-brand-hover"
        >
          가격정보 보러가기
          <ArrowRight size={17} weight="bold" />
        </Link>
      </div>
    </>
  );
}

/** 기능 소개 카드 — 제목 한 줄 · 설명 한 줄 · 그 아래는 전부 화면 모양 */
function ShowcaseCard({
  title,
  caption,
  to,
  linkLabel,
  children,
}: {
  title: string;
  caption: string;
  to: string;
  linkLabel: string;
  children: ReactNode;
}) {
  return (
    <div className="flex flex-col rounded-2xl border border-line bg-surface p-5 shadow-card">
      <h2 className="font-display text-[17px] font-extrabold text-ink">{title}</h2>
      <p className="mt-1 mb-4 text-[13px] text-ink-3">{caption}</p>
      <div className="relative flex-1 rounded-xl bg-bg p-3">{children}</div>
      <Link
        to={to}
        className="mt-4 inline-flex items-center gap-1 self-end text-[13.5px] font-semibold text-brand hover:text-brand-hover"
      >
        {linkLabel}
        <ArrowRight size={14} weight="bold" />
      </Link>
    </div>
  );
}

function SampleTag() {
  return (
    <span className="absolute top-2 right-2 rounded-full bg-surface px-2 py-0.5 text-[10.5px] font-semibold text-ink-decor">
      예시 화면
    </span>
  );
}

function MockRow({ icon, title, meta }: { icon: ReactNode; title: string; meta: string }) {
  return (
    <li className="flex items-center gap-3 rounded-xl border border-line bg-surface px-3.5 py-2.5">
      <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-surface-2">
        {icon}
      </span>
      <span className="min-w-0">
        <span className="block truncate text-[13.5px] font-semibold text-ink">{title}</span>
        <span className="block text-[11.5px] text-ink-3">{meta}</span>
      </span>
    </li>
  );
}
