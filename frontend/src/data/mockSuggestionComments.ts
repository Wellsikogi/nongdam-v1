import type { SuggestionComment } from '../types';

/**
 * 건의게시판 댓글 목업 — 게시글별로 작성자/관리자 댓글 유무를 다르게 구성해
 * 목록 페이지의 "관리자 확인" 표시 분기(있음/없음)를 바로 확인할 수 있게 한다.
 *
 *  - sug-1: 작성자 추가 설명 + 관리자 답변 (검토 중) → 관리자 확인 O
 *  - sug-2: 댓글 없음 (접수 완료)                   → 관리자 확인 X
 *  - sug-3: 작성자 댓글만 (접수 전)                 → 관리자 확인 X
 *  - sug-4: 관리자 답변 + 작성자 감사 인사 (반영 완료) → 관리자 확인 O
 *  - sug-5: 관리자 답변, 반려 사유 (반려)           → 관리자 확인 O
 *  - sug-6: 관리자 답변, 작업 중 안내 (반영 중)      → 관리자 확인 O
 *
 * TODO: 백엔드 연동 시 이 파일과 api/suggestions.ts 의 댓글 관련 목업 로직을 모두 제거한다.
 */
export const MOCK_SUGGESTION_COMMENTS: SuggestionComment[] = [];
