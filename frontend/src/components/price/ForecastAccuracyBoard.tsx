import { Link } from 'react-router-dom';
import type { PriceItem } from '../../types';
import {
  ACCURACY_THRESHOLD,
  TIER_META,
  TIER_RANGE_TEXT,
  tierOf,
  type AccuracyTier,
} from '../../lib/accuracyTier';
import { cn } from '../../lib/cn';

interface AccuracyRowData {
  itemId: string;
  name: string;
  accuracy: number;
  tier: AccuracyTier;
}

/**
 * 품목별 예측 정확도 순위 — 가격정보 페이지 맨 아래.
 *
 * 값은 가격 목록이 이미 받아 온 /forecast 의 정확도(AI 품목별 `100 - 검증 WAPE`)다.
 * 정확도가 아직 없는 품목(예측 없음 · 재학습 전 모델)은 순위에 넣지 않고 개수만 밝힌다.
 *
 * 막대가 길수록 예측이 잘 맞은 품목이다. 등급은 색으로만 구분하지 않고 막대
 * 오른쪽에 등급 이름을 함께 적는다 (컬러 시스템 규칙: 색각이상·흑백 인쇄 대비).
 *
 * 축이 0% 가 아니라 AXIS_FLOOR 에서 시작한다 — 값이 전부 86~100% 사이라
 * 0 부터 그리면 막대 길이가 다 똑같아 보여서 순위를 읽을 수 없기 때문이다.
 * 대신 등급 경계(90%·95%)에 점선을 세워 어디서 등급이 갈리는지 눈으로 확인할
 * 수 있게 한다.
 *
 * 축 범위는 70~100% — 가운데가 85% 다. 꼴등(86.9%)도 절반을 넘겨 그려져
 * 막대가 왼쪽으로 몰려 보이지 않는다.
 */
const AXIS_FLOOR = 70;

/** 값(%) → 막대 폭(%) */
function toWidth(accuracy: number): number {
  return Math.max(0, Math.min(100, ((accuracy - AXIS_FLOOR) / (100 - AXIS_FLOOR)) * 100));
}

export default function ForecastAccuracyBoard({ items }: { items: PriceItem[] }) {
  // 36종을 한 번에 다 보여준다 — 접었다 펴는 목록은 품목을 눌러 상세로 갔다가
  // 돌아올 때 목록이 다시 접혀, 보고 있던 스크롤 위치를 되돌릴 수 없다.
  const rows: AccuracyRowData[] = items
    .filter((item) => item.accuracy)
    .map((item) => ({
      itemId: item.itemId,
      name: item.name,
      accuracy: item.accuracy!.percent,
      tier: tierOf(item.accuracy!.percent),
    }))
    .sort((a, b) => b.accuracy - a.accuracy);
  const pending = items.length - rows.length;
  const trainingEnd = latestTrainingEnd(items);
  const isMock = items.some((item) => item.accuracy?.modelVersion === 'mock');

  if (items.length === 0) return null;

  return (
    <section className="mt-14">
      <div className="mb-1.5">
        <h2 className="flex items-center gap-2.5 text-[19px] font-bold">
          <span aria-hidden="true" className="h-5 w-[5px] shrink-0 rounded-sm bg-brand" />
          품목별 예측 정확도 순위
        </h2>
      </div>
      <p className="mb-4 pl-3.5 text-[13.5px] text-ink-3">
        막대가 길수록 예측이 잘 맞은 품목입니다.{' '}
        {(['high', 'mid', 'low'] as const).map((tier, i) => (
          <span key={tier} className="whitespace-nowrap">
            {i > 0 && ', '}
            <span
              aria-hidden="true"
              className={cn('mr-1 inline-block size-2 rounded-full align-middle', TIER_META[tier].dot)}
            />
            {tier === 'low'
              ? '낮음 — 날씨·환율 보정을 적용합니다'
              : TIER_META[tier].label}
          </span>
        ))}
        .
      </p>

      <div className="rounded-2xl border border-line bg-surface px-4 py-3 shadow-card sm:px-5 sm:py-4">
        {rows.length > 0 ? (
          <ol>
            {rows.map((row, i) => (
              <AccuracyRow key={row.itemId} row={row} rank={i + 1} />
            ))}
          </ol>
        ) : (
          <p className="py-6 text-center text-[13.5px] text-ink-3">예측 정확도를 산정 중입니다.</p>
        )}
      </div>

      <p className="mt-2 text-[12px] text-ink-decor">
        {/* 정확도가 무엇인지 밝힌다 — 신뢰확률로 읽히면 안 되는 수치다(output.md). */}
        {isMock
          ? '백엔드 연결 전 개발용 목업 값입니다.'
          : [
              '예측 정확도 = 100 − 평균 오차율. 모델을 학습할 때 검증한 결과예요',
              TIER_RANGE_TEXT,
              trainingEnd ? `학습 데이터 ${trainingEnd.replaceAll('-', '.')}까지` : null,
              pending > 0 ? `산정 중 ${pending}개 품목 제외` : null,
            ]
              .filter(Boolean)
              .join(' · ')}
      </p>
    </section>
  );
}

/** 품목마다 모델이 같으면 학습 종료일도 같다. 섞여 있으면 가장 최근 것을 쓴다. */
function latestTrainingEnd(items: PriceItem[]): string | null {
  return (
    items
      .map((item) => item.accuracy?.trainingDataEndDate)
      .filter((date): date is string => !!date)
      .sort()
      .at(-1) ?? null
  );
}

function AccuracyRow({ row, rank }: { row: AccuracyRowData; rank: number }) {
  const meta = TIER_META[row.tier];

  return (
    <li className="grid grid-cols-[20px_84px_1fr_auto] items-center gap-x-2 border-b border-line py-[7px] last:border-0 sm:grid-cols-[24px_104px_1fr_auto] sm:gap-x-3">
      <span className="tnum text-right text-[12px] text-ink-decor">{rank}</span>

      <Link
        to={`/prices/${row.itemId}`}
        className="truncate text-[13px] font-semibold text-ink transition-colors hover:text-brand"
        title={row.name}
      >
        {row.name}
      </Link>

      {/* 막대 트랙 — 등급 경계에 점선을 세워 색과 별개로 위치를 읽을 수 있게 한다 */}
      <div className="relative h-[18px] overflow-hidden rounded-[4px] bg-surface-2">
        {(['mid', 'high'] as const).map((tier) => (
          <span
            key={tier}
            aria-hidden="true"
            className="absolute inset-y-0 w-0 border-l border-dashed border-line-strong"
            style={{ left: `${toWidth(ACCURACY_THRESHOLD[tier])}%` }}
          />
        ))}
        <span
          className={cn('absolute inset-y-0 left-0 rounded-r-[4px]', meta.bar)}
          style={{ width: `${toWidth(row.accuracy)}%` }}
        />
      </div>

      <span className="flex items-baseline justify-end gap-1.5 whitespace-nowrap">
        <span className="tnum font-display text-[13px] font-bold">
          {row.accuracy.toFixed(1)}%
        </span>
        <span className={cn('w-[62px] text-[11.5px] font-semibold', meta.text)}>{meta.label}</span>
      </span>
    </li>
  );
}
