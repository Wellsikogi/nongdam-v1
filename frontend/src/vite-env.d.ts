/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** 백엔드 API 베이스 URL (미설정 시 /api) */
  readonly VITE_API_BASE_URL?: string;
}
