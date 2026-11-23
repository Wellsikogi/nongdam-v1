import { useEffect, useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import Logo from '../../components/Logo';
import Button from '../../components/ui/Button';
import Field, { FieldError } from '../../components/ui/Field';
import { PageHead } from '../../components/ui/Section';
import { useAuth } from '../../context/AuthContext';
import { confirmEmailVerification, sendEmailVerification } from '../../api/auth';
import {
  EMAIL_MAX_LENGTH,
  NICKNAME_MAX_LENGTH,
  NICKNAME_PLACEHOLDER,
  PASSWORD_MAX_LENGTH,
  PASSWORD_RULE_MESSAGE,
  isValidPassword,
  normalizeNickname,
  validateNickname,
} from '../../lib/account';

export default function SignupPage() {
  const navigate = useNavigate();
  const { signup } = useAuth();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [passwordConfirm, setPasswordConfirm] = useState('');
  const [nickname, setNickname] = useState('');
  const [emailVerificationCode, setEmailVerificationCode] = useState('');
  const [emailVerificationToken, setEmailVerificationToken] = useState('');
  const [verificationSent, setVerificationSent] = useState(false);
  const [emailVerified, setEmailVerified] = useState(false);
  const [verificationMessage, setVerificationMessage] = useState('');
  const [retryAfterSeconds, setRetryAfterSeconds] = useState(0);
  const [sendingVerification, setSendingVerification] = useState(false);
  const [checkingVerification, setCheckingVerification] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (retryAfterSeconds <= 0) return undefined;
    const timer = window.setInterval(() => {
      setRetryAfterSeconds((previous) => Math.max(0, previous - 1));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [retryAfterSeconds]);

  const handleEmailChange = (value: string) => {
    setEmail(value);
    setEmailVerificationCode('');
    setEmailVerificationToken('');
    setVerificationSent(false);
    setEmailVerified(false);
    setVerificationMessage('');
    setRetryAfterSeconds(0);
  };

  const handleSendVerification = async () => {
    const trimmedEmail = email.trim();
    if (!trimmedEmail || !trimmedEmail.includes('@')) {
      setErrors((previous) => ({ ...previous, email: '유효한 이메일을 입력해주세요.' }));
      return;
    }
    if (sendingVerification || retryAfterSeconds > 0) return;

    setSendingVerification(true);
    try {
      const result = await sendEmailVerification(trimmedEmail);
      setVerificationSent(true);
      setEmailVerified(false);
      setEmailVerificationToken('');
      setEmailVerificationCode('');
      setVerificationMessage(result.message);
      setRetryAfterSeconds(result.retryAfterSeconds);
      setErrors((previous) => {
        const next = { ...previous };
        delete next.email;
        delete next.form;
        return next;
      });
    } catch (err) {
      setErrors((previous) => ({
        ...previous,
        email: err instanceof Error ? err.message : '인증번호 발송에 실패했습니다.',
      }));
    } finally {
      setSendingVerification(false);
    }
  };

  const handleConfirmVerification = async () => {
    const trimmedEmail = email.trim();
    if (!verificationSent) {
      setErrors((previous) => ({
        ...previous,
        emailVerificationCode: '인증번호를 먼저 발송해주세요.',
      }));
      return;
    }
    if (!/^\d{6}$/.test(emailVerificationCode)) {
      setErrors((previous) => ({
        ...previous,
        emailVerificationCode: '인증번호 6자리를 입력해주세요.',
      }));
      return;
    }

    setCheckingVerification(true);
    try {
      const result = await confirmEmailVerification(trimmedEmail, emailVerificationCode);
      setEmailVerificationToken(result.verificationToken);
      setEmailVerified(true);
      setVerificationMessage(result.message);
      setErrors((previous) => {
        const next = { ...previous };
        delete next.emailVerificationCode;
        delete next.form;
        return next;
      });
    } catch (err) {
      setEmailVerified(false);
      setEmailVerificationToken('');
      setErrors((previous) => ({
        ...previous,
        emailVerificationCode: err instanceof Error
          ? err.message
          : '인증번호 확인에 실패했습니다.',
      }));
    } finally {
      setCheckingVerification(false);
    }
  };

  const validate = () => {
    const next: Record<string, string> = {};
    if (!email.trim() || !email.includes('@')) next.email = '유효한 이메일을 입력해주세요.';
    if (!emailVerified) next.emailVerificationCode = '인증번호 확인을 먼저 완료해주세요.';
    if (!isValidPassword(password)) next.password = PASSWORD_RULE_MESSAGE;
    if (password !== passwordConfirm) next.passwordConfirm = '비밀번호가 일치하지 않습니다.';
    const nicknameError = validateNickname(nickname);
    if (nicknameError) next.nickname = nicknameError;
    setErrors(next);
    return Object.keys(next).length === 0;
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!validate() || loading) return;

    setLoading(true);
    try {
      const normalizedNickname = normalizeNickname(nickname);
      await signup(email.trim(), password, normalizedNickname, emailVerificationToken);
      navigate('/'); // 회원가입(자동 로그인) 성공 시 메인 이동
    } catch (err) {
      setErrors({ form: err instanceof Error ? err.message : '회원가입에 실패했습니다.' });
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="mx-auto max-w-[420px] px-6 py-15">
      <div className="mb-7">
        <Link to="/">
          <Logo height={42} />
        </Link>
      </div>
      <PageHead title="회원가입" desc="이메일로 간편하게 가입하세요." />
      
      <form onSubmit={handleSubmit} className="mt-8 flex flex-col gap-1.5" noValidate>
        <div className="flex items-end gap-2">
          <div className="min-w-0 flex-1">
            <Field
              id="signup-email"
              label="이메일"
              type="email"
              maxLength={EMAIL_MAX_LENGTH}
              value={email}
              error={errors.email}
              onChange={(e) => handleEmailChange(e.target.value)}
            />
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={sendingVerification || retryAfterSeconds > 0}
            onClick={handleSendVerification}
            className="mb-4 shrink-0"
          >
            {sendingVerification
              ? '발송 중...'
              : retryAfterSeconds > 0
                ? `${retryAfterSeconds}초 후 재발송`
                : verificationSent
                  ? '재발송'
                  : '인증번호 발송'}
          </Button>
        </div>
        <div className="flex items-end gap-2">
          <div className="min-w-0 flex-1">
            <Field
              id="signup-email-verification-code"
              label="이메일 인증번호"
              type="text"
              inputMode="numeric"
              maxLength={6}
              value={emailVerificationCode}
              error={errors.emailVerificationCode}
              onChange={(e) => {
                setEmailVerificationCode(e.target.value.replace(/\D/g, ''));
                setEmailVerified(false);
                setEmailVerificationToken('');
              }}
            />
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={checkingVerification || emailVerified}
            onClick={handleConfirmVerification}
            className="mb-4 shrink-0"
          >
            {checkingVerification ? '확인 중...' : emailVerified ? '인증 완료' : '인증번호 확인'}
          </Button>
        </div>
        {verificationMessage && !errors.emailVerificationCode && (
          <p className="-mt-3 mb-3 text-[13px] text-brand">{verificationMessage}</p>
        )}
        <Field
          id="signup-password"
          label="비밀번호"
          type="password"
          maxLength={PASSWORD_MAX_LENGTH}
          value={password}
          error={errors.password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <Field
          id="signup-password-confirm"
          label="비밀번호 확인"
          type="password"
          value={passwordConfirm}
          error={errors.passwordConfirm}
          onChange={(e) => setPasswordConfirm(e.target.value)}
        />
        <Field
          id="signup-nickname"
          label="닉네임"
          type="text"
          maxLength={NICKNAME_MAX_LENGTH}
          value={nickname}
          error={errors.nickname}
          placeholder={NICKNAME_PLACEHOLDER}
          onChange={(e) => setNickname(e.target.value)}
        />

        {errors.form && <FieldError className="mb-2">{errors.form}</FieldError>}

        <Button type="submit" block disabled={loading} className="mt-4">
          {loading ? '가입 중...' : '가입하기'}
        </Button>
      </form>

      <p className="mt-6 text-center text-sm text-ink-2">
        이미 계정이 있으신가요?{' '}
        <Link to="/login" className="font-semibold text-brand underline underline-offset-[3px]">
          로그인하기
        </Link>
      </p>
    </div>
  );
}
