import type { ButtonHTMLAttributes, ReactNode } from 'react';
import { cn } from '../../lib/cn';

export type ButtonVariant =
  | 'primary'
  | 'outline'
  /** 딥그린 면 위에 올리는 밝은 버튼 */
  | 'light'
  /** 딥그린 면 위 보조 버튼 */
  | 'ghostLight'
  | 'kakao'
  | 'google';

const VARIANTS: Record<ButtonVariant, string> = {
  primary: 'bg-brand text-white hover:bg-brand-hover active:bg-brand-active',
  outline:
    'bg-surface text-ink border border-line-strong hover:bg-surface-2 hover:border-brand hover:text-brand',
  light: 'bg-beige-50 text-green-700 hover:bg-white',
  ghostLight:
    'bg-on-dark/8 text-on-dark border border-hairline hover:bg-on-dark/16 hover:border-accent-on-dark hover:text-accent-on-dark',
  /**
   * 소셜 로그인 규약 색 — 테마와 무관하게 고정한다(다크 모드에서도 노란 카카오 · 흰 구글).
   * 카카오: 컨테이너 #FEE500 · 라벨 검정 85%. 구글: 흰 배경 · #747775 테두리 · 라벨 #1F1F1F,
   * 글꼴 Roboto Medium(index.html 에서 함께 불러온다).
   */
  kakao: 'bg-kakao text-kakao-ink hover:brightness-96',
  google:
    'bg-white text-google-ink border border-google-line font-[Roboto,sans-serif] font-medium! hover:bg-[#f2f2f2]',
};

const SIZES = {
  sm: 'px-4 py-[7px] text-[13.5px]',
  md: 'px-5 py-3 text-[15px]',
} as const;

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: keyof typeof SIZES;
  block?: boolean;
  children: ReactNode;
}

export default function Button({
  variant = 'primary',
  size = 'md',
  block = false,
  className,
  type = 'button',
  children,
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type}
      className={cn(
        'inline-flex items-center justify-center gap-2 rounded-[10px] font-semibold transition-colors',
        'cursor-pointer disabled:cursor-not-allowed disabled:opacity-55',
        VARIANTS[variant],
        SIZES[size],
        block && 'w-full',
        className,
      )}
      {...rest}
    >
      {children}
    </button>
  );
}
