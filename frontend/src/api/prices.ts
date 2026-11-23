import type { ForecastAccuracyInfo, PriceItem, PricePoint, PriceSignal } from '../types';
import { request } from './client';
import { MOCK_PRICES } from '../data/mockPrices';
import { inferProduceCategory } from '../lib/produceCategory';
import { findCatalogEntry } from '../lib/produceCatalog';
import { describeForecast } from '../lib/priceSeries';
import { confidenceOf } from '../lib/accuracyTier';

/**
 * 가격·예측 조회.
 *
 * 예측값은 AI 파이프라인이 만들어 백엔드 `/forecast` 로 내려준다. 예전에는 이
 * 모듈이 최근 가격의 기울기를 그대로 늘린 값을 "예측"이라 부르고 신뢰도까지
 * '낮음'으로 박아 두었는데, 그러면 CatBoost 예측이 DB 까지 와도 화면에는
 * 영원히 닿지 않는다. 지금은 실제 예측을 그대로 보여준다.
 */

/**
 * 파이프라인이 넣는 가격의 지역명.
 *
 * 주산지 생산량으로 가중평균한 전국 대표값이라 특정 도시 가격이 아니다
 * (docs/price/PRICE_DATA_CONTRACT.md). 백엔드 기본값과 같은 값을 쓴다.
 */
const REGION_NAME = '전국';

interface ProductResponse {
  productId: number;
  productCode: string;
  name: string;
  unit: string;
  grade: string | null;
}

interface PriceResponse {
  priceId: number;
  productId: number;
  productName: string;
  marketType: 'WHOLESALE' | 'RETAIL';
  regionName: string;
  priceDate: string;
  price: number;
  unit: string;
  grade: string | null;
  sourceName: string;
}

interface ForecastPointResponse {
  date: string;
  price: number;
  forecast: boolean;
}

interface ForecastResponse {
  productId: number;
  productName: string;
  todayPrice: number | null;
  yesterdayPrice: number | null;
  changePct: number | null;
  signal: string | null;
  minPriceDate: string | null;
  minPrice: number | null;
  maxPriceDate: string | null;
  maxPrice: number | null;
  reason: string | null;
  /** 예측 정확도(%) = max(0, 100 - 검증 WAPE). 신뢰확률이 아니다. 재학습 전 모델이면 null */
  confidence: number | null;
  modelVersion?: string | null;
  trainingDataStartDate?: string | null;
  trainingDataEndDate?: string | null;
  modelUpdatedAt?: string | null;
  accuracy?: {
    metric: string;
    basis: string;
    validationWapePercent: number | null;
    predictionAccuracyPercent: number | null;
  } | null;
  history: ForecastPointResponse[];
  forecast: ForecastPointResponse[];
}

/**
 * 상품 목록. 품목 사전(PRODUCE_CATALOG)에 있는 것만 통과시킨다.
 *
 * 서비스에서 뺀 품목도 DB 상품 행은 레시피 재료로 남아 있어서 이 API 로 계속 내려온다.
 * 사전을 기준으로 거르지 않으면 가격·예측이 없는 품목이 0원 카드로 뜬다.
 */
async function getProducts(): Promise<ProductResponse[]> {
  const products = await request<ProductResponse[]>('/v1/products');
  return products.filter((product) => findCatalogEntry(product.productCode));
}

async function getProductPrices(productId: number): Promise<PriceResponse[]> {
  return request<PriceResponse[]>(
    `/v1/products/${productId}/prices?regionName=${encodeURIComponent(REGION_NAME)}&marketType=RETAIL`,
  );
}

/** 예측이 아직 없는 품목은 404 로 온다. 그때는 가격만 보여준다. */
async function getForecast(productId: number): Promise<ForecastResponse | null> {
  try {
    return await request<ForecastResponse>(
      `/v1/products/${productId}/forecast?regionName=${encodeURIComponent(REGION_NAME)}&marketType=RETAIL`,
    );
  } catch {
    return null;
  }
}

/**
 * 상승·하락 탭과 배지는 **전일 대비** 실제 등락으로 가른다.
 *
 * 예전에는 AI 예측 신호(7일 후 예상가가 최근가보다 ±2% 넘게 움직이는가)를 먼저 썼는데,
 * 그러면 "▲ 상승" 배지 옆에 "전일 대비 -0.1% 하락" 이 함께 뜨는 카드가 생겼다(피망: 오늘
 * 32,010원 · 어제 32,030원인데 7일 후 33,244원 예측이라 상승 탭). 앞으로의 방향은 카드의
 * 예측 문구("7일 후 33,244원으로 상승 예상")가 따로 말하므로, 신호는 오늘 가격만 본다.
 * 변동이 0 이면 상승 쪽에 둔다(화면에 보합 구간이 없다).
 */
function toSignal(changePct: number): PriceSignal {
  return changePct >= 0 ? 'up' : 'down';
}

/**
 * 예측 정확도 — 백엔드 /forecast 가 AI 산출값(품목별 `100 - 검증 WAPE`)을 그대로 준다.
 * 값이 없으면(예측 없음 · 재학습 전 모델) null 로 두고 화면이 "산정 중" 으로 보인다.
 * 예전처럼 없는 값을 '낮음' 으로 채우면 정확도를 모르는 품목이 못 맞히는 품목처럼 보인다.
 */
