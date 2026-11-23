import { Fragment, useEffect, useMemo, useRef } from 'react';
import { useInView } from '../../lib/useInView';

/** 문구를 쪼개는 단위 — 원본(React Bits SplitText) 의 splitType 과 같은 의미 */
export type SplitUnit = 'chars' | 'words' | 'lines';

interface SplitTextProps {
  /**
   * 보여줄 문구. 개행(\n)이 곧 줄바꿈 위치다 —
   * 마크업에 <br> 을 끼우는 대신 여기서 줄을 나눈다.
   */
  text: string;
  /** 바깥 태그에 붙일 클래스 — 크기·색·정렬·여백은 호출하는 쪽에서 정한다 */
  className?: string;
  /** 쪼갤 단위 */
  splitType?: SplitUnit;
  /** 조각 하나당 지연(ms) — 원본의 delay 와 같은 단위 */
  delay?: number;
  /** 한 조각이 떠오르는 시간(ms) — 원본은 초 단위였다 */
  duration?: number;
  /** 떠오르기 시작하는 높이(px). 이만큼 아래에서 제자리로 올라온다. */
  rise?: number;
  /** 뷰포트에 이 비율만큼 들어오면 시작한다 (0~1) */
  threshold?: number;
  /** false 면 시작하지 않고 기다린다 — 앞 애니메이션이 끝난 뒤 시작할 때 쓴다 */
  start?: boolean;
  tag?: 'h1' | 'h2' | 'h3' | 'h4' | 'p' | 'div' | 'span';
  /**
   * 마지막 조각까지 다 떠오른 뒤 한 번 부른다 — 다음 문구로 이어 붙일 때 쓴다
   * (원본의 onLetterAnimationComplete).
   */
  onAnimationComplete?: () => void;
}

interface Piece {
  /** 애니메이션 순번 — 지연(order × delay)을 정한다 */
  order: number;
  text: string;
}

/** 한 단어. chars 로 쪼개면 글자마다, 그 밖에는 통째로 한 조각이다. */
interface Word {
  pieces: Piece[];
}

interface Line {
  words: Word[];
}

interface SplitResult {
  lines: Line[];
  /** 조각 총 개수 — 마지막 조각이 끝나는 시점을 재는 데 쓴다 */
  count: number;
}

/**
 * 문구를 줄 → 단어 → (글자) 로 쪼개고, 조각마다 등장 순번을 매긴다.
 * 순번은 읽는 순서(왼쪽→오른쪽, 위 줄→아래 줄)대로 이어진다 — 두 줄이 동시에
 * 뜨는 게 아니라 첫 줄이 지나간 뒤 다음 줄이 이어 떠오른다.
 */
function splitText(text: string, splitType: SplitUnit): SplitResult {
  let order = 0;

  const lines = text.split('\n').map<Line>((line) => {
    /* 줄 단위면 줄 하나가 곧 조각이다. 줄 안의 띄어쓰기를 건드리지 않으려고
       단어로 쪼개지 않고 문자열을 그대로 둔다. */
    if (splitType === 'lines') {
      return { words: [{ pieces: [{ order: order++, text: line }] }] };
    }

    /* 단어 사이 공백은 조각이 아니라 조각 사이의 텍스트로 되살린다(아래 렌더 참고).
       공백을 조각에 붙이면 inline-block 끝에 매달려 줄 끝에서 어긋난다. */
    const words = line
      .split(' ')
      .filter((word) => word.length > 0)
      .map<Word>((word) =>
        splitType === 'words'
          ? { pieces: [{ order: order++, text: word }] }
          : { pieces: [...word].map((char) => ({ order: order++, text: char })) },
      );

    return { words };
  });

  return { lines, count: order };
}

