import { Fragment, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { YoutubeLogo } from '@phosphor-icons/react';
import type { RecipeIngredient } from '../../types';
import type { RecipeCost } from '../../lib/recipeCost';
import { formatChange } from '../../lib/signal';
import { formatKoreanDate, formatWon } from '../../lib/priceSeries';
import { useRecipeLikeAction } from '../../lib/useRecipeLikeAction';
import { cn } from '../../lib/cn';
import LikeButton from '../common/LikeButton';
import LineChart from '../common/LineChart';
import ProduceIcon from '../common/ProduceIcon';
import { Chip } from '../ui/Chip';
import Pagination from '../ui/Pagination';

/**
 * 재료 표의 페이지 크기 — 실제 값은 영상 카드 높이를 재서 정하고(아래 useLayoutEffect),
 * 이 둘은 그 계산의 처음값과 하한이다.
 *
 * 영상이 16:9 라 왼쪽 칸이 그리 높지 않은데, 재료가 20개 넘는 레시피를 다 펼치면 오른쪽
 * 칸만 끝없이 길어져 두 칸의 균형이 깨진다. 넘치는 줄은 페이지로 끊는다.
 * (합계 줄은 페이지와 무관하게 레시피 전체 기준이라 항상 보인다.)
 */
const DEFAULT_ROWS_PER_PAGE = 6;
/** 아무리 좁아도 이보다 잘게 끊지는 않는다 — 페이지만 늘고 읽기 어려워진다 */
const MIN_ROWS_PER_PAGE = 4;
/** 그리드 칸 사이 여백(gap-4). 왼쪽 두 카드의 합산 높이를 잴 때 함께 더한다. */
const GRID_GAP = 16;
/** 재료 카드의 위아래 안쪽 여백(p-4 × 2) — 내용이 쓸 수 있는 높이에서 빼야 한다. */
const CARD_PADDING_Y = 32;

/** 숟가락·컵 계량 표기 — 이런 표기만 g/ml 로 바꿔 보이고, g·ml·개수 표기는 원문 그대로 둔다 */
const SPOON_OR_CUP = /숟가락|큰술|작은술|티스푼|스푼|종이컵|컵|국자|(^|[^A-Za-z가-힣])[Tt](?![A-Za-z가-힣])/;

/**
 * 정량 칸에 보여줄 글자. "0.2 숟가락" 처럼 계량 단위로 적힌 분량은 서버가 준 그램(1숟가락 = 15)과
 * 단위(고체 g · 액체 ml)로 "3g" / "15ml" 로 바꾸고 원문 표기는 툴팁에 남긴다.
 * 합쳐진 줄("1숟가락 + 0.2숟가락")도 그램은 이미 합산돼 있어 한 값으로 나온다.
 */
/** 변동 금액 표기 — 오를 때는 부호를 붙여 준다(내릴 때는 값에 이미 `-` 가 있다) */
function formatSignedWon(diff: number): string {
  const rounded = Math.round(diff);
  return `${rounded > 0 ? '+' : ''}${formatWon(rounded)}`;
}

function displayAmount(ingredient: RecipeIngredient): { text: string; original?: string } {
  const raw = ingredient.amount;
  if (!raw) return { text: '분량 미표기' };
  if (ingredient.quantityKg == null || !SPOON_OR_CUP.test(raw)) return { text: raw };
  const amount = Math.round(ingredient.quantityKg * 1000 * 10) / 10;
  return { text: `${amount}${ingredient.unit ?? 'g'}`, original: raw };
}

/**
 * 레시피 한 편의 재료비 화면 —
 * 위쪽에 유튜브 영상(16:9) + 제목·재료/정량/가격을 나란히, 아래에 재료 전체를 합산한
 * 가격 추이 그래프를 폭 전체로 놓는다. 재료가 많으면 표를 페이지로 끊는다.
 *
 * 레시피 마당의 "추천 레시피"와 레시피 상세 페이지가 같은 화면을 공유한다.
 */
export default function RecipeCostView({
  cost,
  titleTo,
  linkState,
  headingLevel = 3,
}: {
  cost: RecipeCost;
  /** 제목을 상세 페이지 링크로 만든다 (상세 페이지 자신에서는 넘기지 않는다) */
  titleTo?: string;
  /** 링크를 타고 갈 때 남길 state — 상세에서 "어디서 왔는지"를 알려준다 */
  linkState?: unknown;
  /** 상세 페이지에서는 이 제목이 곧 문서 제목이라 h1 으로 올린다 */
  headingLevel?: 1 | 3;
}) {
  const { recipe } = cost;
  const Heading = headingLevel === 1 ? 'h1' : 'h3';
  /** 가격 추적 품목이 아닌 재료(조미료 등) — 표에는 보이지만 재료비에는 안 들어간다 */
  const untrackedCount = recipe.ingredients.filter((ingredient) => !ingredient.itemId).length;
  const { liked, count, handleToggle } = useRecipeLikeAction(recipe);

  const [page, setPage] = useState(1);
  // 같은 화면에서 다른 레시피로 바뀌면 1페이지로 되돌린다
  useEffect(() => setPage(1), [recipe.id]);

  /**
   * 한 페이지에 몇 줄을 놓을지는 **영상 카드 높이에 맞춰 재서 정한다.**
   *
   * 고정 숫자로 두면 레시피마다 어긋난다 — 요약이 한 줄인지 두 줄인지, 태그가 있는지,
   * 소제목 줄이 몇 개인지에 따라 표 위아래로 들어가는 높이가 달라지기 때문이다.
   * 그래서 (영상 카드 높이 − 표 본문을 뺀 나머지) ÷ 한 줄 높이 로 그때그때 계산한다.
   */
  const videoCardRef = useRef<HTMLDivElement>(null);
  const chartCardRef = useRef<HTMLDivElement>(null);
  const ingredientCardRef = useRef<HTMLDivElement>(null);
  const tbodyRef = useRef<HTMLTableSectionElement>(null);
  const [rowsPerPage, setRowsPerPage] = useState(DEFAULT_ROWS_PER_PAGE);

  /*
   * 창 폭이 바뀌면(= 영상 높이가 바뀌면) 아래 조정을 다시 돌리기 위한 신호.
   * ResizeObserver 하나로는 부족하다 — 2열↔1열로 갈리는 순간처럼 관찰 대상이 사라졌다
   * 나타나는 경우를 놓친다. 창 리사이즈와 lg 경계 통과도 같이 듣는다.
   */
  const [resizeTick, setResizeTick] = useState(0);
  useEffect(() => {
    const bump = () => setResizeTick((n) => n + 1);
    const observer = new ResizeObserver(bump);
    if (videoCardRef.current) observer.observe(videoCardRef.current);
    if (chartCardRef.current) observer.observe(chartCardRef.current);
    const wide = window.matchMedia('(min-width: 1024px)');
    window.addEventListener('resize', bump);
    wide.addEventListener('change', bump);
    return () => {
      observer.disconnect();
      window.removeEventListener('resize', bump);
      wide.removeEventListener('change', bump);
    };
  }, []);

  /*
   * 한 번에 계산하지 않고 **그려진 높이를 보고 한 줄씩 맞춘다.**
   *
   * 표의 줄 수와 재료 개수가 다르기 때문이다 — 소제목([양념장] 등) 줄이 섞이고, 페이지가
   * 생기면 버튼 줄만큼 카드가 또 길어진다. 넘치면 한 줄 줄이고, 한 줄이 더 들어갈 만큼
   * 남으면 한 줄 늘린다. 두 조건 사이에 한 줄만큼의 빈 구간이 있어 왔다 갔다 하지 않는다.
   */
  useLayoutEffect(() => {
    const video = videoCardRef.current;
    const chart = chartCardRef.current;
    const card = ingredientCardRef.current;
    const body = tbodyRef.current;
    if (!video || !chart || !card || !body || body.rows.length === 0) return;

    // 좁은 화면에서는 두 칸이 위아래로 쌓여 맞출 높이가 없다 — 전부 펼친다.
    if (!window.matchMedia('(min-width: 1024px)').matches) {
      if (rowsPerPage !== recipe.ingredients.length) setRowsPerPage(recipe.ingredients.length);
      return;
    }

    /*
     * 1페이지에서만 잰다.
     *
     * 마지막 페이지는 남은 재료만 담겨 늘 덜 차 있다. 그 상태로 재면 "자리가 남는다"고
     * 보고 줄 수를 계속 늘리는데, 그러면 전체 페이지 수가 줄어 보고 있던 페이지가
     * 사라진다 — 2페이지짜리 레시피에서 마지막 페이지를 누르면 페이지네이션이 통째로
     * 없어지던 버그가 이것이었다.
     */
    if (page !== 1) return;

    // 맞출 높이는 왼쪽 칸 전체 — 영상 + 칸 사이 여백(gap-4 = 16) + 추이.
    // 카드 안쪽 여백(p-4, 위아래 32)은 내용이 쓸 수 없으므로 빼둔다.
    const target =
      video.getBoundingClientRect().height +
      GRID_GAP +
      chart.getBoundingClientRect().height -
      CARD_PADDING_Y;
    const cardHeight = card.getBoundingClientRect().height;
    const rowHeight = body.getBoundingClientRect().height / body.rows.length;

    if (cardHeight > target + 1 && rowsPerPage > MIN_ROWS_PER_PAGE) {
      setRowsPerPage(rowsPerPage - 1);
    } else if (cardHeight + rowHeight <= target && rowsPerPage < recipe.ingredients.length) {
      setRowsPerPage(rowsPerPage + 1);
    }
  }, [rowsPerPage, page, recipe.id, recipe.ingredients.length, resizeTick]);

  const totalPages = Math.max(1, Math.ceil(recipe.ingredients.length / rowsPerPage));
  const currentPage = Math.min(page, totalPages);
  const pageStart = (currentPage - 1) * rowsPerPage;
  const visibleIngredients = recipe.ingredients.slice(pageStart, pageStart + rowsPerPage);

  return (
    <div className="flex flex-col gap-4">
      {/* 제목 — 폭 전체를 쓰는 머리 띠. 메인 검색 섹션과 같은 연녹색 면을 쓴다. */}
      <div className="rounded-2xl border border-green-200 bg-brand-soft px-5 py-4 text-center shadow-card">
        <Heading
          className={cn(
            'font-display font-bold break-keep',
            headingLevel === 1 ? 'text-[23px]' : 'text-[19px]',
          )}
        >
          {titleTo ? (
            <Link to={titleTo} state={linkState} className="transition-colors hover:text-brand">
              {recipe.title}
            </Link>
          ) : (
            recipe.title
          )}
        </Heading>
      </div>

      {/* 왼쪽에 영상(16:9)과 재료비 추이를 위아래로 쌓고, 오른쪽 재료 칸이 그 둘의 높이를
          통째로 쓴다. 영상만 옆에 두면 오른쪽 칸이 385px 밖에 안 돼 재료를 네댓 개씩
          끊어야 했는데, 추이까지 왼쪽으로 내리면 두 배 높이가 나와 대개 한 페이지에 들어간다.
          추이 그래프의 가로 폭도 영상과 같아진다. */}
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)]">
        {/* 유튜브 영상 — 16:9. 칸의 폭을 채우고 높이는 비율을 따라간다.
            이 카드의 높이가 오른쪽 재료 표의 페이지 크기를 정하는 기준이 된다. */}
        <div
          ref={videoCardRef}
          className="flex items-start justify-center rounded-2xl border border-line bg-surface p-3 shadow-card lg:self-start"
        >
          {recipe.youtubeId ? (
            <iframe
              src={`https://www.youtube-nocookie.com/embed/${recipe.youtubeId}`}
              title={`${recipe.title} 영상`}
              allow="accelerometer; clipboard-write; encrypted-media; picture-in-picture"
              allowFullScreen
              className="aspect-video h-auto w-full rounded-xl border-0"
            />
          ) : (
            /* 실제 영상을 붙이기 전까지 자리만 잡아둔다 — 임의의 영상을 채우지 않는다. */
            <div className="flex aspect-video h-auto w-full flex-col items-center justify-center gap-2 rounded-xl border-[1.5px] border-dashed border-line-strong bg-surface-2 px-3 text-center">
              <YoutubeLogo size={30} weight="duotone" className="text-ink-decor" />
              <span className="font-display text-[13px] font-bold text-ink-2">유튜브 영상</span>
              <span className="text-[11.5px] text-ink-3">영상 연동 후 노출됩니다.</span>
            </div>
          )}
        </div>

        {/* 재료 · 정량 · 가격 — 왼쪽 두 카드(영상 · 추이)의 높이를 통째로 쓴다 */}
        {/* 카드는 왼쪽 칸 높이까지 늘어나고(재료가 적으면 아래가 비는 대신 두 칸이 나란히
            끝난다), 줄 수 계산은 늘어난 박스가 아니라 안쪽 내용 높이로 한다. */}
        <div className="rounded-2xl border border-line bg-surface p-4 shadow-card lg:row-span-2">
          <div ref={ingredientCardRef} className="flex flex-col">
          {/* 좋아요는 칸 맨 위 왼쪽에. 하트만 있으면 무엇을 누르는 건지 알기 어려워
              옆에 한 줄을 붙인다. */}
          {/* 이 화면의 좋아요는 목록 카드 안의 보조 하트가 아니라 눌러 달라고 두는 자리라
              같은 컴포넌트를 쓰되 크기만 키운다(에셋이 아니라 size 로 그리는 아이콘이다). */}
          <div className="mb-2 flex items-center gap-2.5">
            <LikeButton
              liked={liked}
              count={count}
              onToggle={handleToggle}
              size={28}
              layout="inline"
              countClassName="text-[13px]"
            />
            <span className="text-[12.5px] text-ink-3">이 레시피가 마음에 들면, 좋아요!</span>
          </div>
          <p className="text-[13.5px] text-ink-2">{recipe.summary}</p>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {recipe.tags.map((tag) => (
              <Chip key={tag} tone="muted">
                {tag}
              </Chip>
            ))}
          </div>

          <table className="mt-3 w-full border-t border-line text-[13px]">
            <caption className="sr-only">{recipe.title} 재료와 정량, 재료별 가격</caption>
            <thead>
              <tr className="text-ink-3">
                <th scope="col" className="py-1.5 text-left font-semibold">
                  재료
                </th>
                <th scope="col" className="py-1.5 text-left font-semibold">
                  정량
                </th>
                <th scope="col" className="py-1.5 text-right font-semibold">
                  가격
                </th>
              </tr>
            </thead>
            <tbody ref={tbodyRef}>
              {visibleIngredients.map((ingredient, indexInPage) => {
                const index = pageStart + indexInPage;
                const priced = ingredient.itemId
                  ? cost.priced.find((entry) => entry.ingredient.itemId === ingredient.itemId)
                  : undefined;
                const amount = displayAmount(ingredient);
                // 원문 소제목([양념장] 등)이 바뀌는 자리에 구분 줄을 넣는다 — 재료가 20개 넘는
                // 레시피는 묶음 없이 나열하면 읽을 수 없다.
                // 페이지 첫 줄에서는 앞 페이지와 같은 묶음이라도 다시 적는다. 안 그러면
                // 그 페이지만 봤을 때 어느 묶음의 재료인지 알 수 없다.
                const previous = index > 0 ? recipe.ingredients[index - 1] : undefined;
                const sectionStarts =
                  Boolean(ingredient.section) &&
                  (indexInPage === 0 || ingredient.section !== previous?.section);
                return (
                  <Fragment key={`${index}-${ingredient.itemId ?? ingredient.label}`}>
                    {sectionStarts && (
                      <tr className="border-t border-line">
                        <th
                          scope="rowgroup"
                          colSpan={3}
                          className="pt-2 pb-0.5 text-left text-[11.5px] font-semibold text-ink-3"
                        >
                          {ingredient.section}
                        </th>
                      </tr>
                    )}
                    <tr className="border-t border-line">
                      <td className="py-1">
                        {ingredient.itemId ? (
                          <Link
                            to={`/prices/${ingredient.itemId}`}
                            className="flex items-center gap-2 font-semibold transition-colors hover:text-brand"
                          >
                            <ProduceIcon itemId={ingredient.itemId} size={22} />
                            {ingredient.label}
                          </Link>
                        ) : (
                          // 조미료 등 — 가격 추적 품목이 아니라 링크·아이콘 없이 이름만
                          <span className="flex items-center gap-2 text-ink-2">
                            <span aria-hidden="true" className="inline-block size-[22px]" />
                            {ingredient.label}
                          </span>
                        )}
                      </td>
                      {/* 원문에 분량이 없는 재료(고명 등)는 빈칸 대신 그 사실을 적어 준다 */}
                      <td className="py-1 text-ink-2">
                        {amount.original ? (
                          <span title={`원문 표기: ${amount.original}`}>{amount.text}</span>
                        ) : (
                          amount.text
                        )}
                        {ingredient.estimated && (
                          // 원문에 양이 없어 서버 기본 분량표로 채운 줄 — 계산에는 넣되 추정임을 밝힌다
                          <span
                            className="ml-1 rounded-sm bg-surface-2 px-1 py-px text-[10.5px] text-ink-3"
                            title="원문에 분량이 없어 기본 분량으로 계산했어요"
                          >
                            추정
                          </span>
                        )}
                      </td>
                      <td className="py-1 text-right">
                        {priced ? (
                          <>
                            <span className="tnum font-display font-bold">
                              {formatWon(priced.cost)}원
                            </span>
                            <span
                              className={cn(
                                'tnum ml-1.5 text-[11.5px] font-semibold',
                                priced.changePct < 0 ? 'text-down-ink' : 'text-up-ink',
                              )}
                            >
                              {formatChange(priced.changePct)}
                            </span>
                          </>
                        ) : ingredient.fixedCost != null ? (
                          // 공산품 — 관리자가 넣은 1kg(1L) 단가 × 분량. 시세와 무관하게 고정이다.
                          <>
                            <span className="tnum font-display font-bold">
                              {formatWon(ingredient.fixedCost)}원
                            </span>
                            <span className="ml-1.5 text-[11px] text-ink-3">고정가</span>
                          </>
                        ) : ingredient.itemId ? (
                          // 분량이 없어 못 계산한 것과 시세가 아직 없는 것은 이유가 다르다
                          <span className="text-[12px] text-ink-decor">
                            {ingredient.quantityKg == null ? '분량 없음' : '가격 준비 중'}
                          </span>
                        ) : (
                          <span
                            className="text-[12px] text-ink-decor"
                            title={
                              ingredient.stapleName
                                ? '단가가 아직 없거나 분량을 환산할 수 없어요'
                                : '단가표에 없는 재료예요'
                            }
                          >
                            —
                          </span>
                        )}
                      </td>
                    </tr>
                  </Fragment>
                );
              })}
            </tbody>
            {/* 합계는 두 줄로 나눈다. 한 줄에 몰면 좁은 칸에서 "고정가 …원 포함"과
                "어제보다 …%"가 각각 이름·금액 옆에 붙어 줄바꿈되며 잘렸다. */}
            <tfoot>
              <tr className="border-t-2 border-line-strong">
                <th scope="row" colSpan={2} className="pt-2 text-left font-bold">
                  재료비 합계
                </th>
                <td className="pt-2 text-right">
                  <span className="tnum font-display text-[17px] font-bold">
                    {formatWon(cost.totalNow)}원
                  </span>
                </td>
              </tr>
              <tr>
                <td colSpan={3} className="pt-0.5 pb-1">
                  <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
                    <span className="text-[11.5px] text-ink-3">
                      {[
                        cost.pricedCount < cost.totalCount
                          ? `재료 ${cost.totalCount}개 중 ${cost.pricedCount}개 가격 기준`
                          : null,
                        cost.fixedCount > 0
                          ? `고정가 ${cost.fixedCount}개 ${formatWon(cost.fixedTotal)}원 포함`
                          : null,
                        cost.estimatedCount > 0
                          ? `분량 미표기 ${cost.estimatedCount}개는 기본 분량으로 추정`
                          : null,
                        untrackedCount - cost.fixedCount > 0
                          ? `단가 없는 ${untrackedCount - cost.fixedCount}개 제외`
                          : null,
                      ]
                        .filter(Boolean)
                        .join(' · ')}
                    </span>
                    {/* 비율만 있으면 "2.8% 면 얼마지?"를 사용자가 계산해야 한다 — 금액도 같이 */}
                    <span
                      className={cn(
                        'tnum text-[12.5px] font-semibold',
                        cost.changePct < 0 ? 'text-down-ink' : 'text-up-ink',
                      )}
                    >
                      어제보다 {formatChange(cost.changePct)} ({formatSignedWon(
                        cost.totalNow - cost.totalPrev,
                      )}원)
                    </span>
                  </div>
                </td>
              </tr>
            </tfoot>
          </table>

          {/* 페이지가 하나뿐이면 Pagination 이 아무것도 그리지 않는다 */}
          <Pagination page={currentPage} totalPages={totalPages} onChange={setPage} />
          {totalPages > 1 && (
            <p className="mt-1.5 text-center text-[11.5px] text-ink-3">
              재료 {recipe.ingredients.length}개 중 {pageStart + 1}–
              {pageStart + visibleIngredients.length}번째 · 합계는 전체 기준이에요
            </p>
          )}
          </div>
        </div>

        {/* 재료 전체를 정량대로 합산한 추이 — 개별 품목이 아니라 "이 요리 한 번의 값".
            영상 바로 아래, 같은 폭으로 놓는다. */}
        <div
          ref={chartCardRef}
          className="rounded-2xl border border-line bg-surface p-5 shadow-card lg:self-start"
        >
          <div className="mb-1 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
            <h3 className="font-display text-[15px] font-bold">재료비 추이 (품목 합산)</h3>
            <span className="text-[12px] text-ink-3">
              {cost.priced.map((entry) => entry.ingredient.label).join(' + ')} · 정량 기준
            </span>
          </div>
          <p className="mb-3 text-[12.5px] text-ink-3">
            실선은 실제가, 점선은 예상가예요. 그래프에 마우스를 올리면 날짜별 재료비를 볼 수
            있어요.
            {cost.cheapest && cost.cheapest.changePct < 0 && (
              <>
                {' '}
                <b className="font-semibold text-down-ink">
                  {formatKoreanDate(cost.cheapest.date)}에 가장 싸질 것으로 보여요 (
                  {formatWon(cost.cheapest.price)}원,{' '}
                  {formatChange(cost.cheapest.changePct)}).
                </b>
              </>
            )}
          </p>
          <div className={cn('w-full', cost.changePct < 0 ? 'text-down-ink' : 'text-up-ink')}>
            <LineChart points={cost.series} width={720} height={150} />
          </div>
          <div className="mt-2 flex items-center justify-between border-t border-line pt-2.5 text-xs text-ink-3">
            <span>지금 {formatWon(cost.totalNow)}원</span>
            <span>
              예상 {formatWon(cost.series.at(-1)?.price ?? cost.totalNow)}원
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}
