import type { FreeBoardPost } from '../types';

/**
 * 자유게시판 목업 데이터 — 백엔드 미구현 상태에서 목록 · 인기글 · 상세 화면을
 * 확인하기 위한 용도. 좋아요 개수와 작성일을 서로 다르게 흩어놔서 "전체 글(최신순)"과
 * "인기 게시글(좋아요순)"의 정렬 결과가 겹치지 않도록 구성했다.
 * TODO: 백엔드 연동 시 이 파일과 api/freeBoard.ts 의 목업 반환 로직을 모두 제거한다.
 */
export const MOCK_FREE_BOARD_POSTS: FreeBoardPost[] = [];
