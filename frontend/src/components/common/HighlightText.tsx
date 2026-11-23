import { splitByKeyword } from '../../lib/freeBoard';

/**
 * 검색 결과 목록에서 검색어와 일치하는 부분만 표시를 달리해 어디가 걸렸는지 바로 보이게 한다.
 * 강조는 색만 바꾸는 게 아니라 <mark> 로 감싸서 스크린리더에도 "표시된 텍스트"로 전달한다.
 */
export default function HighlightText({ text, keyword }: { text: string; keyword: string }) {
  const chunks = splitByKeyword(text, keyword);

  return (
    <>
      {chunks.map((chunk, index) =>
        chunk.matched ? (
          <mark
            key={index}
            className="rounded-[3px] bg-caution-soft px-0.5 font-bold text-accent-ink"
          >
            {chunk.text}
          </mark>
        ) : (
          <span key={index}>{chunk.text}</span>
        ),
      )}
    </>
  );
}