function toAccuracy(forecast: ForecastResponse | null): ForecastAccuracyInfo | null {
  const percent = forecast?.accuracy?.predictionAccuracyPercent ?? forecast?.confidence;
  if (percent == null) return null;
  const wape = forecast?.accuracy?.validationWapePercent;
  return {
    percent: Number(percent),
    wapePercent: wape == null ? null : Number(wape),
    trainingDataEndDate: forecast?.trainingDataEndDate ?? null,
    modelVersion: forecast?.modelVersion ?? null,
  };
}

function toPoints(points: ForecastPointResponse[]): PricePoint[] {
  return points.map((point) => ({
    date: point.date,
    price: Number(point.price),
    forecast: point.forecast,
  }));
}

function buildItem(
  product: ProductResponse,
  prices: PriceResponse[],
  forecast: ForecastResponse | null,
): PriceItem {
  // 서버 정렬을 믿지 않고 날짜 오름차순으로 다시 세운다 — 그래프 X축이 시간순이어야 한다.
  const sorted = [...prices].sort((a, b) => a.priceDate.localeCompare(b.priceDate));
  // 과거 구간은 예측 API 가 주는 것을 먼저 쓰고, 예측이 없는 품목만 가격 API 로 채운다.
  const historyPoints = forecast?.history?.length
    ? toPoints(forecast.history)
    : sorted.map((price) => ({
        date: price.priceDate,
        price: Number(price.price),
        forecast: false,
      }));

  const history = historyPoints.map((point) => point.price);
  const historyDates = historyPoints.map((point) => point.date);
  const latestPrice = history.at(-1) ?? 0;
  const currentPrice = forecast?.todayPrice != null ? Number(forecast.todayPrice) : latestPrice;

  const previousPrice =
    forecast?.yesterdayPrice != null ? Number(forecast.yesterdayPrice) : history.at(-2) ?? currentPrice;
  const changePct =
    forecast?.changePct != null
      ? Number(Number(forecast.changePct).toFixed(1))
      : previousPrice === 0
        ? 0
        : Number((((currentPrice - previousPrice) / previousPrice) * 100).toFixed(1));

  const forecastPoints = toPoints(forecast?.forecast ?? []);
  const forecastPrice = forecastPoints.at(-1)?.price ?? currentPrice;
  const accuracy = toAccuracy(forecast);

  return {
    itemId: product.productCode,
    name: product.name,
    // 가격은 전부 1kg 기준이다(V7 마이그레이션이 강제). `product.unit`(1포기 · 10개 …)은 KAMIS
    // 조사 단위를 옮긴 참고 라벨이지 가격 기준이 아니므로 여기 넣지 않는다 — 넣으면 배추
    // 2,830원/kg 이 "2,830원/포기" 로 보인다. 포기·개 환산은 lib/priceUnit 의 기준표가 맡는다.
    unit: `1kg · ${product.grade ?? '등급 정보 없음'}`,
    price: currentPrice,
    changePct,
    signal: toSignal(changePct),
    category: inferProduceCategory(product.productCode),
    // TODO: 실제 조회수 집계 API 가 생기면 교체한다. 그 전까지는 정렬 기준으로만 쓰고 0 고정.
    views: 0,
    forecast: forecastPoints.length
      ? describeForecast(forecastPoints.length, currentPrice, forecastPrice)
      : '예측 데이터를 준비하고 있습니다.',
    reason:
      forecast?.reason ??
      (forecastPoints.length
        ? '예측 근거를 준비하고 있습니다.'
        : '현재 가격 이력을 기준으로 표시하고 있습니다. 예측 데이터는 준비 중입니다.'),
    confidence: confidenceOf(accuracy?.percent),
    accuracy,
    history,
    historyDates,
    forecastPrice,
    forecastPoints,
  };
}

async function loadItem(product: ProductResponse): Promise<PriceItem> {
  const [prices, forecast] = await Promise.all([
    getProductPrices(product.productId),
    getForecast(product.productId),
  ]);
  return buildItem(product, prices, forecast);
}

/**
 * 백엔드 호출이 실패하면 개발 중에는 목업으로 대체해 화면을 계속 볼 수 있게 한다.
 * 운영에서는 대체하지 않는다 — 서버가 죽었을 때 사용자에게 지어낸 가격을
 * 진짜처럼 보여주는 것이 빈 화면보다 나쁘다.
 */
function fallback<T>(error: unknown, value: T): T {
  if (!import.meta.env.DEV) throw error;
  console.warn('[prices] 백엔드 응답에 실패해 목업 데이터로 표시합니다.', error);
  return value;
}

export async function fetchPrices(): Promise<PriceItem[]> {
  try {
    const products = await getProducts();
    return await Promise.all(products.map(loadItem));
  } catch (err) {
    return fallback(err, MOCK_PRICES);
  }
}

export async function fetchPriceDetail(itemId: string): Promise<PriceItem> {
  try {
    const product = (await getProducts()).find((item) => item.productCode === itemId);
    if (!product) throw new Error('해당 품목을 찾을 수 없습니다.');
    return await loadItem(product);
  } catch (err) {
    const mock = MOCK_PRICES.find((p) => p.itemId === itemId);
    if (!mock) throw err;
    return fallback(err, mock);
  }
}
