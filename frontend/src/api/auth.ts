import type { User } from '../types';
import { request } from './client';
import { normalizeAuthProvider } from '../lib/authProvider';

interface LoginResponse {
  accessToken: string;
  user: User;
}

interface PasswordResetResponse {
  resetToken: string;
  message: string;
}

interface EmailVerificationResponse {
  message: string;
  retryAfterSeconds: number;
}

interface EmailVerificationConfirmResponse {
  message: string;
  verificationToken: string;
}

/**
 * 목업 데모 계정 — 로그인 페이지·README 가 안내하는 그 계정이다.
 * 좋아요·관심 품목처럼 로그인이 필요한 화면을 백엔드 없이도 확인할 수 있게,
 * 로그인 API 가 실패했을 때 이 계정만 목업 사용자로 통과시킨다
 * (가격 데이터가 목업으로 떨어지는 것과 같은 방식 — api/prices.ts 참고).
 *
 * 백엔드가 떠 있으면 실제 로그인 응답이 그대로 쓰인다.
 * TODO: 서버에 데모 계정 시드가 생기면 이 폴백을 제거한다.
 */
export const DEMO_ACCOUNT = {
  id: 'demo@example.invalid',
  password: 'nongdam123',
  user: {
    id: 'demo-user',
    nickname: '데모 사용자',
    email: 'demo@example.invalid',
    provider: 'local',
  } as User,
};

/**
 * 서버가 아는 "지금 로그인한 회원" — GET /v1/me (MemberResponse).
 *
 * 소셜 로그인 콜백은 URL 파라미터로 id · nickname · provider 만 넘겨주고, 그 provider 는
 * DB 값이 아니라 **방금 누른 버튼**이다. 이메일이 같은 기존 계정으로 들어간 경우 DB 의
 * provider 는 local 인데 화면은 kakao 로 알고, role · memberId 는 아예 비어 관리자 메뉴와
 * "내 글" 판정이 빠진다. 콜백 직후 이 API 로 실제 값을 받아 덮어쓴다.
 */
export async function fetchMe(): Promise<User> {
  const me = await request<{
    id: string;
    memberId?: number;
    nickname: string;
    avatarUrl?: string | null;
    provider?: string | null;
    role?: User['role'];
  }>('/v1/me');
  return {
    id: me.id,
    memberId: me.memberId,
    nickname: me.nickname,
    avatarUrl: me.avatarUrl ?? undefined,
    email: me.id,
    provider: normalizeAuthProvider(me.provider),
    role: me.role,
  };
}

export async function login(email: string, password: string): Promise<LoginResponse> {
  try {
    return await request<LoginResponse>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    });
  } catch (err) {
    if (email === DEMO_ACCOUNT.id && password === DEMO_ACCOUNT.password) {
      console.warn('[auth] 백엔드 응답에 실패해 목업 데모 계정으로 로그인합니다.', err);
      return { accessToken: 'demo-access-token', user: DEMO_ACCOUNT.user };
    }
    throw err;
  }
}

export async function signup(
  email: string,
  password: string,
  nickname: string,
  emailVerificationToken: string,
): Promise<LoginResponse> {
  return request<LoginResponse>('/auth/signup', {
    method: 'POST',
    body: JSON.stringify({ email, password, nickname, emailVerificationToken }),
  });
}

export async function sendEmailVerification(email: string): Promise<EmailVerificationResponse> {
  return request<EmailVerificationResponse>('/auth/email-verification/send', {
    method: 'POST',
    body: JSON.stringify({ email }),
  });
}

export async function confirmEmailVerification(
  email: string,
  code: string,
): Promise<EmailVerificationConfirmResponse> {
  return request<EmailVerificationConfirmResponse>('/auth/email-verification/confirm', {
    method: 'POST',
    body: JSON.stringify({ email, code }),
  });
}

export async function requestPasswordReset(email: string): Promise<PasswordResetResponse> {
  return request<PasswordResetResponse>('/auth/password-reset', {
    method: 'POST',
    body: JSON.stringify({ email }),
  });
}

export async function confirmPasswordReset(token: string, newPassword: string): Promise<void> {
  await request('/auth/password-reset/confirm', {
    method: 'POST',
    body: JSON.stringify({ token, newPassword }),
  });
}

export function loginWithKakao(): void {
  // 백엔드의 카카오 OAuth2 진입점으로 리다이렉트
  window.location.href = '/api/auth/oauth2/kakao';
}

export function loginWithGoogle(): void {
  // 백엔드의 구글 OAuth2 진입점으로 리다이렉트
  window.location.href = '/api/auth/oauth2/google';
}
