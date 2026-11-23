import type { MyComment } from '../types';

/**
 * 마이페이지 목업 데이터 — 백엔드 미구현 상태에서 '게시글' · '좋아하는 콘텐츠' 탭을
 * 확인하기 위한 용도.
 *
 * 자유게시판 관련 목록(내 글 · 좋아요한 글)은 서버 연동이 끝나 목업을 제거했다.
 * 남은 것은 건의게시판 글과 내 댓글로, 건의게시판 테이블이 DB에 없어 아직 목업이다
 * (docs/db/ERD_REVIEW.md ① 참고).
 *
 * 건의글은 본문을 여기에 다시 적지 않고 **MOCK_SUGGESTIONS 의 id 만** 들고 있는다 —
 * 목록에 보이는 내용과 클릭해서 들어간 상세 페이지의 내용이 어긋나지 않게 하려는 것이다.
 */

/** 내가 쓴 건의게시판 글 — 관리자 답변이 달린 글(sug-4)과 아직 없는 글을 섞어뒀다 */
export const MY_SUGGESTION_IDS = [];

/**
 * 내가 쓴 댓글 — 자유게시판·건의게시판 양쪽에 섞여 있다.
 * postTitle 은 화면에서 바로 쓰려고 함께 담아뒀다(BE 연동 시에도 목록 응답에
 * 글 제목을 같이 내려주는 편이 낫다 — 매번 글을 다시 조회하지 않아도 되므로).
 */
export const MOCK_MY_COMMENTS: MyComment[] = [];

/**
 * 닉네임 변경 시 확인용 비밀번호(목업).
 * 로그인 페이지 하단 데모 계정 안내와 같은 값이다.
 */
export const MOCK_CURRENT_PASSWORD = "PORTFOLIO_EXAMPLE_ONLY";
