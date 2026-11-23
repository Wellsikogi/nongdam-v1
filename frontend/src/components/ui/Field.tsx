import type {
  InputHTMLAttributes,
  ReactNode,
  SelectHTMLAttributes,
  TextareaHTMLAttributes,
} from 'react';
import { CaretDown } from '@phosphor-icons/react';
import { cn } from '../../lib/cn';

interface FieldProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string;
  /** 오류 메시지 — 있으면 입력창 테두리가 상승 신호색으로 바뀐다 */
  error?: string;
  /** 입력 길이 등 입력창 아래 오른쪽에 표시할 보조 정보 */
  counter?: ReactNode;
  /** 입력창 우측에 겹쳐 놓을 요소 (예: 비밀번호 보기 버튼) */
  trailing?: ReactNode;
}

export default function Field({
  label,
  error,
  counter,
  trailing,
  id,
  className,
  ...rest
}: FieldProps) {
  return (
    <div className="mb-4 flex flex-col gap-1.5">
      <label htmlFor={id} className="text-[13.5px] font-semibold text-ink-2">
        {label}
      </label>
      <div className="relative flex">
        <input
          id={id}
          aria-invalid={Boolean(error)}
          className={cn(
            'w-full rounded-[10px] border bg-surface px-3.5 py-3 text-[15px] text-ink outline-none transition',
            'placeholder:text-ink-decor',
            error
              ? 'border-up focus:ring-3 focus:ring-up-soft'
              : 'border-line-strong focus:border-brand focus:ring-3 focus:ring-brand-soft',
            className,
          )}
          {...rest}
        />
        {trailing}
      </div>
      {(error || counter) && (
        <div className="flex items-start justify-between gap-2">
          {error ? <FieldError>{error}</FieldError> : <span aria-hidden="true" />}
          {counter}
        </div>
      )}
    </div>
  );
}

export function FieldError({
  children,
  className,
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <p
      role="alert"
      className={cn('flex items-center gap-1.5 text-[13px] text-up-ink', className)}
    >
      {children}
    </p>
  );
}

interface SelectFieldProps extends SelectHTMLAttributes<HTMLSelectElement> {
  label: string;
  error?: string;
  /** 선택값에 대한 보충 설명 (예: 카테고리 한 줄 설명) — error 가 있으면 대신 error 를 보여준다 */
  helper?: ReactNode;
}

export function SelectField({
  label,
  error,
  helper,
  id,
  className,
  children,
  ...rest
}: SelectFieldProps) {
  return (
    <div className="mb-4 flex flex-col gap-1.5">
      <label htmlFor={id} className="text-[13.5px] font-semibold text-ink-2">
        {label}
      </label>
      <div className="relative flex">
        <select
          id={id}
          aria-invalid={Boolean(error)}
          className={cn(
            'w-full appearance-none rounded-[10px] border bg-surface px-3.5 py-3 pr-9 text-[15px] text-ink outline-none transition',
            error
              ? 'border-up focus:ring-3 focus:ring-up-soft'
              : 'border-line-strong focus:border-brand focus:ring-3 focus:ring-brand-soft',
            className,
          )}
          {...rest}
        >
          {children}
        </select>
        <CaretDown
          aria-hidden="true"
          size={15}
          weight="bold"
          className="pointer-events-none absolute right-4 top-1/2 -translate-y-1/2 text-ink-3"
        />
      </div>
      {error ? <FieldError>{error}</FieldError> : helper && <p className="text-[13px] text-ink-3">{helper}</p>}
    </div>
  );
}

interface TextareaFieldProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  label: string;
  error?: string;
  /** 입력 길이 등 입력창 아래 오른쪽에 표시할 보조 정보 */
  counter?: ReactNode;
}

export function TextareaField({
  label,
  error,
  counter,
  id,
  className,
  ...rest
}: TextareaFieldProps) {
  return (
    <div className="mb-4 flex flex-col gap-1.5">
      <label htmlFor={id} className="text-[13.5px] font-semibold text-ink-2">
        {label}
      </label>
      <textarea
        id={id}
        aria-invalid={Boolean(error)}
        className={cn(
          'w-full resize-none rounded-[10px] border bg-surface px-3.5 py-3 text-[15px] text-ink outline-none transition',
          'placeholder:text-ink-decor',
          error
            ? 'border-up focus:ring-3 focus:ring-up-soft'
            : 'border-line-strong focus:border-brand focus:ring-3 focus:ring-brand-soft',
          className,
        )}
        {...rest}
      />
      {(error || counter) && (
        <div className="flex items-start justify-between gap-2">
          {error ? <FieldError>{error}</FieldError> : <span aria-hidden="true" />}
          {counter}
        </div>
      )}
    </div>
  );
}
