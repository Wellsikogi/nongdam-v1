import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { cn } from '../../lib/cn';

/** 글자가 굴러 들어오는 순서 — 원본(React Bits) 의 staggerFrom 과 같은 의미 */
export type StaggerFrom = 'first' | 'last' | 'center';

interface RotatingTextProps {
  /** 돌려 보여줄 문구들. 순서대로 순환한다. */
  texts: string[];
  /**
   * 문구 왼쪽에서 함께 바뀌는 요소 (홈 히어로에서는 품목 아이콘).
   * 인덱스를 받아 그리며, 문구와 같은 타이밍으로 교체된다.
   */
  leading?: (index: number) => ReactNode;
  /** 바깥 박스에 붙일 클래스 — 배경·글자색·라운딩·패딩을 호출하는 쪽에서 정한다 */
  mainClassName?: string;
  /** 한 문구를 보여주는 시간(ms) */
  rotationInterval?: number;
  /** 글자별 지연을 어디부터 줄지 */
  staggerFrom?: StaggerFrom;
  /** 글자 하나당 지연(초) — 원본과 같은 단위를 쓴다 */
  staggerDuration?: number;
}

/** index.css 의 rotating-text-out 길이(ms) — 나간 글자를 지우는 시점 계산에 쓴다 */
const EXIT_DURATION_MS = 320;

/** staggerFrom 규칙에 따라 글자 하나의 지연(초)을 구한다 */
function delayOf(index: number, total: number, from: StaggerFrom, unit: number): number {
  if (from === 'last') return (total - 1 - index) * unit;
  if (from === 'center') {
    const center = (total - 1) / 2;
    return Math.abs(center - index) * unit;
  }
  return index * unit;
}

/**
 * 한 자리에서 문구가 갈려 나가는 배지.
 *
 * 원본은 React Bits 의 RotatingText(framer-motion 기반)인데, 이 프로젝트에는
 * framer-motion 이 없고 배지 하나 때문에 애니메이션 라이브러리를 새로 들이는 건
 * 과하다. 그래서 같은 동작(글자별 stagger + 아래에서 위로 굴리기)을 index.css 의
 * rotating-text-in / -out 키프레임으로 옮겼다. 글자별 지연만 인라인 style 로 준다
 * — 개수가 문구마다 달라 클래스로는 못 박는다.
 *
 * 애니메이션을 timer 로 두 단계(숨김 → 제자리) 밟게 만들지 않은 이유:
 * 백그라운드 탭처럼 타이머가 묶여 실행되는 환경에서 "제자리로 돌리는" 타이머가
 * 다음 회전과 겹치면 글자가 투명한 채로 남는다. 키프레임 + backwards 는 제자리가
 * 곧 기본 스타일이라 그런 구멍이 없다.
 *
 * 폭이 문구마다 달라지면 옆에 놓인 제목이 좌우로 흔들리므로, 가장 긴 문구를
 * 투명하게 깔아 박스 폭을 고정한다("대추방울토마토" 기준).
 */
