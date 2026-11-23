/**
 * 소셜 로그인 버튼에 올리는 브랜드 심볼.
 *
 * 두 회사 모두 로그인 버튼 규약에서 "심볼 + 정해진 문구 + 정해진 색"을 요구한다
 * (QA: 카카오 · 구글 로그인 버튼 규약에 맞춰 스타일 통일).
 *  - 카카오: 컨테이너 #FEE500, 심볼 검정, 라벨 검정 85%, 문구 "카카오 로그인"
 *    https://developers.kakao.com/docs/latest/ko/kakaologin/design-guide
 *  - 구글: 흰 배경 + #747775 테두리, 라벨 #1F1F1F Roboto Medium, 4색 G 로고,
 *    문구 "Google 계정으로 로그인" (한국어 공식 표기)
 *    https://developers.google.com/identity/branding-guidelines
 *
 * 심볼 색은 규약상 고정값이라 테마 토큰을 쓰지 않는다. 카카오 심볼은 부모 글자색
 * (currentColor)을 따르는데, 버튼의 글자색이 규약 색(검정 85%)이라 결과가 같다.
 */
export function KakaoSymbol({ size = 18, className }: { size?: number; className?: string }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      aria-hidden="true"
      className={className}
      fill="currentColor"
    >
      <path d="M12 3C6.48 3 2 6.4 2 10.6c0 2.7 1.78 5.07 4.47 6.42-.2.72-.72 2.6-.83 3-.13.5.18.5.39.36.16-.1 2.56-1.73 3.6-192.0.2.1 1.55.17 2.37.17 5.52 0 10-3.4 10-7.52S17.52 3 12 3Z" />
    </svg>
  );
}

export function GoogleLogo({ size = 18, className }: { size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" aria-hidden="true" className={className}>
      <path
        fill="#EA4335"
        d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"
      />
      <path
        fill="#4285F4"
        d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"
      />
      <path
        fill="#FBBC05"
        d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"
      />
      <path
        fill="#34A853"
        d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"
      />
    </svg>
  );
}
