import { useEffect } from 'react';
import { useLocation, useNavigationType } from 'react-router-dom';
import { scrollToTop, scrollToY } from '../lib/lenisInstance';

/**
 * 페이지 이동에 따른 스크롤 처리.
 *
 *  - 링크를 눌러 새 화면으로 갈 때(PUSH/REPLACE)는 항상 맨 위에서 시작한다.
 *  - 브라우저 뒤로/앞으로(POP)는 그 히스토리 항목에서 보고 있던 위치를 되돌린다 —
 *    목록에서 항목을 눌러 상세로 들어갔다가 뒤로 오면(가격정보의 정확도 순위,
 *    메인페이지 하단의 레시피 등) 눌렀던 자리에 그대로 돌아오게 하기 위함이다.
 *
 * 스크롤 위치는 히스토리 항목마다 하나씩 붙는 location.key 로 기억한다.
 */
const positions = new Map<string, number>();
/** 돌아온 화면이 데이터를 받는 동안 문서가 짧아 복원이 안 되므로, 이 시간까지 다시 시도한다. */
const RESTORE_TIMEOUT_MS = 3000;
/** 복원 재시도 간격(ms) */
const RESTORE_RETRY_MS = 50;

export default function ScrollRestoration() {
  const { key } = useLocation();
  const navigationType = useNavigationType();

  // 브라우저 자체 복원은 Lenis 가 관리하는 스크롤과 어긋나므로 끄고 직접 되돌린다.
  useEffect(() => {
    if ('scrollRestoration' in window.history) {
      window.history.scrollRestoration = 'manual';
    }
  }, []);

  /**
   * 현재 히스토리 항목의 스크롤 위치를 기록한다.
   *
   * scroll 이벤트만으로는 마지막 위치가 빠질 수 있다 — Lenis 의 관성 스크롤 중에는
   * 이벤트가 합쳐져서, 376px 까지 내려간 화면이 215px 로 기록된 적이 있다.
   * 그래서 화면이 바뀌기 "직전" 신호(링크 클릭 · 키 입력 · 뒤로가기)를 캡처 단계에서
   * 받아 그때의 값을 한 번 더 남긴다. 화면이 바뀐 뒤에 읽으면 늦다 — 짧은 상세
   * 화면으로 DOM 이 교체되는 순간 브라우저가 scrollY 를 문서 높이에 맞춰 줄여버려
   * 0 이 잡힌다.
   */
  useEffect(() => {
    const save = () => positions.set(key, window.scrollY);

    window.addEventListener('scroll', save, { passive: true });
    document.addEventListener('click', save, true);
    document.addEventListener('keydown', save, true);
    window.addEventListener('popstate', save);

    return () => {
      window.removeEventListener('scroll', save);
      document.removeEventListener('click', save, true);
      document.removeEventListener('keydown', save, true);
      window.removeEventListener('popstate', save);
    };
  }, [key]);

  useEffect(() => {
    const saved = navigationType === 'POP' ? positions.get(key) : undefined;
    if (saved === undefined || saved <= 0) {
      scrollToTop();
      return;
    }

    /**
     * 저장한 위치로 되돌린다. 한 번으로는 부족해서 RESTORE_TIMEOUT_MS 동안 계속
     * 다시 적용한다 —
     *  - 돌아온 화면이 데이터를 받는 동안에는 문서가 한 화면도 안 돼서 그 위치까지
     *    내려갈 수 없고,
     *  - Lenis 가 화면 교체 직후의 캐시된 문서 높이로 스크롤을 다시 끌어내리기도 한다.
     * 사용자가 직접 스크롤·조작을 시작하면 즉시 손을 뗀다(억지로 끌어당기지 않는다).
     * setTimeout 으로 도는 이유는 requestAnimationFrame 이 화면을 그리지 않는
     * 상황에서 멈춰 복원이 아예 안 되는 경우가 있어서다.
     */
    let timerId = 0;
    const startedAt = performance.now();

    const stop = () => {
      clearTimeout(timerId);
      window.removeEventListener('wheel', stop);
      window.removeEventListener('touchstart', stop);
      window.removeEventListener('mousedown', stop);
      window.removeEventListener('keydown', stop);
    };

    const attempt = () => {
      scrollToY(saved);
      if (performance.now() - startedAt > RESTORE_TIMEOUT_MS) {
        stop();
        return;
      }
      timerId = window.setTimeout(attempt, RESTORE_RETRY_MS);
    };

    window.addEventListener('wheel', stop, { passive: true });
    window.addEventListener('touchstart', stop, { passive: true });
    window.addEventListener('mousedown', stop);
    window.addEventListener('keydown', stop);
    attempt();

    return stop;
  }, [key, navigationType]);

  return null;
}
