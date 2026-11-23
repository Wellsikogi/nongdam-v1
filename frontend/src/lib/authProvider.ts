import type { AuthProvider } from '../types';

const PROVIDERS: AuthProvider[] = ['local', 'kakao', 'google'];

/**
 * 서버가 준 로그인 수단 문자열을 프론트 타입으로 좁힌다.
 *
 * BE 는 소문자로 정규화해서 보내주기로 했지만(MemberResponse.provider), 이 값이
 * 이메일·비밀번호 변경 가능 여부를 가르기 때문에 프론트에서도 한 번 더 확인한다.
 * 모르는 값이 오면 잠그는 쪽이 아니라 'local' 로 떨어뜨린다 — 자체 가입 회원이
 * 소셜 계정으로 오인되어 비밀번호를 못 바꾸게 되는 편이 더 큰 문제이기 때문이다.
 */
export function normalizeAuthProvider(raw: string | null | undefined): AuthProvider {
  const value = raw?.trim().toLowerCase();
  return PROVIDERS.find((provider) => provider === value) ?? 'local';
}
