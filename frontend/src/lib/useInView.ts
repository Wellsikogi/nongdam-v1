import { useEffect, useRef, useState } from 'react';

/** 모션을 줄이도록 설정했는지 — 애니메이션을 건너뛸지 판단한다 */
function prefersReducedMotion(): boolean {
  return (
    typeof window !== 'undefined' &&
    window.matchMedia?.('(prefers-reduced-motion: reduce)').matches === true
  );
}

/**
 * 요소가 뷰포트에 들어오는 순간 한 번만 true 로 바뀐다.
 * `prefers-reduced-motion` 이면 처음부터 true (애니메이션 없이 즉시 표시).
 * IntersectionObserver 기반 — `window.addEventListener('scroll')` 은 쓰지 않는다.
 *
 * reduceMotion 을 함께 돌려주는 이유: 애니메이션이 끝나는 시점을 재는 쪽
 * (SplitText 의 완료 콜백)은 "움직임을 건너뛰었으니 기다릴 것도 없다"를 알아야 한다.
 */
export function useInView<T extends HTMLElement>(threshold = 0.2) {
  const ref = useRef<T | null>(null);
  const reduceMotion = prefersReducedMotion();
  const [inView, setInView] = useState(reduceMotion);

  useEffect(() => {
    if (reduceMotion) {
      setInView(true);
      return;
    }

    const el = ref.current;
    if (!el) return;

    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry?.isIntersecting) {
          setInView(true);
          observer.disconnect();
        }
      },
      { threshold },
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, [threshold, reduceMotion]);

  return { ref, inView, reduceMotion };
}
