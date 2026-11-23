import { useState, type PointerEvent as ReactPointerEvent } from 'react';
import type { PricePoint } from '../../types';
import { formatShortDate, formatWon } from '../../lib/priceSeries';
import { cn } from '../../lib/cn';

/**
 * 실제가(실선) + 예측가(점선) 라인 그래프.
 *
 * points 는 시간순 시계열이고, 각 점의 `forecast` 플래그로 실선/점선이 갈린다.
 * - X축에 날짜를 찍어 "언제"를 읽을 수 있게 한다.
 * - 점 위에 마우스를 올리면 그 날짜의 가격을, 실제값인지 예측값인지와 함께 보여준다.
 * 선 색은 부모의 text 색(currentColor)을 따른다 — 가격 신호 색과 항상 일치시키기 위함.
 */
const AXIS_H = 18; // X축 날짜 라벨이 들어갈 아래 여백
const PAD_Y = 10;
const PAD_X = 6; // 좌우 끝 점의 원이 잘리지 않을 만큼

export default function LineChart({
  points,
  width = 280,
  height = 96,
  showAxis = true,
  unit = '원',
  className,
}: {
  points: PricePoint[];
  width?: number;
  height?: number;
  /** X축 날짜 라벨 표시 (아주 작은 자리에서는 끄고 쓴다) */
  showAxis?: boolean;
  /**
   * 툴팁 · 스크린리더 설명에 붙는 단위. 품목 가격 그래프는 '원/kg', 레시피 재료비 합계
   * 그래프(RecipeCostView)는 '원' — 같은 컴포넌트를 쓰므로 호출하는 쪽이 정한다.
   */
  unit?: string;
  /** CSS로 실제 렌더 크기를 정할 때 씀 (예: "w-full h-auto") — width/height 는 viewBox 좌표. */
  className?: string;
}) {
  const [hovered, setHovered] = useState<number | null>(null);

  if (points.length === 0) return null;

  const plotH = showAxis ? height - AXIS_H : height;
  const prices = points.map((p) => p.price);
  const min = Math.min(...prices);
  const max = Math.max(...prices);
  const span = max - min || 1;
  const stepX = points.length > 1 ? (width - PAD_X * 2) / (points.length - 1) : 0;

  const toX = (i: number) => PAD_X + i * stepX;
  const toY = (v: number) => plotH - PAD_Y - ((v - min) / span) * (plotH - PAD_Y * 2);

  const coords = points.map((p, i) => [toX(i), toY(p.price)] as const);
  const lastActualIndex = points.reduce((last, p, i) => (p.forecast ? last : i), -1);

  /**
   * 예측 구간의 하한 — "앞으로 가장 쌀 때"의 가격.
   *
   * 지난 가격은 일부러 보지 않는다. 이미 지나간 최저가는 지금 살지 기다릴지를 정하는 데
   * 쓸모가 없고, 그걸 섞으면 선이 예측 구간 한참 아래에 깔려 뜻이 흐려진다
   * (감자: 이력 최저 2,794원 vs 예측 최저 2,818원).
   */
  const forecastLow = (() => {
    let lowest: { index: number; price: number } | null = null;
    points.forEach((point, i) => {
      if (!point.forecast) return;
      if (lowest === null || point.price < lowest.price) lowest = { index: i, price: point.price };
    });
    return lowest as { index: number; price: number } | null;
  })();

  const pathFrom = (from: number, to: number) =>
    coords
      .slice(from, to + 1)
      .map(([x, y], i) => `${i === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`)
      .join(' ');

  const actualPath = lastActualIndex >= 0 ? pathFrom(0, lastActualIndex) : '';
  // 점선은 마지막 실제값에서 이어 붙여야 끊긴 것처럼 보이지 않는다.
  const forecastPath =
    lastActualIndex < points.length - 1
      ? pathFrom(Math.max(lastActualIndex, 0), points.length - 1)
      : '';

  /** X축에 찍을 날짜 인덱스 — 폭에 맞춰 개수를 정하고 오늘(마지막 실제값)은 항상 포함한다 */
  const labelIndexes = (() => {
    if (!showAxis || points.length === 0) return [];
    const count = Math.min(points.length, Math.max(2, Math.round(width / 78)));
    const picked = new Set<number>();
    for (let i = 0; i < count; i += 1) {
      picked.add(Math.round((i * (points.length - 1)) / (count - 1)));
    }
    if (lastActualIndex > 0 && lastActualIndex < points.length - 1) picked.add(lastActualIndex);
    return [...picked].sort((a, b) => a - b);
  })();

  const handlePointer = (e: ReactPointerEvent<SVGSVGElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    if (rect.width === 0) return;
    const ratio = (e.clientX - rect.left) / rect.width;
    const x = ratio * width;
    // 픽셀이 아니라 인덱스 거리로 가장 가까운 점을 고른다 (CSS 로 확대돼도 동일하게 동작).
    const index = Math.min(
      points.length - 1,
      Math.max(0, Math.round((x - PAD_X) / (stepX || 1))),
    );
    setHovered(index);
  };

  const active = hovered !== null ? points[hovered] : undefined;
  const activeCoord = hovered !== null ? coords[hovered] : undefined;
  const lastPoint = points[points.length - 1];

  return (
    <div className={cn('relative w-full', className)}>
      <svg
        width={width}
        height={height}
        viewBox={`0 0 ${width} ${height}`}
        className="h-auto w-full touch-pan-y"
        fill="none"
        role="img"
        aria-label={[
          `최근 가격 추이와 ${lastPoint ? formatShortDate(lastPoint.date) : ''} 예상가 ${lastPoint ? formatWon(lastPoint.price) : ''}${unit}`,
          forecastLow
            ? `예측 구간 최저가 ${formatShortDate(points[forecastLow.index]?.date ?? '')} ${formatWon(forecastLow.price)}${unit}`
            : null,
        ]
          .filter(Boolean)
          .join(', ')}
        onPointerMove={handlePointer}
        onPointerDown={handlePointer}
        onPointerLeave={() => setHovered(null)}
      >
        {/* 실제 ↔ 예측 경계선 */}
        {lastActualIndex >= 0 && lastActualIndex < points.length - 1 && (
          <line
            x1={toX(lastActualIndex)}
            y1={0}
            x2={toX(lastActualIndex)}
            y2={plotH}
            stroke="var(--ui-line-strong)"
            strokeWidth="1"
            strokeDasharray="2 4"
          />
        )}

        {/* 예측 구간 하한선 — 예측 구간에만 걸쳐 긋는다. 선 종류를 예측선(1 6)과 다르게
            둬서(3 3) 가격 흐름이 아니라 기준선으로 읽히게 한다. */}
        {forecastLow && (
          <>
            <line
              x1={toX(Math.max(lastActualIndex, 0))}
              y1={toY(forecastLow.price)}
              x2={width - PAD_X}
              y2={toY(forecastLow.price)}
              stroke="var(--ui-line-strong)"
              strokeWidth="1"
              strokeDasharray="3 3"
            />
            {/* 마지막 점은 아래에서 속 빈 점으로 이미 찍히므로 겹쳐 그리지 않는다 */}
            {forecastLow.index !== points.length - 1 && (
              <circle
                cx={toX(forecastLow.index)}
                cy={toY(forecastLow.price)}
                r="3"
                fill="var(--color-bg)"
                stroke="var(--ui-line-strong)"
                strokeWidth="1.5"
              />
            )}
          </>
        )}

        <path
          d={actualPath}
          stroke="currentColor"
          strokeWidth="2.5"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <path
          d={forecastPath}
          stroke="currentColor"
          strokeWidth="2.5"
          strokeLinecap="round"
          strokeDasharray="1 6"
          opacity="0.55"
        />

        {/* 마지막 실제값(꽉 찬 점) / 마지막 예측값(속 빈 점) */}
        {coords[lastActualIndex] && (
          <circle
            cx={coords[lastActualIndex]?.[0]}
            cy={coords[lastActualIndex]?.[1]}
            r="3.5"
            fill="currentColor"
          />
        )}
        {lastActualIndex < points.length - 1 && coords[points.length - 1] && (
          <circle
            cx={coords[points.length - 1]?.[0]}
            cy={coords[points.length - 1]?.[1]}
            r="4"
            fill="var(--color-bg)"
            stroke="currentColor"
            strokeWidth="2.5"
          />
        )}

        {/* 호버 중인 지점 표시 */}
        {activeCoord && (
          <>
            <line
              x1={activeCoord[0]}
              y1={0}
              x2={activeCoord[0]}
              y2={plotH}
              stroke="currentColor"
              strokeWidth="1"
              opacity="0.35"
            />
            <circle
              cx={activeCoord[0]}
              cy={activeCoord[1]}
              r="5"
              fill="var(--color-bg)"
              stroke="currentColor"
              strokeWidth="2.5"
            />
          </>
        )}

        {showAxis &&
          labelIndexes.map((i) => {
            const point = points[i];
            if (!point) return null;
            // 양 끝 라벨은 안쪽으로 붙여야 카드 밖으로 삐져나가지 않는다.
            const anchor = i === 0 ? 'start' : i === points.length - 1 ? 'end' : 'middle';
            return (
              <text
                key={point.date}
                x={toX(i)}
                y={height - 4}
                textAnchor={anchor}
                fill="var(--ui-ink-3)"
                fontSize="10"
                className="tnum"
              >
                {formatShortDate(point.date)}
              </text>
            );
          })}
      </svg>

      {/* 툴팁 — SVG 밖 HTML 로 그려서 폰트·그림자를 카드와 똑같이 쓴다.
          좌표는 % 로 환산해 CSS 확대(h-auto w-full)에도 따라붙는다.
          점이 그래프 위쪽에 있으면 툴팁을 아래로 뒤집어 카드 헤더를 가리지 않게 한다. */}
      {active && activeCoord && (
        <div
          className={cn(
            'pointer-events-none absolute z-10 -translate-x-1/2',
            activeCoord[1] < plotH * 0.42 ? 'pt-2' : '-translate-y-full pb-2',
          )}
          style={{
            left: `${Math.min(88, Math.max(12, (activeCoord[0] / width) * 100))}%`,
            top: `${(activeCoord[1] / height) * 100}%`,
          }}
        >
          <div className="rounded-lg border border-line bg-surface px-2.5 py-1.5 text-center whitespace-nowrap shadow-lift">
            <div className="tnum font-display text-[11px] font-bold text-ink-3">
              {formatShortDate(active.date)}
            </div>
            <div className="tnum font-display text-[13px] font-bold text-ink">
              {active.forecast ? '예상 ' : '실제 '}
              {formatWon(active.price)}
              {unit}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
