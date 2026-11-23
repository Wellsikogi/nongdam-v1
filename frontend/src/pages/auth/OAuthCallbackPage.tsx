import { useEffect } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import { fetchMe } from '../../api/auth';
import { normalizeAuthProvider } from '../../lib/authProvider';
import { LogoWordmark } from '../../components/Logo';

/**
 * 소셜 로그인 콜백 처리 페이지
 * - 백엔드에서 리다이렉트 시 토큰을 URL 파라미터로 전달함
 *   (?token=xxx&id=yyy&nickname=zzz&provider=kakao|google)
 * - 에러 발생 시 (?error=cancel) 에러를 달고 로그인 페이지로 이동
 *
 * URL 의 provider 는 "방금 누른 버튼" 이지 계정의 실제 연동 상태가 아니고, role · memberId 는
 * 아예 오지 않는다. 그래서 토큰을 저장한 직후 GET /v1/me 로 서버가 아는 값을 받아 덮어쓴다
 * (QA: 소셜 연동 작동 여부를 화면에 표시). /me 가 실패해도 로그인 자체는 유지한다 —
 * 마이페이지가 "확인 중" 으로 안내하고, 다음 요청에서 다시 받으면 된다.
 */
export default function OAuthCallbackPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { setAuthData, updateUser } = useAuth();

  useEffect(() => {
    const error = searchParams.get('error');
    if (error) {
      navigate(`/login?error=${error}`, { replace: true });
      return;
    }

    const token = searchParams.get('token');
    const id = searchParams.get('id');
    const nickname = searchParams.get('nickname');

    if (!(token && id && nickname)) {
      navigate('/login?error=invalid_token', { replace: true });
      return;
    }

    const loginMethod = normalizeAuthProvider(searchParams.get('provider'));
    // 먼저 저장해야 아래 /me 요청에 토큰이 실린다(api/client 가 localStorage 에서 읽는다).
    setAuthData({ id, nickname, provider: loginMethod, loginMethod }, token);

    let cancelled = false;
    fetchMe()
      .then((me) => {
        if (!cancelled) updateUser({ ...me, loginMethod });
      })
      .catch((err: unknown) => {
        console.warn('[auth] 소셜 로그인 뒤 회원 정보 조회에 실패했습니다.', err);
      })
      .finally(() => {
        if (!cancelled) navigate('/', { replace: true });
      });
    return () => {
      cancelled = true;
    };
  }, [searchParams, navigate, setAuthData, updateUser]);

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-bg px-6">
      <LogoWordmark height={40} className="mb-6 animate-pulse" />
      <p className="text-ink-2">소셜 로그인 처리 중입니다...</p>
    </div>
  );
}
