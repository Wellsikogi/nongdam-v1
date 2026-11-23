import type { User } from '../../types';
import { cn } from '../../lib/cn';

/**
 * 원형 프로필 사진.
 *
 * 사진을 등록하지 않았으면 기본 프로필 이미지(/icons/profile.png — 회색 테두리
 * 원 안에 검은 사람)로 대체한다. 예전에는 닉네임 첫 글자를 넣었는데, 헤더(작은
 * 원)와 마이페이지(큰 원)가 서로 다른 모습이 되기 쉬워 한 컴포넌트로 모아 두 곳이
 * 같은 대체 이미지를 쓰게 했다.
 *
 * 기본 이미지는 자기 테두리를 이미 가지고 있어서 컨테이너 테두리를 주지 않는다
 * (두 줄로 겹쳐 보인다). 등록한 사진일 때만 테두리를 둘러 원형으로 자른다.
 */
export default function ProfileAvatar({
  user,
  size,
  alt = '',
  className,
}: {
  user: User;
  /** 원의 지름(px) */
  size: number;
  /** 사진에 붙일 대체 텍스트. 부모가 이미 이름을 읽어주면 빈 값으로 둔다. */
  alt?: string;
  className?: string;
}) {
  return (
    <span
      className={cn(
        'grid shrink-0 place-items-center overflow-hidden rounded-full bg-white',
        user.avatarUrl && 'border border-line',
        className,
      )}
      style={{ width: size, height: size }}
    >
      <img
        src={user.avatarUrl ?? '/icons/profile.png'}
        alt={alt}
        className={cn('size-full', user.avatarUrl ? 'object-cover' : 'object-contain')}
      />
    </span>
  );
}
