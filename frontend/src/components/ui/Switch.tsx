import { cn } from '../../lib/cn';

/**
 * on/off 토글 스위치.
 * 색만으로 상태를 구분하지 않도록 켜짐/꺼짐을 aria-checked 로도 알리고,
 * 쓰는 쪽에서 "켜짐/꺼짐" 텍스트를 함께 노출한다.
 */
export default function Switch({
  checked,
  onChange,
  label,
  disabled = false,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  /** 스크린리더가 읽을 항목 이름 */
  label: string;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={cn(
        'relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full',
        'transition-colors disabled:cursor-not-allowed disabled:opacity-45',
        checked ? 'bg-brand' : 'bg-line-strong',
      )}
    >
      <span
        aria-hidden="true"
        className={cn(
          'inline-block size-[18px] rounded-full bg-white shadow-card transition-transform',
          checked ? 'translate-x-[23px]' : 'translate-x-[3px]',
        )}
      />
    </button>
  );
}
