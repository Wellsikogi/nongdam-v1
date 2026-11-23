/**
 * 공통 API 클라이언트
 * - 백엔드(Spring Boot) 준비 전까지는 각 api 모듈이 mock 데이터를 반환한다.
 * - 연동 시: .env 에 VITE_API_BASE_URL 을 넣고 request() 를 사용하면 된다.
 */
const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? '/api';

interface ErrorBody {
  message?: string;
}

/**
 * 상태 코드를 들고 다니는 오류. 신고 기능처럼 **같은 실패라도 코드에 따라 화면이
 * 갈리는** 경우가 있어서 도입했다 — 블라인드 글 상세는 403(안내 화면), 중복 신고는
 * 409(모달 안 문구)로 나뉜다. 기존 호출부는 `err instanceof Error` 로 받고 있는데
 * Error 를 상속하므로 그대로 동작한다.
 */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

/** 특정 상태 코드인지 — `catch` 블록에서 좁혀 쓸 때 */
export const isApiError = (err: unknown, status?: number): err is ApiError =>
  err instanceof ApiError && (status === undefined || err.status === status);

export async function request<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const token = localStorage.getItem('nongdam.token');
  const headers = new Headers(options.headers);
  if (options.body instanceof FormData) {
    // 브라우저가 multipart boundary를 직접 붙이도록 Content-Type을 지정하지 않는다.
    headers.delete('Content-Type');
  } else if (!headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  if (token) headers.set('Authorization', `Bearer ${token}`);

  const res = await fetch(`${BASE_URL}${path}`, {
    credentials: 'include',
    ...options,
    headers,
  });

  if (!res.ok) {
    const body = (await res.json().catch(() => ({}))) as ErrorBody;
    throw new ApiError(body.message ?? `요청 실패 (${res.status})`, res.status);
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

/** mock 응답의 네트워크 지연 흉내 */
export const delay = (ms: number): Promise<void> =>
  new Promise((resolve) => setTimeout(resolve, ms));
