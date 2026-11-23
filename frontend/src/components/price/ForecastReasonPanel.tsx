import { useState } from 'react';
import { ArrowDown, ArrowUp, Minus } from '@phosphor-icons/react';
import type { PriceItem } from '../../types';
import {
  describeChange,
  describeFactor,
  fallbackPeriods,
  parseForecastReason,
  type ReasonDirection,
  type ReasonPeriod,
} from '../../lib/forecastReason';
import { formatKoreanDate } from '../../lib/priceSeries';
import { formatPricePerKg } from '../../lib/priceUnit';
import { formatChange } from '../../lib/signal';
import { cn } from '../../lib/cn';
import { Band } from '../ui/Section';

/**
 * 가격 변동 원인 — 문장 대신 기간 카드 둘(앞으로 1~3일 · 4~7일)로 보여준다.
 *
 * 카드마다 구간 평균 예상가, 지금 대비 변동률(방향 아이콘 + 색), 소비자 말로 바꾼 한 줄
 * ("살짝 오를 것 같아요"), 그리고 모델이 반영한 요인 칩(가격을 올리는 쪽 ▲ / 내리는 쪽 ▼)을 놓는다.
 * 요인의 기여도는 서버 문장에 없어 칩의 순서(문장 순 = 기여 큰 순)로만 전한다.
 * 색만으로 방향을 말하지 않는다 — 아이콘과 글자를 항상 같이 둔다(컬러 시스템 규칙).
 *
 * 서버 문장을 못 읽으면(틀이 바뀐 경우) 예측 시계열로 평균가 카드만 그리고 원문을 그대로 붙인다.
 * 원문은 접힌 상태로 항상 열어볼 수 있게 둔다 — 화면이 문장을 "번역" 했으니 근거를 숨기면 안 된다.
 */
const DIRECTION_META: Record<
  ReasonDirection,
  { icon: typeof ArrowUp; label: string; text: string; soft: string }
> = {
  up: { icon: ArrowUp, label: '상승', text: 'text-up-ink', soft: 'bg-up-soft' },
  down: { icon: ArrowDown, label: '하락', text: 'text-down-ink', soft: 'bg-down-soft' },
  flat: { icon: Minus, label: '보합', text: 'text-ink-2', soft: 'bg-surface-2' },
};

export default function ForecastReasonPanel({ item }: { item: PriceItem }) {
  const parsed = parseForecastReason(item);
  const periods = parsed ?? fallbackPeriods(item);
  const [showRaw, setShowRaw] = useState(false);

  if (periods.length === 0) {
    return <Band tone="accent">{item.reason}</Band>;
  }

  return (
    <div>
      <div className="grid gap-4 sm:grid-cols-2">
        {periods.map((period) => (
          <PeriodCard key={period.key} period={period} />
        ))}
      </div>

      {!parsed && (
        <p className="mt-3 text-[12.5px] text-ink-3">
          요인 설명은 아직 정리 중이에요. 아래 원문에서 모델이 남긴 설명을 볼 수 있어요.
        </p>
      )}

      {item.reason && (
        <div className="mt-3">
          <button
            type="button"
            onClick={() => setShowRaw((v) => !v)}
            aria-expanded={showRaw}
            className="cursor-pointer text-[12.5px] font-semibold text-brand underline-offset-[3px] hover:underline"
          >
            {showRaw ? '모델 설명 원문 닫기' : '모델 설명 원문 보기'}
          </button>
          {showRaw && (
            <p className="mt-2 rounded-xl border border-line bg-surface px-4 py-3 text-[12.5px] leading-relaxed text-ink-2">
              {item.reason}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

function PeriodCard({ period }: { period: ReasonPeriod }) {
  const meta = DIRECTION_META[period.direction];
  const Icon = meta.icon;
  const first = period.dates[0];
  const last = period.dates[period.dates.length - 1];
  const range =
    first && last ? `${formatKoreanDate(first)}${first === last ? '' : ` ~ ${formatKoreanDate(last)}`}` : null;

  return (
    <div className="flex flex-col rounded-2xl border border-line bg-surface p-5 shadow-card">
      <div className="flex items-baseline justify-between gap-2">
        <h3 className="font-display text-[15px] font-bold text-ink">{period.label}</h3>
        {range && <span className="tnum text-[12px] text-ink-3">{range}</span>}
      </div>

      <div className="mt-3 flex flex-wrap items-end gap-x-3 gap-y-1">
        <span className="tnum font-display text-[24px] leading-none font-medium tracking-[-0.02em] text-ink">
          {formatPricePerKg(period.averagePrice)}
        </span>
        <span
          className={cn(
            'tnum inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[12.5px] font-semibold',
            meta.soft,
            meta.text,
          )}
        >
          <Icon size={12} weight="bold" aria-hidden="true" />
          {meta.label} {formatChange(period.changePct)}
        </span>
      </div>
      <p className="mt-1 text-[12px] text-ink-3">평균 예상가 · 변동률은 지금 가격과 비교한 값</p>

      <p className={cn('mt-3 text-[14px] font-semibold', meta.text)}>{describeChange(period.changePct, period.direction)}</p>

      <div className="mt-3 border-t border-line pt-3">
        {period.factors.length === 0 ? (
          <p className="text-[12.5px] text-ink-3">
            {period.direction === 'flat'
              ? '가격을 크게 움직일 만한 요인이 보이지 않아요.'
              : '최근 가격과 이맘때의 흐름을 바탕으로 예측했어요.'}
          </p>
        ) : (
          <>
            <p className="mb-2 text-[12px] font-semibold text-ink-3">이렇게 본 이유</p>
            <ul className="flex flex-wrap gap-1.5">
              {period.factors.map((factor) => {
                const factorMeta = DIRECTION_META[factor.direction];
                const FactorIcon = factorMeta.icon;
                return (
                  <li
                    key={factor.label}
                    title={`${factor.label} — ${describeFactor(factor)}`}
                    className={cn(
                      'inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[12px] font-semibold',
                      factorMeta.soft,
                      factorMeta.text,
                    )}
                  >
                    <FactorIcon size={11} weight="bold" aria-hidden="true" />
                    {factor.friendly}
                    <span className="sr-only">{describeFactor(factor)}</span>
                  </li>
                );
              })}
            </ul>
            <p className="mt-2 text-[11.5px] text-ink-decor">
              ▲ 가격을 올리는 쪽 · ▼ 내리는 쪽. 앞에 있을수록 영향이 커요.
            </p>
          </>
        )}
      </div>
    </div>
  );
}
