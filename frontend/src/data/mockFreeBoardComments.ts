import type { FreeBoardComment } from '../types';

/**
 * 자유게시판 댓글 목업 — 댓글 수정 · 삭제 버튼이 작성자 본인에게만 보이는지
 * 확인할 수 있도록 여러 작성자의 댓글을 섞어뒀다.
 * TODO: 백엔드 연동 시 이 파일과 api/freeBoard.ts 의 댓글 관련 목업 로직을 모두 제거한다.
 */
export const MOCK_FREE_BOARD_COMMENTS: FreeBoardComment[] = [];
