import type { ChipTone } from '../components/ui/Chip';
import type { Confidence } from '../types';

/**
 * 예측 정확도 등급 (docs/db/PRODUCT_SCOPE_DECISIONS.md 와 같은 경계)
 *  - 95% 이상 : 높음
 *  - 90~95%   : 보통
 *  - 90% 미만 : 낮음
 * 정확도는 AI 가 품목별로 낸 `100 - 검증 WAPE` 다(catboost_price_forecaster/output.md).
 */
export type AccuracyTier = 'high' | 'mid' | 'low';

export const ACCURACY_THRESHOLD = { high: 95, mid: 90 } as const;

export function tierOf(accuracy: number): AccuracyTier {
  if (accuracy >= ACCURACY_THRESHOLD.high) return 'high';
  if (accuracy >= ACCURACY_THRESHOLD.mid) return 'mid';
  return 'low';
}

const CONFIDENCE_BY_TIER: Record<AccuracyTier, Confidence> = { high: '높음', mid: '중간', low: '낮음' };

/**
 * 등급 경계를 사용자에게 그대로 보여주는 문구.
 * "보통 94.7%" 만 보면 몇 %부터 높음인지 알 수 없어서, 배지 옆에 기준을 같이 놓는다.
 */
export const TIER_RANGE_TEXT = `${ACCURACY_THRESHOLD.high}% 이상 높음 · ${ACCURACY_THRESHOLD.mid}% 이상 보통 · 그 미만 낮음`;

/**
 * 등급이 '낮음'일 때만 붙이는 안내 (QA: "낮은 정확도는 왜 낮은지 알려달라").
 *
 * 특정 품목을 두고 "이 품목은 변동이 크다"고 단정하지 않는다 — 우리가 가진 것은 검증
 * 오차율 하나뿐이다. 오차율과 변동성의 일반적인 관계만 말하고, 그래서 이 숫자를 어떻게
 * 받아들여야 하는지로 끝맺는다.
 */
export const LOW_ACCURACY_NOTE =
  '예측이 빗나간 폭이 큰 편이에요. 가격이 자주 크게 움직이는 품목일수록 이 값이 커집니다. 오르내림 방향만 참고하고 금액은 여유 있게 봐주세요.';

/** 정확도가 아직 없는 품목에 붙이는 안내 — 값이 왜 비어 있는지 밝힌다 */
export const PENDING_ACCURACY_NOTE =
  '아직 검증 결과가 없는 품목이에요. 모델이 다시 학습되면 정확도가 표시됩니다.';

/** 정확도(%) → 등급 이름. 값이 없으면 '산정 중' — 임의의 기본값으로 채우지 않는다. */
export function confidenceOf(accuracy: number | null | undefined): Confidence {
  return accuracy == null ? '산정 중' : CONFIDENCE_BY_TIER[tierOf(accuracy)];
}

/**
 * 예측 정확도 등급의 표기 규칙을 한 곳에 모아둔다.
 *
 * 가격정보 페이지 하단의 정확도 순위 보드와 가격 상세페이지의 "예측 신뢰도" 배지가
 * 같은 등급·같은 색을 쓰게 하려고 분리했다 (두 화면이 같은 품목을 다른 색으로
 * 말하면 안 된다).
 *
 * 색만으로 전달하지 않는다 — 어디서 쓰든 label/short 텍스트를 함께 노출한다.
 */
interface TierMeta {
  /** 정확도 보드용 긴 라벨 */
  label: string;
  /** 배지처럼 좁은 자리용 짧은 라벨 */
  short: string;
  /** 막대 면 */
  bar: string;
  /** 범례 점 */
  dot: string;
  /** 본문 글자색 */
  text: string;
  /** Chip 컴포넌트 톤 */
  chipTone: ChipTone;
}

export const TIER_META: Record<AccuracyTier, TierMeta> = {
  high: {
    label: '정확도 높음',
    short: '높음',
    bar: 'bg-series-1',
    dot: 'bg-series-1',
    text: 'text-stable-ink',
    chipTone: 'stable',
  },
  // 3단계가 그린 → 올리브 → 앰버로 한 방향으로 읽히게 둔다. 정확도가 낮다는 것은
  // "가격이 올랐다"와 다른 얘기라 상승 신호의 빨강(bg-up)은 쓰지 않는다.
  mid: {
    label: '보통',
    short: '보통',
    bar: 'bg-tier-mid',
    dot: 'bg-tier-mid',
    text: 'text-tier-mid-ink',
    chipTone: 'moderate',
  },
  low: {
    label: '낮음',
    short: '낮음',
    bar: 'bg-accent',
    dot: 'bg-accent',
    text: 'text-accent-ink',
    chipTone: 'accent',
  },
};
