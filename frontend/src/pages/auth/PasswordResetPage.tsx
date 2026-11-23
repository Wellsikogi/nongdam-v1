import { useState, type FormEvent, useEffect } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import Logo from '../../components/Logo';
import Button from '../../components/ui/Button';
import Field from '../../components/ui/Field';
import { PageHead } from '../../components/ui/Section';
import * as authApi from '../../api/auth';
import { PASSWORD_MAX_LENGTH, PASSWORD_RULE_MESSAGE, isValidPassword } from '../../lib/account';

export default function PasswordResetPage() {
  const [searchParams] = useSearchParams();
  const tokenParam = searchParams.get('token');

  // step: 1(이메일 입력), 2(메일 발송 완료), 3(새 비밀번호 입력), 4(변경 완료)
  const [step, setStep] = useState<1 | 2 | 3 | 4>(tokenParam ? 3 : 1);
  const [email, setEmail] = useState('');
  const [token, setToken] = useState(tokenParam || '');
  const [newPassword, setNewPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (tokenParam) {
      setToken(tokenParam);
      setStep(3);
    }
  }, [tokenParam]);

  const handleRequestToken = async (e: FormEvent) => {
    e.preventDefault();
    if (!email) return setError('이메일을 입력해주세요.');
    setLoading(true);
    setError('');
    try {
      await authApi.requestPasswordReset(email);
      setStep(2); // 발송 완료 화면으로 전환
    } catch (err) {
      setError(err instanceof Error ? err.message : '요청 실패');
    } finally {
      setLoading(false);
    }
  };

  const handleResetPassword = async (e: FormEvent) => {
    e.preventDefault();
    if (!isValidPassword(newPassword)) return setError(PASSWORD_RULE_MESSAGE);
    setLoading(true);
    setError('');
    try {
      await authApi.confirmPasswordReset(token, newPassword);
      setStep(4);
    } catch (err) {
      setError(err instanceof Error ? err.message : '재설정 실패');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="mx-auto max-w-[420px] px-6 py-15">
      <div className="mb-7">
        <Logo height={42} />
      </div>

      {step === 1 && (
        <>
          <PageHead title="비밀번호 찾기" desc="가입하신 이메일 주소를 입력해주세요." />
          <form onSubmit={handleRequestToken} className="mt-8">
            <Field
              id="reset-email"
              label="이메일"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              error={error}
            />
            <Button type="submit" block disabled={loading} className="mt-4">
              {loading ? '요청 중...' : '다음'}
            </Button>
          </form>
        </>
      )}

      {step === 2 && (
        <div className="mt-8 text-center">
          <p className="mb-6 text-lg font-semibold text-ink">이메일 발송 완료</p>
          <p className="mb-6 text-gray-600">입력하신 이메일로 비밀번호 재설정 링크를 보내드렸습니다. 메일함을 확인해주세요.</p>
        </div>
      )}

      {step === 3 && (
        <>
          <PageHead title="새 비밀번호 설정" desc="새로운 비밀번호를 입력해주세요." />
          <form onSubmit={handleResetPassword} className="mt-8">
            <Field
              id="new-password"
              label="새 비밀번호"
              type="password"
              maxLength={PASSWORD_MAX_LENGTH}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              error={error}
            />
            <Button type="submit" block disabled={loading} className="mt-4">
              {loading ? '변경 중...' : '비밀번호 변경'}
            </Button>
          </form>
        </>
      )}

      {step === 4 && (
        <div className="mt-8 text-center">
          <p className="mb-6 text-lg font-semibold text-ink">비밀번호가 성공적으로 변경되었습니다!</p>
          <Link to="/login">
            <Button block>로그인 페이지로 이동</Button>
          </Link>
        </div>
      )}

      {step !== 4 && step !== 2 && (
        <p className="mt-6 text-center text-sm">
          <Link to="/login" className="font-semibold text-brand underline underline-offset-[3px]">
            ← 로그인으로 돌아가기
          </Link>
        </p>
      )}
    </div>
  );
}
