import { useState, useEffect, type FormEvent } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { LogoMark, LogoWordmark } from '../../components/Logo';
import Button from '../../components/ui/Button';
import Field, { FieldError } from '../../components/ui/Field';
import { useAuth } from '../../context/AuthContext';
import { DEMO_ACCOUNT, loginWithKakao, loginWithGoogle } from '../../api/auth';
import { GoogleLogo, KakaoSymbol } from '../../components/common/SocialLogos';

/**
 * 로그인 페이지 — 화면 설계서 No.1 ~ No.10 반영
 *  1. 로고: 클릭 시 메인(Home) 이동
 *  2. 아이디 입력란: 이메일/아이디, placeholder, 미입력 시 로그인 제한
 *  3. 비밀번호 입력란: ●●● 마스킹, 보기/숨기기, 미입력 시 로그인 제한
 *  4. 로그인 버튼: 검증 → 성공 시 메인 이동, 실패 시 오류 메시지
 *  5. 오류 메시지: 입력창 하단 빨간색 안내 문구
 *  6. 비밀번호 보기 버튼: Eye 아이콘 토글
 *  7. 카카오 로그인 (준비 중)
 *  8. 구글 로그인 (준비 중)
 *  9. 회원가입 링크 → /signup
 * 10. 비밀번호 찾기 링크 → /password-reset
 */
interface LoginErrors {
  id: string;
  password: string;
  form: string;
}

const EMPTY_ERRORS: LoginErrors = { id: '', password: '', form: '' };

const HIGHLIGHTS = [
  '단기 예상 가격과 상승 · 하락 전망',
  '가격이 변하는 이유와 예측 정확도',
  '관심 농산물 가격 알림',
  '숏폼 레시피와 커뮤니티',
];

