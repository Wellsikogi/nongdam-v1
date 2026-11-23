import { formatWon } from './priceSeries';

/**
 * 가격 표기의 단위 규칙 — 서비스의 모든 가격은 **1kg 기준 원화(원/kg)** 다.
 *
 * 데이터 파이프라인이 KAMIS 소매가를 1kg 기준으로 환산해 넣고(docs/price/PRICE_DATA_CONTRACT.md,
 * 백엔드 V7 마이그레이션이 `product_prices.unit = '1kg'` 을 강제한다), 예측값도 같은 기준이다.
 * 반면 `products.unit`(1포기 · 10개 · 1단 …)은 KAMIS 의 조사 단위를 옮겨 둔 **참고 라벨**일 뿐
 * 가격의 기준이 아니다. 예전에는 이 라벨을 가격 옆에 그대로 붙여 배추 2,830원/kg 이
 * "2,830원/포기" 로, 시금치 16,901원/kg 이 "16,901원/단" 으로 보였다(QA 지적 — 가격/단위 표시 1 · 2).
 *
 * 그래서 화면 규칙은 다음과 같다.
 *  - 가격 옆 단위는 항상 `원/kg` (formatPricePerKg). 다른 단위를 붙이지 않는다.
 *  - 포기·개·통 단위로 사는 품목은 **환산 기준표** (PIECE_UNITS) 로 "1포기(약 3kg)면 약 8,490원"
 *    을 함께 보여준다. 기준표는 파이프라인이 kg 환산에 쓴 것과 같은 표
 *    (data-infra/data/mvp/reference/operational_price/price_piece_weight_policy.csv)에서 가져왔다.
 *    표에 없는 품목(시금치 1단 · 버섯 1팩 …)은 근거 없는 무게를 지어내지 않고 원/kg 만 보여준다.
 *  - 기준을 밝히는 안내 문구는 PRICE_BASIS_NOTE 하나만 쓴다 — 페이지마다 다르게 적으면 어긋난다.
 */

/** 2830.14 → "2,830원/kg" */
export function formatPricePerKg(pricePerKg: number): string {
  return `${formatWon(pricePerKg)}원/kg`;
}

/**
 * 품목별 "주로 사는 단위"와 그 무게.
 *
 * grams 는 파이프라인 기준표의 값이다. 품종·계절마다 값이 갈리는 품목(무 · 수박 · 사과 · 배)은
 * 서비스 가격이 품종을 합친 전국 대표값이라 어느 하나를 고를 수 없어 **대표값**을 둔다.
 * 정확한 개체 무게가 아니므로 화면에서는 늘 "약" 을 붙인다(pieceEstimate 의 weightText).
 */
export interface PieceUnit {
  /** 단위 이름 — "포기" · "개" · "통" */
  label: string;
  /** 1단위 무게(g) */
  grams: number;
  /** 화면 툴팁 · 안내에 쓰는 근거 한 줄 */
  basis: string;
}

export const PIECE_UNITS: Readonly<Record<string, PieceUnit>> = {
  cabbage: { label: '포기', grams: 3000, basis: '배추 상품 포기당 2.5~3.5kg(KAMIS 조사 기준) 중간값' },
  greencabbage: { label: '통', grams: 3500, basis: '양배추 상품 통당 3.0~4.0kg(KAMIS 조사 기준) 중간값' },
  radish: { label: '개', grams: 2000, basis: '무 상품 개당 1.3~2.5kg(KAMIS 조사 기준, 품종별)의 대표값' },
  apple: { label: '개', grams: 340, basis: '사과 상품 10kg 상자당 26~33개(KAMIS 조사 기준)로 나눈 대표값' },
  pear: { label: '개', grams: 600, basis: '배 상품 15kg 상자당 21~30개(KAMIS 조사 기준)로 나눈 대표값' },
  watermelon: { label: '통', grams: 8000, basis: '수박 상품 통당 6~10kg(KAMIS 계절별 조사 기준)의 대표값' },
  melon: { label: '개', grams: 1750, basis: '멜론 상품 개당 1.5~2.0kg(KAMIS 계절별 조사 기준) 사이 대표값' },
  cucumber: { label: '개', grams: 215, basis: '다다기오이 상품 개당 200~230g(KAMIS 조사 기준) 중간값' },
  pumpkin: { label: '개', grams: 350, basis: '애호박 상품 개당 약 350g(KAMIS 조사 기준)' },
  zucchini: { label: '개', grams: 425, basis: '쥬키니 상품 개당 400~450g(KAMIS 조사 기준) 중간값' },
  yellowpepper: { label: '개', grams: 180, basis: '파프리카 상품 개당 150~210g(KAMIS 조사 기준) 중간값' },
  broccoli: { label: '개', grams: 300, basis: '브로콜리 L 크기 270~330g(농산물 표준규격) 중간값' },
};

export interface PieceEstimate extends PieceUnit {
  /** 1단위 값(원) = 원/kg × 무게 */
  price: number;
  /** "약 3kg" · "약 340g" */
  weightText: string;
}

/** 1단위 무게를 읽기 좋은 단위로 — 1kg 이상은 kg, 그 아래는 g */
function formatGrams(grams: number): string {
  if (grams >= 1000) {
    const kg = grams / 1000;
    return `${Number.isInteger(kg) ? kg : kg.toFixed(1).replace(/\.0$/, '')}kg`;
  }
  return `${Math.round(grams)}g`;
}

/** 포기·개 단위로 사는 품목이면 "1단위 값"을 계산해 준다. 기준표에 없으면 null */
export function pieceEstimate(itemId: string, pricePerKg: number): PieceEstimate | null {
  const unit = PIECE_UNITS[itemId];
  if (!unit) return null;
  return {
    ...unit,
    price: (pricePerKg * unit.grams) / 1000,
    weightText: `약 ${formatGrams(unit.grams)}`,
  };
}

/** "1포기(약 3kg) 약 8,490원" — 목록 줄처럼 한 줄에 붙일 때 */
export function formatPieceEstimate(estimate: PieceEstimate): string {
  return `1${estimate.label}(${estimate.weightText}) 약 ${formatWon(estimate.price)}원`;
}

/**
 * 가격 기준 안내 — 가격을 보여주는 화면(메인 · 가격정보 · 상세)이 같은 문장을 쓴다.
 * "일주일 기준" 은 QA 요청 문구다: 예측은 앞으로 7일을 한 묶음으로 계산해 반영된다.
 */
export const PRICE_BASIS_NOTE =
  '가격은 KAMIS 소매가를 1kg 기준으로 환산한 값(원/kg)이에요. 포기·개 단위로 사는 품목은 조사 기준 무게로 다시 계산한 값을 함께 보여드려요.';

export const FORECAST_WINDOW_NOTE = '예측은 앞으로 일주일(7일) 단위로 계산해 반영돼요.';