/**
 * 문구가 아래에서 위로 떠오르며 나타난다 — 조각(글자·단어·줄)마다 조금씩 늦게.
 *
 * 원본은 React Bits 의 SplitText(gsap + SplitText/ScrollTrigger 플러그인)인데,
 * 이 프로젝트에는 gsap 이 없다. 마침 필요한 동작이 Reveal 과 같은 "아래에서
 * 스며들며 올라오기"라서, 뷰포트 감지는 useInView 로, 움직임은 Reveal 과 같은
 * transform/opacity 트랜지션으로 옮겼다. 조각별 지연만 인라인 style 로 준다 —
 * 조각 수가 문구마다 달라 클래스로는 못 박는다.
 *
 * 원본과 달라진 점
 *  - 시간 단위를 ms 로 통일했다(프로젝트의 다른 모션 컴포넌트와 같게).
 *  - 개행이 든 문구를 그대로 받는다. 줄바꿈 위치를 문구 옆에 두면 마크업을
 *    건드리지 않고 문구만 고칠 수 있다.
 *  - start 와 onAnimationComplete 로 문구를 이어 붙일 수 있다 — 소개 페이지 히어로가
 *    제목이 다 떠오른 뒤 설명 문구를 띄우는 데 쓴다.
 *
 * prefers-reduced-motion 이면 useInView 가 처음부터 inView 를 주므로 첫 페인트에
 * 이미 제자리·불투명이다 — 움직임 없이 문구만 보인다.
 *
 * 보조기기에는 쪼개진 조각 대신 완성된 문구를 한 번만 읽어준다.
 */
export default function SplitText({
  text,
  className,
  splitType = 'words',
  delay = 55,
  duration = 700,
  rise = 16,
  threshold = 0.2,
  start = true,
  tag = 'p',
  onAnimationComplete,
}: SplitTextProps) {
  const { ref, inView, reduceMotion } = useInView<HTMLParagraphElement>(threshold);
  const { lines, count } = useMemo(() => splitText(text, splitType), [text, splitType]);

  /** 뷰포트에 들어왔고, 앞 애니메이션도 끝났을 때 비로소 떠오른다 */
  const shown = inView && start;

  /* 콜백은 매 렌더 새로 만들어지는 인라인 함수일 수 있으니 ref 로 붙잡는다 —
     그렇지 않으면 아래 타이머가 렌더마다 다시 걸려 완료 시점이 계속 밀린다. */
  const onCompleteRef = useRef(onAnimationComplete);
  useEffect(() => {
    onCompleteRef.current = onAnimationComplete;
  }, [onAnimationComplete]);

  /* 마지막 조각이 제자리에 닿는 시점을 알린다. transitionend 를 듣지 않고 시간으로
     재는 이유: 조각이 수십 개라 이벤트도 그만큼 오고, 마지막 조각을 골라내는 일이
     지연 계산보다 번거롭다. 모션을 줄인 설정이면 첫 페인트에 이미 다 보이므로
     기다리지 않고 곧바로 알린다. */
  useEffect(() => {
    if (!shown) return;
    const settleAt = reduceMotion ? 0 : Math.max(0, count - 1) * delay + duration;
    const timer = setTimeout(() => onCompleteRef.current?.(), settleAt);
    return () => clearTimeout(timer);
  }, [shown, reduceMotion, count, delay, duration]);

  /* 태그가 프롭으로 바뀌므로 ref 타입이 태그마다 달라진다.
     ref 를 하나로 쓰려고 태그 타입을 <p> 로 고정해 둔다(렌더되는 태그는 그대로다). */
  const Tag = tag as 'p';

  return (
    <Tag ref={ref} className={className}>
      {/* 보조기기용 — 쪼개진 조각을 하나씩 읽지 않도록 완성된 문구를 따로 준다.
          줄바꿈은 읽을 때 의미가 없으므로 공백으로 잇는다. */}
      <span className="sr-only">{text.replace(/\n/g, ' ')}</span>

      {lines.map((line, lineIndex) => (
        <span key={lineIndex} aria-hidden="true" className="block">
          {line.words.map((word, wordIndex) => (
            <Fragment key={wordIndex}>
              {/* 조각 사이가 아니라 단어 사이에 공백을 둔다 — 글자로 쪼갠 경우에도
                  줄바꿈은 단어 경계에서만 일어난다. */}
              {wordIndex > 0 && ' '}
              <span className="inline-block">
                {word.pieces.map((piece) => (
                  <span
                    key={piece.order}
                    className="inline-block transition-[opacity,transform] ease-[cubic-bezier(0.16,1,0.3,1)]"
                    style={{
                      transitionDuration: `${duration}ms`,
                      /* 아직 시작 전이면 지연을 0 으로 둔다. 그대로 두면 시작을
                         기다리는 동안에도 지연이 걸려 첫 프레임이 어긋난다. */
                      transitionDelay: shown ? `${piece.order * delay}ms` : '0ms',
                      transform: shown ? 'translateY(0)' : `translateY(${rise}px)`,
                      opacity: shown ? 1 : 0,
                    }}
                  >
                    {piece.text}
                  </span>
                ))}
              </span>
            </Fragment>
          ))}
        </span>
      ))}
    </Tag>
  );
}
