import type Lenis from 'lenis';

/**
 * SmoothScroll.tsx 가 만든 단일 Lenis 인스턴스를 다른 컴포넌트(헤더 nav 등)에서도
 * 참조할 수 있게 하는 아주 얇은 싱글턴. Context 까지 만들 필요는 없는 규모라
 * 모듈 스코프 변수로 둔다.
 */
let instance: Lenis | null = null;

export function setLenisInstance(lenis: Lenis | null) {
  instance = lenis;
}

/** 어디서든 호출하면 맨 위로 스크롤한다. Lenis 가 아직 준비 안 됐으면 네이티브로 대체. */
export function scrollToTop() {
  if (instance) {
    instance.scrollTo(0, { immediate: true, force: true });
  } else {
    window.scrollTo({ top: 0 });
  }
}

/**
 * 지정한 세로 좌표로 즉시 이동한다 — 뒤로가기 스크롤 복원처럼 애니메이션 없이
 * 직전 위치를 그대로 되돌려야 할 때 쓴다.
 *
 * 여기서는 Lenis 를 거치지 않고 네이티브 스크롤을 쓴다. Lenis 의 scrollTo 는
 * 목표값을 자기가 캐싱한 문서 높이(limit)로 잘라내는데, 화면이 방금 교체된
 * 직후에는 그 값이 이전(짧은) 화면 기준이라 목표가 0 으로 접혀 아무 데도 가지
 * 않는다 — 실제로 뒤로가기 복원이 매번 맨 위로 떨어졌다.
 * 네이티브로 옮기면 Lenis 가 자신의 scroll 리스너에서 그 위치를 받아 동기화한다.
 */
export function scrollToY(y: number) {
  window.scrollTo({ top: y });
}

/** id 를 가진 엘리먼트로 스크롤한다. Lenis 가 아직 준비 안 됐으면 네이티브로 대체. */
export function scrollToId(id: string) {
  const el = document.getElementById(id);
  if (!el) return;

  if (instance) {
    instance.scrollTo(el, { offset: -96 });
  } else {
    el.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
}
