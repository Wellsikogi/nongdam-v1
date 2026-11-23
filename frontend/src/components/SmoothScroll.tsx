import { useEffect } from 'react';
import Lenis from 'lenis';
import { setLenisInstance } from '../lib/lenisInstance';

/**
 * 사이트 전체 스크롤에 관성(이징)을 준다 — aiwork.framer.website 참고.
 * 라우트 전환과 무관하게 App 최상단에서 한 번만 마운트해 window 스크롤을 관리한다.
 * prefers-reduced-motion 이면 초기화하지 않고 브라우저 기본 스크롤을 그대로 쓴다.
 */
export default function SmoothScroll() {
  useEffect(() => {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

    const lenis = new Lenis({
      duration: 1.2,
      easing: (t: number) => Math.min(1, 1.001 - 2 ** (-10 * t)),
      smoothWheel: true,
    });
    setLenisInstance(lenis);

    let rafId: number;
    function raf(time: number) {
      lenis.raf(time);
      rafId = requestAnimationFrame(raf);
    }
    rafId = requestAnimationFrame(raf);

    return () => {
      cancelAnimationFrame(rafId);
      setLenisInstance(null);
      lenis.destroy();
    };
  }, []);

  return null;
}
