import { useEffect, useState } from 'react';
import { cn } from '../../lib/cn';

/**
 * 데이터를 불러오는 동안 보여주는 로딩 화면.
 * /public/produce-icons 의 농산물 아이콘이 0.25초 주기로 한 개씩 순환한다.
 * 이미지를 전부 미리 렌더해두고 opacity 만 바꿔서 순환 중 깜빡임(로드 지연)을 막는다.
 */
const ICON_IDS = [
  'apple',
  'grape',
  'peach',
  'pear',
  'orange',
  'banana',
  'watermelon',
  'strawberry',
  'cherry',
  'blueberry',
  'lemon',
  'melon',
  'persimmon',
  'kiwi',
  'carrot',
  'radish',
  'broccoli',
  'tomato',
  'eggplant',
  'cucumber',
  'garlic',
  'onion',
  'greenonion',
  'spinach',
  'redpepper',
  'yellowpepper',
  'pumpkin',
  'ricestalk',
  'corn',
  'barley',
  'beans',
  'potato',
  'sweetpotato',
  'rice',
] as const;

const CYCLE_MS = 250;

/** Fisher–Yates — 마운트될 때마다 아이콘 순서를 새로 섞는다. */
function shuffled<T>(items: readonly T[]): T[] {
  const arr = [...items];
  for (let i = arr.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    const tmp = arr[i]!;
    arr[i] = arr[j]!;
    arr[j] = tmp;
  }
  return arr;
}

export default function LoadingSplash() {
  const [order] = useState(() => shuffled(ICON_IDS));
  const [index, setIndex] = useState(0);

  useEffect(() => {
    const timer = setInterval(
      () => setIndex((i) => (i + 1) % order.length),
      CYCLE_MS,
    );
    return () => clearInterval(timer);
  }, [order.length]);

  return (
    <div
      role="status"
      aria-live="polite"
      className="flex flex-col items-center gap-4 py-16"
    >
      <div className="relative size-16">
        {order.map((id, i) => (
          <img
            key={id}
            src={`/produce-icons/${id}.png`}
            alt=""
            aria-hidden="true"
            className={cn(
              'absolute inset-0 size-16 object-contain',
              i === index ? 'opacity-100' : 'opacity-0',
            )}
          />
        ))}
      </div>
      <p className="text-sm font-semibold text-ink-2">농담을 불러오는 중...</p>
    </div>
  );
}