export default function LoginPage() {
  const navigate = useNavigate();
  const { login } = useAuth();
  const [searchParams] = useSearchParams();

  const [id, setId] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [errors, setErrors] = useState<LoginErrors>(EMPTY_ERRORS);
  const [loading, setLoading] = useState(false);

  // 소셜 로그인 등에서 넘어온 에러 파라미터 처리
  useEffect(() => {
    const errorParam = searchParams.get('error');
    if (errorParam) {
      const msg =
        errorParam === 'cancel'
          ? '소셜 로그인이 취소되었습니다.'
          : errorParam === 'invalid_token'
            ? '로그인 처리에 실패했습니다. 다시 시도해주세요.'
            : errorParam === 'access_denied'
              ? '접근이 거부되었습니다.'
              : errorParam === 'server_error'
                ? '서버 오류로 인해 로그인에 실패했습니다. 잠시 후 다시 시도해주세요.'
                : '소셜 로그인 중 오류가 발생했습니다.';
      setErrors((prev) => ({ ...prev, form: msg }));
    }
  }, [searchParams]);

  const validate = (): boolean => {
    const next: LoginErrors = { ...EMPTY_ERRORS };
    if (!id.trim()) next.id = '아이디를 입력해주세요.';
    if (!password) next.password = '비밀번호를 입력해주세요.';
    setErrors(next);
    return !next.id && !next.password;
  };

  const handleSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!validate() || loading) return;

    setLoading(true);
    try {
      await login(id.trim(), password);
      navigate('/'); // 로그인 성공 → 메인 화면
    } catch (err) {
      const message =
        err instanceof Error ? err.message : '로그인에 실패했습니다.';
      setErrors({ ...EMPTY_ERRORS, form: message });
    } finally {
      setLoading(false);
    }
  };

  /** 데모 계정 로그인 — 입력란을 채워 보여준 뒤 그대로 로그인한다 */
  const handleDemoLogin = async () => {
    if (loading) return;
    setId(DEMO_ACCOUNT.id);
    setPassword(DEMO_ACCOUNT.password);
    setErrors(EMPTY_ERRORS);
    setLoading(true);
    try {
      await login(DEMO_ACCOUNT.id, DEMO_ACCOUNT.password);
      navigate('/');
    } catch (err) {
      const message = err instanceof Error ? err.message : '로그인에 실패했습니다.';
      setErrors({ ...EMPTY_ERRORS, form: message });
    } finally {
      setLoading(false);
    }
  };

  const handleSocial = async (provider: 'kakao' | 'google') => {
    try {
      await (provider === 'kakao' ? loginWithKakao() : loginWithGoogle());
    } catch (err) {
      const message =
        err instanceof Error ? err.message : '소셜 로그인에 실패했습니다.';
      setErrors((prev) => ({ ...prev, form: message }));
    }
  };

  return (
    <div className="relative grid min-h-screen bg-bg lg:grid-cols-[minmax(420px,46%)_1fr]">
      {/* 상단 브랜드 리본 */}
      <div
        aria-hidden="true"
        className="ribbon absolute inset-x-0 top-0 z-2 h-[3px]"
      />

      {/* ---------- 왼쪽: 로그인 폼 ---------- */}
      <div className="flex flex-col px-6 pt-8 pb-10 sm:px-12">
        <div className="my-auto w-full max-w-[400px] self-center">
          {/* No.1 로고 → 메인 이동. 페이지 상단에 별도 로고를 중복으로 두지 않고
              이 헤딩 로고 하나에 링크를 걸어 클릭 시 메인으로 이동하게 한다. */}
          <h1 className="text-ink">
            <Link to="/" aria-label="농담 홈으로 이동" className="inline-flex">
              <LogoWordmark height={60} />
            </Link>
          </h1>
          <p className="mt-4.5 mb-7 border-l-[3px] border-accent pl-3.5 text-[15px] text-ink-2">
            오늘 살까, 기다릴까?
            <br />
            농산물 가격을 미리 알려드려요.
          </p>

          <form onSubmit={handleSubmit} noValidate>
            {/* No.2 아이디 입력란 */}
            <Field
              id="login-id"
              label="아이디"
              type="text"
              placeholder="가입한 이메일 또는 아이디 입력"
              autoComplete="username"
              value={id}
              error={errors.id}
              onChange={(e) => setId(e.target.value)}
            />

            {/* No.3 비밀번호 입력란 + No.6 보기/숨기기 */}
            <Field
              id="login-password"
              label="비밀번호"
              type={showPassword ? 'text' : 'password'}
              placeholder="비밀번호 입력"
              autoComplete="current-password"
              value={password}
              error={errors.password}
              onChange={(e) => setPassword(e.target.value)}
              trailing={
                <button
                  type="button"
                  aria-label={showPassword ? '비밀번호 숨기기' : '비밀번호 보기'}
                  onClick={() => setShowPassword((v) => !v)}
                  className="absolute top-1/2 right-2 flex -translate-y-1/2 rounded-md p-1.5 text-ink-3 hover:bg-brand-soft hover:text-brand"
                >
                  <EyeIcon off={showPassword} />
                </button>
              }
            />

            {/* No.5 로그인 오류 메시지 */}
            {errors.form && (
              <FieldError className="-mt-1 mb-3.5">{errors.form}</FieldError>
            )}

            {/* No.4 로그인 버튼 */}
            <Button type="submit" block disabled={loading}>
              {loading ? '로그인 중…' : '로그인'}
            </Button>
          </form>

          {/* 목업 데모 계정 — 좋아요·관심 품목처럼 로그인이 필요한 화면을 바로
              확인해보기 위한 임시 버튼. 실제 계정 시드가 붙으면 제거한다. */}
          <button
            type="button"
            onClick={handleDemoLogin}
            disabled={loading}
            className="mt-3 w-full cursor-pointer rounded-xl border border-dashed border-line-strong bg-surface px-4 py-2.5 text-[13px] text-ink-2 transition-colors hover:border-brand hover:text-brand disabled:cursor-not-allowed disabled:opacity-60"
          >
            데모 계정으로 둘러보기
          </button>

          <div className="my-6 flex items-center gap-3.5 text-[13px] text-ink-3 before:h-px before:flex-1 before:bg-line after:h-px after:flex-1 after:bg-line">
            <span>또는</span>
          </div>

          {/* No.7 카카오 / No.8 구글 — 두 회사의 로그인 버튼 규약(심볼 · 문구 · 색)을 그대로 따른다.
              문구를 임의로 바꾸지 말 것: 카카오 "카카오 로그인", 구글 "Google 계정으로 로그인". */}
          <div className="flex flex-col gap-2.5">
            <Button variant="kakao" block onClick={() => handleSocial('kakao')}>
              <KakaoSymbol size={18} />
              카카오 로그인
            </Button>
            <Button variant="google" block onClick={() => handleSocial('google')}>
              <GoogleLogo size={18} />
              Google 계정으로 로그인
            </Button>
          </div>

          {/* No.9 회원가입 / No.10 비밀번호 찾기 */}
          <div className="mt-6.5 flex flex-col gap-1.5 text-sm text-ink-2">
            <p>
              계정이 없으신가요?{' '}
              <Link
                to="/signup"
                className="font-semibold text-brand underline underline-offset-[3px] hover:text-accent-ink"
              >
                회원가입하기
              </Link>
            </p>
            <p>
              비밀번호를 잊으셨나요?{' '}
              <Link
                to="/password-reset"
                className="font-semibold text-brand underline underline-offset-[3px] hover:text-accent-ink"
              >
                비밀번호 찾기(재설정)
              </Link>
            </p>
          </div>
        </div>
      </div>

      {/* ---------- 오른쪽: 서비스 이미지 영역 ---------- */}
      <div
        aria-hidden="true"
        className="relative hidden items-center justify-center overflow-hidden bg-linear-to-br from-green-700 to-green-900 p-12 text-on-dark lg:flex"
      >
        <div className="amber-glow pointer-events-none absolute -top-36 -right-30 size-[460px] rounded-full" />

        <div className="relative z-1 flex max-w-[420px] flex-col items-center gap-5.5 text-center">
          <p className="text-[11.5px] font-semibold tracking-[0.14em] text-accent-on-dark uppercase">
            Nongdam price forecast
          </p>
          <LogoMark size={175} tone="onDark" />
          <p className="font-display text-[clamp(20px,2.2vw,27px)] leading-[1.5] font-bold">
            생산지 날씨부터 출하량까지,
            <br />
            데이터로 읽는 장보기 타이밍
          </p>
          <ul className="flex flex-col gap-2.5 border-t border-hairline pt-5 text-left text-[14.5px] text-on-dark-2">
            {HIGHLIGHTS.map((text) => (
              <li key={text} className="flex gap-2.5">
                <span className="pt-2 text-[9px] leading-none text-accent-on-dark">
                  ●
                </span>
                {text}
              </li>
            ))}
          </ul>
        </div>

        {/* TODO: 서비스를 잘 나타내는 일러스트/사진으로 교체 */}
        <LogoMark
          size={320}
          tone="onDark"
          className="pointer-events-none absolute -bottom-20 -left-[70px] opacity-9"
        />
      </div>
    </div>
  );
}

function EyeIcon({ off }: { off: boolean }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path
        d="M2 12s3.5-6.5 10-6.5S22 12 22 12s-3.5 6.5-10 6.5S2 12 2 12Z"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinejoin="round"
      />
      <circle cx="12" cy="12" r="2.7" stroke="currentColor" strokeWidth="1.7" />
      {off && (
        <line
          x1="4"
          y1="20"
          x2="20"
          y2="4"
          stroke="currentColor"
          strokeWidth="1.7"
          strokeLinecap="round"
        />
      )}
    </svg>
  );
}
