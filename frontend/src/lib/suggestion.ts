import type { ChipTone } from '../components/ui/Chip';
import type { SuggestionCategory, SuggestionCommentAuthorType, SuggestionStatus } from '../types';

/**
 * 건의게시판 카테고리별 표기 규칙.
 * description 은 글쓰기 폼에서 카테고리 선택 시 그 아래 노출되는 한 줄 설명이다.
 */
interface SuggestionCategoryMeta {
  label: string;
  description: string;
}

export const SUGGESTION_CATEGORY_META: Record<SuggestionCategory, SuggestionCategoryMeta> = {
  price: {
    label: '가격 예측 데이터',
    description: '예측 가격과 실제 가격의 차이, 예측 품목 추가 요청 등을 남겨주세요.',
  },
  recipe: {
    label: '레시피 마당',
    description: '레시피 영상 재생 오류, 인플루언서 제휴 제안 등을 남겨주세요.',
  },
  bug: {
    label: '사이트 기능 · 오류',
    description: '화면 오류나 사용성이 불편한 부분을 알려주세요.',
  },
  etc: {
    label: '기타',
    description: '위 항목에 속하지 않는 의견을 자유롭게 남겨주세요.',
  },
};

/** 처리 상태별 배지 톤 — 색만으로 구분하지 않고 상태 텍스트를 항상 함께 노출한다 */
export const SUGGESTION_STATUS_TONE: Record<SuggestionStatus, ChipTone> = {
  '접수 전': 'muted',
  '접수 완료': 'brand',
  '검토 중': 'accent',
  '반영 중': 'down',
  '반영 완료': 'stable',
  반려: 'up',
};

/** 진행 순서대로 나열한 상태 목록 — 안내 문구를 순서대로 보여줄 때 쓴다 */
export const SUGGESTION_STATUS_ORDER: SuggestionStatus[] = [
  '접수 전',
  '접수 완료',
  '검토 중',
  '반영 중',
  '반영 완료',
  '반려',
];

/** 상태별 한 줄 설명 — 목록 페이지 "건의 작성 안내"에서 배지 의미를 알려줄 때 쓴다 */
export const SUGGESTION_STATUS_DESCRIPTION: Record<SuggestionStatus, string> = {
  '접수 전': '건의자의 게시글이 등록 완료되었어요. 관리자가 해당 글을 확인하기 전입니다.',
  '접수 완료': '관리자가 해당 건의 사항을 확인했어요.',
  '검토 중':
    '접수 완료된 건의 사항에 대해 관리자가 검토하고 있어요. 검토가 끝나면 반영할지, 반려할지 결정됩니다.',
  '반영 중': '건의 사항을 반영하여 관리자가 수정 중이에요.',
  '반영 완료': '건의 사항을 반영하여 수정 작업을 완료했어요. 소중한 의견에 감사드립니다.',
  반려: '안타깝지만 해당 건의 사항을 반영하지 않게 되었어요. 소중한 의견에 감사드립니다.',
};

/**
 * 건의를 반영할지 판단하는 기준 — 목록 페이지 "건의 상황 안내"에 함께 보여준다
 * (QA: 건의사항 반영 여부 판단 기준 수립). 검토 중 → 반영/반려를 가르는 순서대로 적었다.
 * 운영진이 같은 잣대로 판단하고, 건의자도 왜 반려됐는지 짐작할 수 있게 하는 것이 목적이다.
 */
export const SUGGESTION_REVIEW_CRITERIA: { title: string; desc: string }[] = [
  {
    title: '서비스 범위 안인가',
    desc: '농산물 가격 · 예측 · 레시피 · 커뮤니티에 관한 건의를 우선해요. 범위 밖(예: 배송, 결제)은 반려돼요.',
  },
  {
    title: '데이터로 뒷받침되는가',
    desc: '"예측이 틀렸다"는 건의는 품목 · 날짜 · 실제 가격이 함께 있어야 검토할 수 있어요. 품목 추가는 KAMIS 에 조사 가격이 있는 품목만 가능해요.',
  },
  {
    title: '여러 사람에게 도움이 되는가',
    desc: '같은 내용의 건의가 반복되거나 여러 화면에 영향을 주는 개선을 먼저 반영해요. 한 사람의 취향에 그치는 요청은 보류될 수 있어요.',
  },
  {
    title: '지금 인력 · 일정으로 할 수 있는가',
    desc: '한 달 안에 반영할 수 있으면 "반영 중"으로, 방향은 맞지만 당장 어려우면 이유를 댓글로 남기고 "반려" 대신 "검토 중"으로 둬요.',
  },
  {
    title: '오류 신고는 재현되는가',
    desc: '화면 오류는 브라우저 · 화면 · 재현 순서가 있으면 가장 빨리 반영돼요. 재현이 안 되면 댓글로 추가 정보를 여쭤봐요.',
  },
];

/** 댓글 작성자 유형별 표기 — 관리자 댓글은 accent 톤으로 눈에 띄게 구분한다 */
export const SUGGESTION_COMMENT_AUTHOR_META: Record<
  SuggestionCommentAuthorType,
  { label: string; badgeTone: ChipTone }
> = {
  author: { label: '건의자', badgeTone: 'brand' },
  admin: { label: '관리자', badgeTone: 'accent' },
};
