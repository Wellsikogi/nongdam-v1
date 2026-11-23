import type { PriceItem } from '../../types';
import { SIGNAL_META, formatChange } from '../../lib/signal';
import {
  FORECAST_DIRECTION_LABEL,
  forecastHorizonAverages,
  forecastOutlook,
  formatWon,
} from '../../lib/priceSeries';
import { cn } from '../../lib/cn';
import { formatPieceEstimate, formatPricePerKg, pieceEstimate } from '../../lib/priceUnit';
import Card from '../ui/Card';
import FavoriteButton from './FavoriteButton';
import PriceBadge from './PriceBadge';
import ProduceIcon from './ProduceIcon';
import Sparkline from './Sparkline';

/**
 * 농산물 가격 카드
 * - 카드 상단에 신호색 띠를 깔고, 배지로 ▲▼ 화살표 + 텍스트를 함께 노출한다.
 *   (색만으로 신호를 전달하지 않는다는 컬러 시스템 규칙)
 * - variant="featured": 딥그린 패널 버전 (벤토 그리드의 대표 타일용).
 *   딥그린 배경 위에서는 up/down 의 -ink 색이 대비 미달일 수 있어 본문은
 *   on-dark 중립색을 쓰고, 신호는 자체 배경을 가진 PriceBadge 로만 전달한다.
 */
function ForecastLine({ item }: { item: PriceItem }) {
  // 예측이 없는 품목은 api/prices 가 만든 안내문("예측 데이터를 준비하고 있습니다.")을 그대로 쓴다
  if (item.forecastPoints.length === 0) return <>{item.forecast}</>;

  const { lead, direction } = forecastOutlook(item.forecastPoints.length, item.price, item.forecastPrice);
  if (direction === 'flat') return <>{lead} 예상</>;
  return (
    <>
      {lead}으로{' '}
      <span className={cn('font-semibold', SIGNAL_META[direction].text)}>
        {FORECAST_DIRECTION_LABEL[direction]}
      </span>{' '}
      예상
    </>
  );
}

/** 근거 문장 대신 단기·중기 평균 예측가만 — 긴 이유는 상세 페이지에서 본다 */
function HorizonList({ item }: { item: PriceItem }) {
  if (item.forecastPoints.length === 0) return null;
  const { short, mid } = forecastHorizonAverages(item.forecastPoints);
  const rows = [
    { label: '단기', value: short },
    { label: '중기', value: mid },
  ].filter((row): row is { label: string; value: number } => row.value != null);

  return (
    <ul className="tnum mt-2 space-y-1 border-t border-line pt-2.5 text-[12.5px] text-ink-2">
      {rows.map((row) => (
        <li key={row.label} className="flex gap-1.5">
          <span aria-hidden="true">•</span>
          <span>
            {row.label} : {formatPricePerKg(row.value)} 예측
          </span>
        </li>
      ))}
    </ul>
  );
}

/**
 * 포기·개 단위로 사는 품목의 "1단위 값" 한 줄 — 원/kg 아래에 작게 붙는다.
 * 기준표(lib/priceUnit)에 없는 품목은 아무것도 그리지 않는다.
 */
function PieceLine({ item, className }: { item: PriceItem; className?: string }) {
  const estimate = pieceEstimate(item.itemId, item.price);
  if (!estimate) return null;
  return (
    <p className={cn('tnum text-[12px]', className)} title={estimate.basis}>
      {formatPieceEstimate(estimate)}
    </p>
  );
}

export default function PriceCard({
  item,
  variant = 'default',
}: {
  item: PriceItem;
  variant?: 'default' | 'featured';
}) {
  const meta = SIGNAL_META[item.signal];

  if (variant === 'featured') {
    return (
      <div className="relative flex h-full flex-col overflow-hidden rounded-xl bg-linear-to-br from-green-700 to-green-900 p-5 text-on-dark shadow-hero">
        <div className="amber-glow pointer-events-none absolute -top-16 -right-14 size-[200px] rounded-full" />
        <div className="relative z-1 flex flex-1 flex-col">
          <span className="mb-3 inline-flex w-fit items-center rounded-full bg-on-dark/12 px-2.5 py-1 text-xs font-semibold text-accent-on-dark">
            오늘의 주목 품목
          </span>
          <div className="flex items-start justify-between gap-2">
            <div className="flex items-center gap-3">
              <ProduceIcon itemId={item.itemId} size={52} />
              <div>
                <div className="font-display text-xl font-bold">{item.name}</div>
                <div className="text-xs text-on-dark-3">{item.unit}</div>
              </div>
            </div>
            <div className="flex items-center gap-1.5">
              <FavoriteButton itemId={item.itemId} name={item.name} size={18} tone="onDark" />
              <PriceBadge signal={item.signal} />
            </div>
          </div>
          <div className="tnum font-display mt-3 text-[32px] font-medium tracking-[-0.02em]">
            {formatWon(item.price)}
            <span className="ml-0.5 text-[15px] font-semibold text-on-dark-2">원/kg</span>
          </div>
          <PieceLine item={item} className="text-on-dark-3" />
          <p className="mt-1 text-[13px] text-on-dark-2">
            전일 대비 {formatChange(item.changePct)} · {item.forecast}
          </p>
          <div className="mt-auto flex items-end justify-between gap-3 pt-4">
            <p className="max-w-[62%] text-[12.5px] leading-relaxed text-on-dark-3">
              {item.reason}
            </p>
            <Sparkline values={item.history} width={100} height={36} />
          </div>
        </div>
      </div>
    );
  }

  return (
    <Card interactive className="relative flex h-full flex-col overflow-hidden">
      {/* 신호색 띠 */}
      <span
        aria-hidden="true"
        className={cn('absolute inset-x-0 top-0 h-[3px]', meta.bar)}
      />

      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <ProduceIcon itemId={item.itemId} size={40} />
          <div>
            <div className="font-display text-[17px] font-bold">{item.name}</div>
            <div className="text-xs text-ink-3">{item.unit}</div>
          </div>
        </div>
        <div className="flex items-center gap-1.5">
          <FavoriteButton itemId={item.itemId} name={item.name} size={17} />
          <PriceBadge signal={item.signal} />
        </div>
      </div>

      {/* 가격은 원/kg 로만 적는다 — 옆 단위 라벨(1포기 · 10개)을 가격 단위처럼 붙이면
          kg 값을 포기 값으로 읽는다(lib/priceUnit 참고). 포기·개 값은 아래 줄에서 따로 말한다. */}
      <div className="tnum font-display mt-2 text-2xl font-medium tracking-[-0.02em]">
        {formatWon(item.price)}
        <span className="ml-0.5 text-[14px] font-semibold text-ink-3">원/kg</span>
      </div>
      <PieceLine item={item} className="text-ink-3" />
      <div className={cn('tnum text-[12.5px] font-semibold', meta.text)}>
        전일 대비 {formatChange(item.changePct)}
        {/* 0% 는 상승·하락 어느 쪽도 아니라 단어를 붙이지 않는다 */}
        {item.changePct !== 0 && ` ${SIGNAL_META[item.changePct > 0 ? 'up' : 'down'].label}`}
      </div>

      {/* 예측은 회색으로 두고, 방향 단어에만 상승·하락 색을 칠한다 */}
      <p className="tnum mt-1 text-[12.5px] text-ink-2">
        <ForecastLine item={item} />
      </p>

      <HorizonList item={item} />
    </Card>
  );
}
