import type { FreeBoardSearchField } from '../types';

/** 인기 게시글 영역에 보여줄 개수 */
export const POPULAR_POST_COUNT = 5;

/** 게시판 맨 위 공지 영역에 보여줄 개수 — 공지는 보통 한두 건이라 넉넉히 잡는다 */
export const NOTICE_POST_COUNT = 5;

/** 전체 글 목록 한 페이지에 보여줄 게시글 수 */
export const POSTS_PER_PAGE = 10;

/**
 * 검색 카테고리 드롭다운 항목 — 순서가 화면 표시 순서다.
 * placeholder 는 카테고리마다 무엇을 대조하는지 알려준다(작성자는 완전 일치라 그 점을 명시).
 */
export const SEARCH_FIELD_OPTIONS: {
  value: FreeBoardSearchField;
  label: string;
  placeholder: string;
}[] = [
  { value: 'title', label: '제목', placeholder: '게시글의 제목을 검색합니다.' },
  {
    value: 'author',
    label: '작성자',
    placeholder: '작성자를 검색합니다. 닉네임을 정확히 입력해 주세요.',
  },
  { value: 'content', label: '내용', placeholder: '게시글의 본문 내용을 검색합니다.' },
  {
    value: 'title_content',
    label: '제목 + 내용',
    placeholder: '게시글의 제목과 내용을 함께 검색합니다.',
  },
];

/** 선택한 카테고리에 맞는 검색창 안내 문구 */
export function searchPlaceholder(field: FreeBoardSearchField): string {
  return (
    SEARCH_FIELD_OPTIONS.find((option) => option.value === field)?.placeholder ?? '게시글 검색'
  );
}

/** 검색으로 인정할 값인지 — 검색어는 한 글자부터 허용하고 공란만 전체 목록으로 취급한다 */
export function isSearchable(keyword: string): boolean {
  return keyword.trim().length > 0;
}

export const DEFAULT_SEARCH_FIELD: FreeBoardSearchField = 'title';

/** URL 쿼리스트링(사용자가 직접 고칠 수 있다)에서 온 값이라 모르는 값은 기본값으로 떨어뜨린다 */
export function parseSearchField(value: string | null): FreeBoardSearchField {
  return SEARCH_FIELD_OPTIONS.some((option) => option.value === value)
    ? (value as FreeBoardSearchField)
    : DEFAULT_SEARCH_FIELD;
}

/** 제목에 검색어 강조를 넣을 카테고리 — 작성자 검색은 제목과 무관하므로 제외한다 */
export function highlightsTitle(field: FreeBoardSearchField): boolean {
  return field !== 'author';
}

export interface TextChunk {
  text: string;
  /** 검색어와 일치해 강조할 조각인지 */
  matched: boolean;
}

/**
 * 검색어 기준으로 텍스트를 [일반, 일치, 일반...] 조각으로 자른다(대소문자 무시).
 * 서버 검색도 대소문자를 무시하므로 강조 기준을 맞춘다.
 */
export function splitByKeyword(text: string, keyword: string): TextChunk[] {
  const needle = keyword.trim().toLowerCase();
  if (!needle) return [{ text, matched: false }];

  const chunks: TextChunk[] = [];
  const haystack = text.toLowerCase();
  let cursor = 0;

  for (let found = haystack.indexOf(needle); found !== -1; found = haystack.indexOf(needle, cursor)) {
    if (found > cursor) chunks.push({ text: text.slice(cursor, found), matched: false });
    chunks.push({ text: text.slice(found, found + needle.length), matched: true });
    cursor = found + needle.length;
  }
  if (cursor < text.length) chunks.push({ text: text.slice(cursor), matched: false });

  return chunks;
}
