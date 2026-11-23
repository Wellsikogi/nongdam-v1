/**
 * 한글 단어의 마지막 글자에 받침이 있는지에 따라 조사(이/가, 은/는, 을/를 등)를
 * 고른다. 한글 완성형 음절(가~힣)이 아니면 받침이 있다고 가정한다(안전한 기본값).
 */
function hasBatchim(word: string): boolean {
  const lastChar = word.trim().at(-1);
  if (!lastChar) return true;

  const code = lastChar.charCodeAt(0);
  if (code < 0xac00 || code > 0xd7a3) return true;

  return (code - 0xac00) % 28 !== 0;
}

/** "사과" + ("이", "가") → "가", "쌀" + ("이", "가") → "이" */
export function withParticle(word: string, withBatchim: string, withoutBatchim: string): string {
  return word + (hasBatchim(word) ? withBatchim : withoutBatchim);
}

/** 단위 기호는 읽는 소리로 받침을 판단한다 — "kg" 은 킬로그램(ㅁ) 이라 "으로" */
const SYMBOL_READING: Record<string, string> = {
  kg: '킬로그램',
  g: '그램',
  l: '리터',
  ml: '밀리리터',
  '0': '영', '1': '일', '2': '이', '3': '삼', '4': '사',
  '5': '오', '6': '육', '7': '칠', '8': '팔', '9': '구',
};

/**
 * "포기" → "포기로", "kg" → "kg으로", "단" → "단으로", "쌀" → "쌀로".
 * 로/으로는 이/가·은/는과 달리 ㄹ받침도 "로"를 받는다. 마지막 글자가 한글이 아니면
 * 단위 기호·숫자의 읽는 소리로 판단하고, 그것도 없으면 "으로"(안전한 기본값).
 */
export function withRo(word: string): string {
  const trimmed = word.trim();
  const symbol = trimmed.match(/([a-zA-Z]+|\d)$/)?.[1]?.toLowerCase();
  const target = symbol ? (SYMBOL_READING[symbol] ?? '') : trimmed;
  const code = target.at(-1)?.charCodeAt(0) ?? 0;
  const isHangul = code >= 0xac00 && code <= 0xd7a3;
  const jong = isHangul ? (code - 0xac00) % 28 : -1;
  const ro = isHangul && (jong === 0 || jong === 8); // 받침 없음 또는 ㄹ받침
  return word + (ro ? '로' : '으로');
}
