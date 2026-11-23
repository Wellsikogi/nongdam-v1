import { useRef, useState, type ChangeEvent, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { CheckCircle, UserCircle, WarningCircle, Trash } from '@phosphor-icons/react';
import { cn } from '../../lib/cn';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { normalizeAuthProvider } from '../../lib/authProvider';
import {
  NICKNAME_MAX_LENGTH,
  NICKNAME_PLACEHOLDER,
  PASSWORD_MAX_LENGTH,
  PASSWORD_RULE_MESSAGE,
  isValidPassword,
  normalizeNickname,
  validateNickname,
} from '../../lib/account';
import {
  changeNickname,
  uploadAvatar,
  deleteAvatar,
  changePassword,
  withdrawAccount,
} from '../../api/mypage';
import ProfileAvatar from '../../components/common/ProfileAvatar';
import { GoogleLogo, KakaoSymbol } from '../../components/common/SocialLogos';
import Button from '../../components/ui/Button';
import Field, { FieldError } from '../../components/ui/Field';
import TabPanel from './TabPanel';

/** 프로필 사진 용량 상한 — 최대 5MB */
const MAX_AVATAR_BYTES = 5 * 1024 * 1024;
const ALLOWED_EXTENSIONS = ['jpg', 'jpeg', 'png'];

/** 소셜 계정에서 값을 감추거나 변경을 막을 때 붙이는 안내 한 줄 */
function SocialNotice({ children }: { children: React.ReactNode }) {
  return (
    <p className="flex items-start gap-1.5 text-[13.5px] text-accent-ink">
      <WarningCircle size={16} weight="fill" className="mt-px shrink-0" />
      <span>{children}</span>
    </p>
  );
}

/** 정보 한 줄(라벨 + 값 + 오른쪽 동작)을 감싸는 박스 */
function InfoRow({
  label,
  children,
  action,
}: {
  label: string;
  children: React.ReactNode;
  action?: React.ReactNode;
}) {
  return (
    <div className="rounded-xl border border-line bg-surface p-[18px]">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <div className="min-w-0">
          <p className="text-[12.5px] font-semibold text-ink-3">{label}</p>
          <div className="mt-1 min-w-0 text-[15px] text-ink">{children}</div>
        </div>
        {action && <div className="shrink-0">{action}</div>}
      </div>
    </div>
  );
}

/**
 * 마이페이지 '내 정보'
 * - 프로필 사진 업로드 (5MB 이하 JPG/JPEG/PNG) 및 기본 이미지 삭제
 * - 닉네임 변경 (중복 검증)
 * - 로그인 상태 비밀번호 변경 (로컬 계정 전용, 8~20자 영문/숫자/특수문자)
 * - 회원 탈퇴 (Soft Delete, 로컬 계정 비밀번호 확인)
 */
export default function ProfileTab() {
  const { user, updateUser, logout } = useAuth();
  const { showToast } = useToast();
  const navigate = useNavigate();
  const fileInputRef = useRef<HTMLInputElement>(null);

  // 프로필 사진 상태
  const [avatarUploading, setAvatarUploading] = useState(false);
  const [avatarError, setAvatarError] = useState('');

  // 닉네임 변경 상태
  const [nicknameOpen, setNicknameOpen] = useState(false);
  const [nicknameDraft, setNicknameDraft] = useState('');
  const [nicknameError, setNicknameError] = useState('');
  const [nicknameSubmitting, setNicknameSubmitting] = useState(false);

  // 비밀번호 변경 상태 (로그인 상태)
  const [passwordOpen, setPasswordOpen] = useState(false);
  const [currentPasswordDraft, setCurrentPasswordDraft] = useState('');
  const [newPasswordDraft, setNewPasswordDraft] = useState('');
  const [newPasswordConfirmDraft, setNewPasswordConfirmDraft] = useState('');
  const [passwordError, setPasswordError] = useState('');
  const [passwordSubmitting, setPasswordSubmitting] = useState(false);

  // 회원 탈퇴 상태
  const [withdrawModalOpen, setWithdrawModalOpen] = useState(false);
  const [withdrawPasswordDraft, setWithdrawPasswordDraft] = useState('');
  const [withdrawError, setWithdrawError] = useState('');
  const [withdrawSubmitting, setWithdrawSubmitting] = useState(false);

  if (!user) return null;

  const email = user.email ?? user.id;
  const provider = normalizeAuthProvider(user.provider);
  const isSocial = provider !== 'local';
  /** 이번 세션에 누른 로그인 버튼 — 소셜 콜백으로 들어왔을 때만 있다 */
  const loginMethod = user.loginMethod ? normalizeAuthProvider(user.loginMethod) : null;
  /** 카카오·구글 버튼으로 들어왔는데 계정은 자체 가입 계정인 경우(이메일이 같아 기존 계정으로 로그인됨) */
  const socialIntoLocal = loginMethod !== null && loginMethod !== 'local' && !isSocial;

  // ──────────────────────────────────────────────
  // 1. 프로필 사진 업로드 & 삭제
  // ──────────────────────────────────────────────
  const handleAvatarChange = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = ''; // 동일 파일 재선택 허용
    if (!file) return;

    // 1차 프론트엔드 검증: 확장자
    const ext = file.name.split('.').pop()?.toLowerCase() ?? '';
    if (!ALLOWED_EXTENSIONS.includes(ext)) {
      const msg = 'JPG, JPEG, PNG 형식의 이미지만 첨부할 수 있습니다.';
      setAvatarError(msg);
      showToast({
        icon: <WarningCircle size={26} weight="fill" className="shrink-0 text-red-500" />,
        message: msg,
      });
      return;
    }

    // 1차 프론트엔드 검증: 용량 (5MB)
    if (file.size > MAX_AVATAR_BYTES) {
      const msg = '프로필 사진은 5MB 이하 이미지만 등록할 수 있습니다.';
      setAvatarError(msg);
      showToast({
        icon: <WarningCircle size={26} weight="fill" className="shrink-0 text-red-500" />,
        message: msg,
      });
      return;
    }

    setAvatarError('');
    setAvatarUploading(true);
    try {
      const res = await uploadAvatar(file);
      updateUser({ avatarUrl: res.avatarUrl });
      showToast({
        icon: <CheckCircle size={26} weight="fill" className="shrink-0 text-brand" />,
        message: '프로필 사진을 성공적으로 변경했습니다.',
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : '사진 업로드에 실패했습니다.';
      setAvatarError(msg);
      showToast({
        icon: <WarningCircle size={26} weight="fill" className="shrink-0 text-red-500" />,
        message: msg,
      });
    } finally {
      setAvatarUploading(false);
    }
  };

  const handleAvatarDelete = async () => {
    if (!user.avatarUrl) return;
    if (avatarUploading) return;

    setAvatarUploading(true);
    try {
      await deleteAvatar();
      updateUser({ avatarUrl: undefined });
      showToast({
        icon: <CheckCircle size={26} weight="fill" className="shrink-0 text-brand" />,
        message: '기본 프로필 사진으로 복구했습니다.',
      });
    } catch (err) {
      showToast({
        icon: <WarningCircle size={26} weight="fill" className="shrink-0 text-red-500" />,
        message: err instanceof Error ? err.message : '기본 이미지 변경에 실패했습니다.',
      });
    } finally {
      setAvatarUploading(false);
    }
  };

  // ──────────────────────────────────────────────
  // 2. 닉네임 변경
  // ──────────────────────────────────────────────
  const openNicknameForm = () => {
    setNicknameOpen(true);
    setNicknameDraft(user.nickname);
    setNicknameError('');
  };

  const closeNicknameForm = () => {
    setNicknameOpen(false);
    setNicknameError('');
  };

  const handleNicknameSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (nicknameSubmitting) return;

    const error = validateNickname(nicknameDraft);
    if (error) {
      setNicknameError(error);
      return;
    }

    setNicknameSubmitting(true);
    try {
      const res = await changeNickname(normalizeNickname(nicknameDraft));
      updateUser({ nickname: res.nickname });
      setNicknameOpen(false);
      showToast({
        icon: <UserCircle size={26} weight="fill" className="shrink-0 text-brand" />,
        message: `닉네임을 ${res.nickname} 으로 변경했습니다.`,
      });
    } catch (err) {
      setNicknameError(err instanceof Error ? err.message : '닉네임 변경에 실패했습니다.');
    } finally {
      setNicknameSubmitting(false);
    }
  };

  // ──────────────────────────────────────────────
  // 3. 비밀번호 변경 (로그인 상태)
  // ──────────────────────────────────────────────
  const openPasswordForm = () => {
    setPasswordOpen(true);
    setCurrentPasswordDraft('');
    setNewPasswordDraft('');
    setNewPasswordConfirmDraft('');
    setPasswordError('');
  };

  const closePasswordForm = () => {
    setPasswordOpen(false);
    setPasswordError('');
  };

  const handlePasswordSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (passwordSubmitting) return;

    if (!currentPasswordDraft) {
      setPasswordError('현재 비밀번호를 입력해주세요.');
      return;
    }

    if (!isValidPassword(newPasswordDraft)) {
      setPasswordError(PASSWORD_RULE_MESSAGE);
      return;
    }

    if (currentPasswordDraft === newPasswordDraft) {
      setPasswordError('새 비밀번호는 현재 비밀번호와 달라야 합니다.');
      return;
    }

    if (newPasswordDraft !== newPasswordConfirmDraft) {
      setPasswordError('새 비밀번호와 비밀번호 확인이 일치하지 않습니다.');
      return;
    }

    setPasswordSubmitting(true);
    setPasswordError('');
    try {
      await changePassword(currentPasswordDraft, newPasswordDraft);
      closePasswordForm();
      showToast({
        icon: <CheckCircle size={26} weight="fill" className="shrink-0 text-brand" />,
        message: '비밀번호를 변경했습니다. 보안을 위해 다시 로그인해 주세요.',
      });
      // 서버가 비밀번호 변경 시 tokenVersion 을 올려 기존 토큰을 무효화한다.
      // 지금 들고 있는 토큰으로는 이후 요청이 전부 401 이므로 즉시 로그아웃시킨다.
      logout();
      navigate('/login');
    } catch (err) {
      setPasswordError(err instanceof Error ? err.message : '비밀번호 변경에 실패했습니다.');
    } finally {
      setPasswordSubmitting(false);
    }
  };

  // ──────────────────────────────────────────────
  // 4. 회원 탈퇴 (Soft Delete)
  // ──────────────────────────────────────────────
  const handleWithdrawSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (withdrawSubmitting) return;

    if (!isSocial && !withdrawPasswordDraft.trim()) {
      setWithdrawError('본인 확인을 위해 현재 비밀번호를 입력해주세요.');
      return;
    }

    setWithdrawSubmitting(true);
    setWithdrawError('');
    try {
      await withdrawAccount(isSocial ? undefined : withdrawPasswordDraft);
      setWithdrawModalOpen(false);
      showToast({
        icon: <CheckCircle size={26} weight="fill" className="shrink-0 text-brand" />,
        message: '회원 탈퇴가 완료되었습니다.',
      });
      logout();
      navigate('/');
    } catch (err) {
      setWithdrawError(err instanceof Error ? err.message : '회원 탈퇴에 실패했습니다.');
    } finally {
      setWithdrawSubmitting(false);
    }
  };

  return (
    <TabPanel title="내 정보" desc={`${user.nickname}님의 프로필을 확인하고 관리할 수 있습니다.`}>
      <div className="flex flex-col gap-3">
        {/* 프로필 사진 + 닉네임 박스 */}
        <div className="rounded-xl border border-line bg-surface p-[18px]">
          <div className="flex flex-wrap items-center gap-5">
            <div className="flex shrink-0 flex-col items-center gap-2">
              <ProfileAvatar
                user={user}
                size={96}
                alt={`${user.nickname}님의 프로필 사진`}
              />
              <input
                ref={fileInputRef}
                type="file"
                accept=".jpg,.jpeg,.png,image/jpeg,image/png"
                className="hidden"
                onChange={handleAvatarChange}
              />
              <div className="flex gap-1.5">
                <Button
                  size="sm"
                  variant="outline"
                  disabled={avatarUploading}
                  onClick={() => fileInputRef.current?.click()}
                >
                  {avatarUploading ? '업로드 중...' : '사진 변경'}
                </Button>
                {user.avatarUrl && (
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={avatarUploading}
                    onClick={handleAvatarDelete}
                    className="px-2 text-ink-3 hover:text-red-600"
                    title="기본 이미지로 복구"
                  >
                    <Trash size={16} />
                  </Button>
                )}
              </div>
            </div>

            <div className="min-w-0 flex-1">
              <p className="text-[12.5px] font-semibold text-ink-3">닉네임</p>
              <div className="mt-1 flex flex-wrap items-center gap-3">
                <span className="font-display text-[20px] font-bold text-ink">
                  {user.nickname}
                </span>
                {!nicknameOpen && (
                  <Button size="sm" variant="outline" onClick={openNicknameForm}>
                    닉네임 변경
                  </Button>
                )}
              </div>

              <p className="mt-2 text-[12.5px] text-ink-3">
                프로필 사진은 5MB 이하 JPG, JPEG, PNG 이미지만 등록할 수 있어요.
              </p>
              {avatarError && <FieldError className="mt-1.5">{avatarError}</FieldError>}

              {nicknameOpen && (
                <form
                  onSubmit={handleNicknameSubmit}
                  noValidate
                  className="mt-3.5 rounded-xl border border-line-strong bg-surface-2 p-3.5"
                >
                  <Field
                    id="mypage-nickname"
                    label="새 닉네임"
                    maxLength={NICKNAME_MAX_LENGTH}
                    value={nicknameDraft}
                    error={nicknameError}
                    placeholder={NICKNAME_PLACEHOLDER}
                    onChange={(e) => setNicknameDraft(e.target.value)}
                    className="bg-surface"
                  />
                  <div className="flex justify-end gap-2">
                    <Button size="sm" variant="outline" onClick={closeNicknameForm}>
                      취소
                    </Button>
                    <Button size="sm" type="submit" disabled={nicknameSubmitting}>
                      {nicknameSubmitting ? '변경 중...' : '변경하기'}
                    </Button>
                  </div>
                </form>
              )}
            </div>
          </div>
        </div>

        {/* 이메일 */}
        <InfoRow label="이메일">
          <span className="break-all">{email}</span>
          {isSocial && (
            <div className="mt-1.5">
              <SocialNotice>소셜 계정으로 로그인되어 변경이 어려워요.</SocialNotice>
            </div>
          )}
        </InfoRow>

        {/* 비밀번호 변경 */}
        <div className="rounded-xl border border-line bg-surface p-[18px]">
          <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
            <div className="min-w-0">
              <p className="text-[12.5px] font-semibold text-ink-3">비밀번호</p>
              <div className="mt-1 min-w-0 text-[15px] text-ink">
                {isSocial ? (
                  <SocialNotice>
                    소셜 계정으로 로그인되어 비밀번호 확인 및 변경이 어려워요.
                  </SocialNotice>
                ) : (
                  <p className="text-[13px] text-ink-3">
                    주기적인 비밀번호 변경으로 계정을 안전하게 보호하세요.
                  </p>
                )}
              </div>
            </div>
            {!isSocial && !passwordOpen && (
              <Button size="sm" variant="outline" onClick={openPasswordForm}>
                비밀번호 변경
              </Button>
            )}
          </div>

          {!isSocial && passwordOpen && (
            <form
              onSubmit={handlePasswordSubmit}
              noValidate
              className="mt-4 rounded-xl border border-line-strong bg-surface-2 p-4"
            >
              <p className="mb-3 text-[13px] font-semibold text-ink">새 비밀번호 입력</p>
              <div className="flex flex-col gap-3">
                <Field
                  id="current-password"
                  label="현재 비밀번호"
                  type="password"
                  value={currentPasswordDraft}
                  onChange={(e) => setCurrentPasswordDraft(e.target.value)}
                  placeholder="현재 비밀번호를 입력하세요"
                  className="bg-surface"
                />
                <Field
                  id="new-password"
                  label="새 비밀번호"
                  type="password"
                  maxLength={PASSWORD_MAX_LENGTH}
                  value={newPasswordDraft}
                  onChange={(e) => setNewPasswordDraft(e.target.value)}
                  placeholder="영문, 숫자, 특수문자를 모두 포함한 8~72자"
                  className="bg-surface"
                />
                <Field
                  id="confirm-password"
                  label="새 비밀번호 확인"
                  type="password"
                  value={newPasswordConfirmDraft}
                  onChange={(e) => setNewPasswordConfirmDraft(e.target.value)}
                  placeholder="새 비밀번호를 다시 입력하세요"
                  className="bg-surface"
                />
              </div>
              {passwordError && <FieldError className="mt-2">{passwordError}</FieldError>}
              <div className="mt-4 flex justify-end gap-2">
                <Button size="sm" variant="outline" onClick={closePasswordForm}>
                  취소
                </Button>
                <Button size="sm" type="submit" disabled={passwordSubmitting}>
                  {passwordSubmitting ? '변경 중...' : '비밀번호 변경하기'}
                </Button>
              </div>
            </form>
          )}
        </div>

        {/* 소셜 로그인 연결 상태 */}
        <div className="rounded-xl border border-line bg-surface p-[18px]">
          <p className="text-[12.5px] font-semibold text-ink-3">소셜 로그인</p>
          <div className="mt-2.5 flex flex-col gap-2.5">
            <SocialRow provider="kakao" label="카카오" connected={provider === 'kakao'} />
            <SocialRow provider="google" label="구글" connected={provider === 'google'} />
          </div>
          {/* 연결 여부는 서버가 아는 계정 값(provider)으로, "이번에 어떻게 들어왔는지"는 콜백의
              loginMethod 로 갈라 말한다. 둘이 다른 경우를 설명하지 않으면 "카카오로 로그인했는데
              왜 연결 안 됨이냐"가 된다(QA: 소셜 연동 작동 여부 표시). */}
          <p className="mt-2.5 text-[12.5px] text-ink-3">
            {isSocial
              ? `${provider === 'kakao' ? '카카오' : '구글'} 계정과 연결돼 있고, 그 계정으로 로그인하면 바로 들어와요. 프로필 사진과 닉네임은 바꿀 수 있어요.`
              : socialIntoLocal
                ? `${loginMethod === 'kakao' ? '카카오' : '구글'} 버튼으로 들어왔지만, 같은 이메일로 먼저 가입한 아이디 · 비밀번호 계정이 있어 그 계정으로 로그인됐어요. 소셜 계정은 따로 연결되지 않았고, 이메일 · 비밀번호는 그대로 바꿀 수 있어요.`
                : '아이디 · 비밀번호로 가입한 계정이에요. 소셜 계정은 연결되어 있지 않아요.'}
          </p>
        </div>

        {/* 회원 탈퇴 (Danger Zone) */}
        <div className="mt-3 rounded-xl border border-red-200/80 bg-red-50/20 p-[18px]">
          <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
            <div className="min-w-0">
              <p className="text-[13px] font-bold text-red-600">회원 탈퇴</p>
              <p className="mt-1 text-[12.5px] text-ink-3">
                탈퇴 시 계정은 즉시 비활성화되며, 작성한 커뮤니티 글은 &apos;(탈퇴한 회원)&apos;으로 보존됩니다.
              </p>
            </div>
            <Button
              size="sm"
              variant="outline"
              className="border-red-200 text-red-600 hover:border-red-300 hover:bg-red-50"
              onClick={() => {
                setWithdrawModalOpen(true);
                setWithdrawPasswordDraft('');
                setWithdrawError('');
              }}
            >
              회원 탈퇴
            </Button>
          </div>
        </div>
      </div>

      {/* 회원 탈퇴 모달 */}
      {withdrawModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <div className="w-full max-w-md rounded-2xl bg-surface p-6 shadow-xl">
            <div className="flex items-center gap-2.5 text-red-600">
              <WarningCircle size={28} weight="fill" />
              <h3 className="text-[18px] font-bold">정말 탈퇴하시겠습니까?</h3>
            </div>

            <p className="mt-3 text-[14px] leading-relaxed text-ink-2">
              회원 탈퇴 시 로그인 세션이 즉시 만료되며 계정 복구가 불가능합니다. 관심 농산물 및 개인 설정은 삭제되며, 작성하신 게시글과 댓글은 쓰레드 보존을 위해 &apos;(탈퇴한 회원)&apos;으로 유지됩니다.
            </p>

            {!isSocial && (
              <div className="mt-4">
                <Field
                  id="withdraw-password"
                  label="본인 확인용 비밀번호"
                  type="password"
                  value={withdrawPasswordDraft}
                  onChange={(e) => setWithdrawPasswordDraft(e.target.value)}
                  placeholder="현재 비밀번호를 입력해주세요"
                />
              </div>
            )}

            {withdrawError && <FieldError className="mt-2">{withdrawError}</FieldError>}

            <div className="mt-6 flex justify-end gap-2.5">
              <Button
                size="md"
                variant="outline"
                disabled={withdrawSubmitting}
                onClick={() => setWithdrawModalOpen(false)}
              >
                취소
              </Button>
              <Button
                size="md"
                disabled={withdrawSubmitting || (!isSocial && !withdrawPasswordDraft.trim())}
                onClick={handleWithdrawSubmit}
                className="bg-red-600 hover:bg-red-700 text-white"
              >
                {withdrawSubmitting ? '탈퇴 처리 중...' : '탈퇴 확정'}
              </Button>
            </div>
          </div>
        </div>
      )}
    </TabPanel>
  );
}

/** 소셜 계정 한 줄 — 로그인 페이지 버튼과 같은 규약 색 · 심볼을 쓴다 */
function SocialRow({
  provider,
  label,
  connected,
}: {
  provider: 'kakao' | 'google';
  label: string;
  connected: boolean;
}) {
  return (
    <div
      className={cn(
        'flex items-center justify-between gap-3 rounded-[10px] px-4 py-3 text-[14px] font-semibold',
        provider === 'kakao'
          ? 'bg-kakao text-kakao-ink'
          : 'border border-google-line bg-white text-google-ink',
      )}
    >
      <span className="flex items-center gap-2">
        {provider === 'kakao' ? <KakaoSymbol size={16} /> : <GoogleLogo size={16} />}
        {label} 로그인
      </span>
      {connected ? (
        <span className="flex shrink-0 items-center gap-1 text-[12.5px] font-bold">
          <CheckCircle size={17} weight="fill" />
          연결됨
        </span>
      ) : (
        <span className="shrink-0 text-[12.5px] opacity-60">연결 안 됨</span>
      )}
    </div>
  );
}
