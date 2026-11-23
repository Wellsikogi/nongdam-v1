import type { PriceSignal } from '../types';

/**
 * 가격 신호별 표기 규칙을 한 곳에 모아둔다.
 *
 * 컬러 시스템 규칙: 가격 신호는 색만으로 전달하지 않는다.
 * 아이콘(▲▼●!) + 라벨 텍스트를 항상 함께 노출한다.
 * (색각이상 사용자와 흑백 인쇄를 위한 필수 조건)
 */
interface SignalMeta {
  icon: string;
  label: string;
  /** 배지 — 연한 배경 + 글자색 */
  badge: string;
  /** 본문 글자색 */
  text: string;
  /** 면(카드 상단 띠·막대 등) */
  bar: string;
}

export const SIGNAL_META: Record<PriceSignal, SignalMeta> = {
  up: {
    icon: '▲',
    label: '상승',
    badge: 'bg-up-soft text-up-ink',
    text: 'text-up-ink',
    bar: 'bg-up',
  },
  down: {
    icon: '▼',
    label: '하락',
    badge: 'bg-down-soft text-down-ink',
    text: 'text-down-ink',
    bar: 'bg-down',
  },
};

/** 변동률을 부호 포함 문자열로 (예: +8.4 / -12.1) */
export function formatChange(pct: number): string {
  return `${pct > 0 ? '+' : ''}${pct}%`;
}
