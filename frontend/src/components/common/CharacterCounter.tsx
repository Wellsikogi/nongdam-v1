import { cn } from '../../lib/cn';

/** 게시글 제목·내용 입력란에 현재 길이와 허용 범위를 함께 보여준다. */
export default function CharacterCounter({
  length,
  min,
  max,
}: {
  length: number;
  min: number;
  max: number;
}) {
  const invalid = length > max || (length > 0 && length < min);

  return (
    <span
      className={cn(
        'tnum shrink-0 text-[12px] font-semibold',
        invalid ? 'text-up-ink' : 'text-ink-3',
      )}
    >
      {min}~{max}자 · {length}/{max}
    </span>
  );
}