export default function RotatingText({
  texts,
  leading,
  mainClassName,
  rotationInterval = 2000,
  staggerFrom = 'last',
  staggerDuration = 0.025,
}: RotatingTextProps) {
  const [current, setCurrent] = useState(0);
  /** 위로 빠져나가는 중인 문구. 애니메이션이 끝나면 지운다. */
  const [outgoing, setOutgoing] = useState<number | null>(null);

  /* setInterval 콜백은 처음 만들어질 때의 current 를 계속 붙들고 있어서,
     "직전 문구"를 알려면 최신값을 ref 로 따라다니게 해야 한다. */
  const currentRef = useRef(0);
  useEffect(() => {
    currentRef.current = current;
  }, [current]);

  useEffect(() => {
    if (texts.length <= 1) return;
    const timer = setInterval(() => {
      setOutgoing(currentRef.current);
      setCurrent((index) => (index + 1) % texts.length);
    }, rotationInterval);
    return () => clearInterval(timer);
  }, [texts.length, rotationInterval]);

  /* 나간 글자를 DOM 에서 치운다. 지우기 전까지는 rotating-text-out 의 forwards 가
     끝 프레임(투명)을 유지하므로 새 글자와 겹쳐 보이지 않는다.
     stagger 를 더해 마지막 글자까지 빠진 뒤에 지운다. */
  const maxStaggerMs = useMemo(
    () =>
      texts.reduce((longest, text) => Math.max(longest, text.length), 0) * staggerDuration * 1000,
    [texts, staggerDuration],
  );

  useEffect(() => {
    if (outgoing === null) return;
    const timer = setTimeout(() => setOutgoing(null), EXIT_DURATION_MS + maxStaggerMs + 60);
    return () => clearTimeout(timer);
  }, [outgoing, maxStaggerMs]);

  /** 폭 고정용 기준 문구 — 글자 수가 가장 많은 것 */
  const widest = useMemo(
    () => texts.reduce((longest, text) => (text.length > longest.length ? text : longest), ''),
    [texts],
  );

  const currentText = texts[current];
  const outgoingText = outgoing === null ? undefined : texts[outgoing];
  if (currentText === undefined) return null;

  const chars = (text: string, mode: 'in' | 'out') => (
    <span
      key={`${mode}-${text}`}
      aria-hidden={mode === 'out' || undefined}
      className="col-start-1 row-start-1 flex justify-center whitespace-pre"
    >
      {[...text].map((char, charIndex, all) => (
        <span
          // 같은 글자가 겹칠 수 있어 위치까지 키에 넣는다
          key={`${char}-${charIndex}`}
          className={mode === 'in' ? 'rotating-text-in' : 'rotating-text-out'}
          style={{
            animationDelay: `${delayOf(charIndex, all.length, staggerFrom, staggerDuration)}s`,
          }}
        >
          {char}
        </span>
      ))}
    </span>
  );

  return (
    /* shrink-0: 배지를 감싼 줄이 좁아질 때 배지를 쭈그러뜨리는 대신 줄바꿈하게 한다.
       (쭈그러들면 안쪽 글자가 박스를 삐져나가 화면에 가로 스크롤이 생긴다) */
    <span className={cn('inline-flex shrink-0 items-center', mainClassName)}>
      {leading && (
        /* 아이콘도 문구와 같은 타이밍으로 갈린다. 글자와 달리 통째로 움직인다.
           오른쪽 실선: 글자 자리를 가장 긴 이름 기준으로 잡아둔 탓에 짧은 이름에서는
           아이콘과 글자 사이가 벌어지는데, 선을 하나 그어 "아이콘 칸 + 이름 칸"으로
           읽히게 한다. 폭을 이름마다 줄이면 옆 제목이 흔들리므로 폭은 고정이 낫다. */
        <span className="mr-3 grid shrink-0 place-items-center overflow-hidden border-r-4 border-white/70 pr-3">
          {outgoing !== null && (
            <span
              key={`icon-out-${outgoing}`}
              aria-hidden="true"
              className="col-start-1 row-start-1 rotating-text-out"
            >
              {leading(outgoing)}
            </span>
          )}
          <span key={`icon-in-${current}`} className="col-start-1 row-start-1 rotating-text-in">
            {leading(current)}
          </span>
        </span>
      )}

      {/* 글자가 굴러 들어오는 구간을 잘라내는 창. 위아래 여유를 조금 둬서
          받침·꼬리가 잘리지 않게 한다.
          shrink-0 이 꼭 필요하다 — overflow-hidden 이 붙은 flex 항목은 자동 최소 크기가
          0 이 되어 폭 고정용 글자를 깔아둬도 그대로 쭈그러들고, 그러면 긴 이름
          ("대추방울토마토")이 잘려 나간다. */}
      <span className="grid shrink-0 overflow-hidden py-[0.12em] leading-none">
        {/* 폭 고정 — 보이지 않지만 자리를 차지해 박스가 들썩이지 않게 한다 */}
        <span aria-hidden="true" className="invisible col-start-1 row-start-1 whitespace-pre">
          {widest}
        </span>
        {outgoingText !== undefined && chars(outgoingText, 'out')}
        {chars(currentText, 'in')}
      </span>
    </span>
  );
}
